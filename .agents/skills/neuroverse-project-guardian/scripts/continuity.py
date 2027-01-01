#!/usr/bin/env python3
"""Hardened, cross-agent continuity engine under `.neuroverse/guardian/`.

Guarantees:
- Explicit schema validation (rejects unknown/future versions; never silently migrates)
- Strict checkpoint ID & symlink/traversal containment
- Safe state.json & index.json recovery from immutable snapshots (never resets revisions)
- Centralized secret redaction across every persisted field (never modifies decisions.jsonl)
- Advisory exclusive locking with stale-lock recovery + CAS revision checks
- Atomic writes with partial-failure reporting & crash recovery
- Preserves `.neuroverse/history.db` and legacy `.neuroverse/handoff.md` untouched
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import stat
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _io_safe import atomic_write_text  # noqa: E402
from _yaml_lite import parse_yaml_lite  # noqa: E402
from decision_ledger import load_ledger  # noqa: E402
from git_preflight import _match_secret_label, run_preflight  # noqa: E402

SCHEMA_VERSION = "1.0"
SUPPORTED_SCHEMA_VERSIONS = frozenset({"1.0"})
MAX_CHECKPOINTS = 20
MAX_HANDOFF_BYTES = 16_384
STALE_LOCK_SECONDS = 30.0
HASH_CHUNK_BYTES = 65_536
UNCHECKABLE_HASH_VALUES = frozenset({"UNREADABLE", "CHANGING", "SYMLINK", "OUTSIDE-REPO", "NONFILE"})
CHECKPOINT_ID_RE = re.compile(r"^cp-(\d{4,})$")
MARKER_RE = re.compile(r"<!--\s*guardian-handoff-sha256:\s*([0-9a-f]{64})\s*-->")
HANDOFF_CP_RE = re.compile(r"-\s+\*\*Checkpoint:\*\*\s+`(cp-\d{4,})`(?:\s+\(rev\s+`(\d+)`)?")


def guardian_dir(repo: Path) -> Path:
    return repo.resolve() / ".neuroverse" / "guardian"


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _is_link_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        if hasattr(path, "is_junction") and path.is_junction():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        reparse = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        return bool(attrs & reparse)
    except OSError:
        return False


def _is_valid_int_revision(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 1


def _parse_checkpoint_id(cp_id: Any) -> int | None:
    if not isinstance(cp_id, str):
        return None
    m = CHECKPOINT_ID_RE.fullmatch(cp_id)
    if not m:
        return None
    rev = int(m.group(1))
    return rev if rev >= 1 else None


def _safe_checkpoint_path(cp_dir: Path, cp_id: Any) -> Path:
    """Validate checkpoint ID strictly and verify resolved path stays inside cp_dir."""
    rev = _parse_checkpoint_id(cp_id)
    if rev is None or cp_id != f"cp-{rev:04d}":
        raise ValueError(f"Invalid checkpoint ID: {cp_id!r} (expected format 'cp-NNNN')")
    if _is_link_or_junction(cp_dir):
        raise ValueError(f"Refusing symlink/junction checkpoints directory: {cp_dir}")
    resolved_dir = cp_dir.resolve()
    candidate = cp_dir / f"{cp_id}.json"
    if _is_link_or_junction(candidate):
        raise ValueError(f"Refusing symlink/junction checkpoint file: {cp_id}.json")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(resolved_dir)
    except ValueError as exc:
        raise ValueError(f"Checkpoint path escapes checkpoints directory: {cp_id!r}") from exc
    return candidate


def _read_json(path: Path) -> Any:
    if _is_link_or_junction(path):
        raise ValueError(f"Refusing symlink/junction file: {path.name}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _read_yaml_safe(path: Path) -> dict[str, Any]:
    if not path.is_file() or _is_link_or_junction(path):
        return {}
    try:
        data = parse_yaml_lite(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}


class _Redactor:
    """Centralized secret sanitizer counting redacted fields without exposing raw values."""

    def __init__(self) -> None:
        self.count = 0

    def text(self, val: Any, fallback: str = "unknown") -> str:
        if val is None or val == "":
            return fallback
        s = str(val)
        if _match_secret_label(s):
            self.count += 1
            return "[REDACTED — matched secret heuristic]"
        return s.strip()

    def text_list(self, items: list[Any] | None) -> list[str]:
        out: list[str] = []
        for raw in items or []:
            s = str(raw)
            if _match_secret_label(s):
                self.count += 1
                out.append("[REDACTED — matched secret heuristic]")
            elif s.strip():
                out.append(s.strip())
        return out

    def git_path(self, raw_path: str) -> str:
        norm = raw_path.replace("\\", "/")
        if _match_secret_label(norm):
            self.count += 1
            tag = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:12]
            return f"[REDACTED-PATH:{tag}]"
        return norm

    def git_path_list(self, items: list[str] | None) -> list[str]:
        return [self.git_path(str(p)) for p in (items or [])]


HEX_SHA256_PREFIX_RE = re.compile(r"^[0-9a-f]{16}$")
HEX_SHA256_FULL_RE = re.compile(r"^[0-9a-f]{64}$")


def _is_same_file_id(a: os.stat_result, b: os.stat_result) -> bool:
    return a.st_dev == b.st_dev and a.st_ino == b.st_ino


def _stream_sha256(candidate: Path, expected_lstat: os.stat_result | None = None) -> str:
    """Compute a full 64-hex SHA-256 digest in 64 KiB chunks with race/identity checks."""
    lstat_before = expected_lstat if expected_lstat is not None else os.lstat(candidate)
    if _is_link_or_junction(candidate) or not stat.S_ISREG(lstat_before.st_mode):
        return "SYMLINK" if _is_link_or_junction(candidate) else "NONFILE"

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(candidate), flags)
    except OSError:
        # O_NOFOLLOW raises ELOOP if swapped to a symlink between lstat and open.
        if _is_link_or_junction(candidate):
            return "SYMLINK"
        raise

    hasher = hashlib.sha256()
    with os.fdopen(fd, "rb") as handle:
        before = os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode):
            return "NONFILE"
        if not _is_same_file_id(lstat_before, before):
            return "CHANGING"
        while True:
            chunk = handle.read(HASH_CHUNK_BYTES)
            if not chunk:
                break
            hasher.update(chunk)
        after = os.fstat(handle.fileno())

    if (
        not _is_same_file_id(before, after)
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
        or before.st_ctime_ns != after.st_ctime_ns
    ):
        return "CHANGING"
    try:
        lstat_after = os.lstat(candidate)
    except OSError:
        return "CHANGING"
    if _is_link_or_junction(candidate) or not _is_same_file_id(before, lstat_after):
        return "CHANGING"
    return hasher.hexdigest()


def _compute_dirty_hashes(repo: Path, changed_files: list[str], red: _Redactor | None = None) -> dict[str, str]:
    """Compute bounded streaming SHA-256 fingerprints for dirty/untracked files without storing contents."""
    root_resolved = repo.resolve()
    hashes: dict[str, str] = {}
    for raw in sorted(set(changed_files)):
        norm = raw.replace("\\", "/")
        if norm.startswith(".neuroverse/guardian/"):
            continue
        key = red.git_path(norm) if red is not None else (
            f"[REDACTED-PATH:{hashlib.sha256(norm.encode('utf-8')).hexdigest()[:12]}]"
            if _match_secret_label(norm)
            else norm
        )
        candidate = repo / norm
        try:
            if _is_link_or_junction(candidate):
                hashes[key] = "SYMLINK"
                continue
            try:
                lst = os.lstat(candidate)
            except FileNotFoundError:
                hashes[key] = "DELETED"
                continue
            resolved = candidate.resolve()
            resolved.relative_to(root_resolved)
            if not stat.S_ISREG(lst.st_mode):
                hashes[key] = "NONFILE"
                continue
            hashes[key] = _stream_sha256(candidate, expected_lstat=lst)
        except ValueError:
            hashes[key] = "OUTSIDE-REPO"
        except OSError:
            hashes[key] = "UNREADABLE"
    return hashes


@contextlib.contextmanager
def _acquire_lock(gdir: Path, timeout: float = 5.0) -> Iterator[None]:
    """Short-lived advisory lock coordinating Guardian metadata writes (not source edits)."""
    if _is_link_or_junction(gdir):
        raise ValueError(f"Refusing symlink/junction guardian directory: {gdir}")
    gdir.mkdir(parents=True, exist_ok=True)
    lock_path = gdir / ".lock"
    token = f"{os.getpid()}:{uuid.uuid4().hex}"
    deadline = time.monotonic() + timeout
    fd: int | None = None
    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                before_text = lock_path.read_text(encoding="ascii", errors="replace")
                age = time.time() - lock_path.stat().st_mtime
                if age > STALE_LOCK_SECONDS:
                    # Re-check token before removing so we never unlink a freshly replaced lock.
                    if lock_path.read_text(encoding="ascii", errors="replace") == before_text:
                        lock_path.unlink(missing_ok=True)
                        continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Could not acquire continuity lock: {lock_path}") from None
            time.sleep(0.03)
        else:
            my_id: tuple[int, int] | None = None
            try:
                my_stat = os.fstat(fd)
                my_id = (my_stat.st_dev, my_stat.st_ino)
                os.write(fd, f"{token}:{time.time():.6f}\n".encode("ascii"))
                os.fsync(fd)
            except BaseException:
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = None
                try:
                    if my_id is not None and lock_path.exists():
                        cur_stat = os.lstat(lock_path)
                        if (cur_stat.st_dev, cur_stat.st_ino) == my_id:
                            lock_path.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            # Remove only if we still own the lock token.
            if lock_path.is_file() and lock_path.read_text(encoding="ascii", errors="replace").startswith(token):
                lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def _checkpoint_payload_digest(cp: dict[str, Any]) -> str:
    clone = {k: v for k, v in cp.items() if k != "sha256"}
    return _digest(json.dumps(clone, sort_keys=True, ensure_ascii=False))


def _check_schema_version(obj: dict[str, Any], label: str) -> str | None:
    if "schema_version" not in obj:
        return f"{label}: missing required 'schema_version'"
    ver = obj["schema_version"]
    if not isinstance(ver, str) or ver not in SUPPORTED_SCHEMA_VERSIONS:
        return (
            f"{label}: unsupported schema_version {ver!r} "
            f"(supported: {sorted(SUPPORTED_SCHEMA_VERSIONS)}). "
            "Do not downgrade automatically; inspect with a matching Guardian version."
        )
    return None


def _validate_state_obj(st: Any) -> list[str]:
    if not isinstance(st, dict):
        return ["state.json: root must be a JSON object"]
    errs: list[str] = []
    ver_err = _check_schema_version(st, "state.json")
    if ver_err:
        return [ver_err]
    for key in ("task_id", "goal", "next_action", "updated_at"):
        if not isinstance(st.get(key), str) or not st[key].strip():
            errs.append(f"state.json: '{key}' must be a non-empty string")
    rev = st.get("revision")
    if not _is_valid_int_revision(rev):
        errs.append(f"state.json: 'revision' must be a positive integer, got {rev!r}")
    latest = st.get("latest_checkpoint")
    if _parse_checkpoint_id(latest) is None or (_is_valid_int_revision(rev) and latest != f"cp-{rev:04d}"):
        errs.append(
            f"state.json: 'latest_checkpoint' ({latest!r}) must match revision {rev!r} ('cp-NNNN')"
        )
    owner = st.get("session_owner")
    if owner is not None:
        if not isinstance(owner, dict) or not isinstance(owner.get("agent"), str) or not isinstance(owner.get("acquired_at"), str):
            errs.append("state.json: 'session_owner' must be an object with string 'agent' and 'acquired_at'")
    return errs


def _validate_index_obj(idx: Any) -> list[str]:
    if not isinstance(idx, dict):
        return ["index.json: root must be a JSON object"]
    ver_err = _check_schema_version(idx, "index.json")
    if ver_err:
        return [ver_err]
    errs: list[str] = []
    mc = idx.get("max_checkpoints")
    if not isinstance(mc, int) or isinstance(mc, bool) or mc < 1:
        errs.append("index.json: 'max_checkpoints' must be a positive integer")
    entries = idx.get("entries")
    if not isinstance(entries, list):
        errs.append("index.json: 'entries' must be a list")
        return errs
    seen_revs: set[int] = set()
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errs.append(f"index.json: entry {i} must be an object")
            continue
        cp_id = entry.get("checkpoint_id")
        rev = entry.get("revision")
        parsed_rev = _parse_checkpoint_id(cp_id)
        if parsed_rev is None:
            errs.append(f"index.json: entry {i} has invalid checkpoint_id {cp_id!r}")
            continue
        if not _is_valid_int_revision(rev) or rev != parsed_rev or cp_id != f"cp-{rev:04d}":
            errs.append(f"index.json: entry {i} checkpoint_id {cp_id!r} mismatches revision {rev!r}")
            continue
        if rev in seen_revs:
            errs.append(f"index.json: duplicate revision {rev}")
        seen_revs.add(rev)
        if not isinstance(entry.get("timestamp"), str):
            errs.append(f"index.json: entry {i} missing string 'timestamp'")
    return errs


def _validate_checkpoint_obj(cp: Any, expected_id: str | None = None) -> list[str]:
    if not isinstance(cp, dict):
        return ["checkpoint root must be a JSON object"]
    ver_err = _check_schema_version(cp, expected_id or "checkpoint")
    if ver_err:
        return [ver_err]
    errs: list[str] = []
    cp_id = cp.get("checkpoint_id")
    rev = cp.get("revision")
    parsed_rev = _parse_checkpoint_id(cp_id)
    if parsed_rev is None:
        errs.append(f"invalid checkpoint_id {cp_id!r}")
    if not _is_valid_int_revision(rev):
        errs.append(f"invalid revision {rev!r}")
    elif parsed_rev is not None and (rev != parsed_rev or cp_id != f"cp-{rev:04d}"):
        errs.append(f"checkpoint_id {cp_id!r} does not match revision {rev}")
    if expected_id is not None and cp_id != expected_id:
        errs.append(f"filename ID {expected_id!r} does not match checkpoint_id {cp_id!r}")

    prev = cp.get("prev_checkpoint")
    if prev is not None:
        prev_rev = _parse_checkpoint_id(prev)
        if prev_rev is None:
            errs.append(f"invalid prev_checkpoint {prev!r}")
        elif _is_valid_int_revision(rev) and prev_rev >= rev:
            errs.append(f"prev_checkpoint {prev!r} must precede revision {rev}")

    for sfield in ("timestamp", "project", "task_id", "agent", "milestone", "goal", "next_action"):
        if not isinstance(cp.get(sfield), str) or not cp[sfield].strip():
            errs.append(f"'{sfield}' must be a non-empty string")
    for lfield in ("acceptance_criteria", "completed_items", "unfinished_items", "blockers", "open_questions", "relevant_files"):
        val = cp.get(lfield)
        if not isinstance(val, list) or not all(isinstance(x, str) for x in val):
            errs.append(f"'{lfield}' must be a list of strings")

    for d_item in cp.get("decision_refs", []) if isinstance(cp.get("decision_refs"), list) else [None]:
        if not isinstance(d_item, dict) or not all(isinstance(d_item.get(k), str) for k in ("id", "status", "topic")):
            errs.append("'decision_refs' entries must be objects with string id/status/topic")
            break
    if not isinstance(cp.get("decision_refs"), list):
        errs.append("'decision_refs' must be a list")

    for m_item in cp.get("modified_files", []) if isinstance(cp.get("modified_files"), list) else [None]:
        if not isinstance(m_item, dict) or not all(isinstance(m_item.get(k), str) for k in ("path", "reason")):
            errs.append("'modified_files' entries must be objects with string path/reason")
            break
    if not isinstance(cp.get("modified_files"), list):
        errs.append("'modified_files' must be a list")

    for t_item in cp.get("tests", []) if isinstance(cp.get("tests"), list) else [None]:
        if not isinstance(t_item, dict) or not all(isinstance(t_item.get(k), str) for k in ("command", "outcome")):
            errs.append("'tests' entries must be objects with string command/outcome")
            break
    if not isinstance(cp.get("tests"), list):
        errs.append("'tests' must be a list")

    git_obj = cp.get("git")
    if not isinstance(git_obj, dict):
        errs.append("'git' must be an object")
    else:
        if not isinstance(git_obj.get("branch"), str):
            errs.append("'git.branch' must be a string")
        if not isinstance(git_obj.get("dirty"), bool):
            errs.append("'git.dirty' must be a boolean")
        for gkey in ("staged", "unstaged", "untracked", "conflicts", "changed_files"):
            if not isinstance(git_obj.get(gkey), list):
                errs.append(f"'git.{gkey}' must be a list")
        if "dirty_hashes" in git_obj:
            dh = git_obj["dirty_hashes"]
            if not isinstance(dh, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in dh.items()):
                errs.append("'git.dirty_hashes' must be an object mapping strings to strings")

    if not isinstance(cp.get("sha256"), str):
        errs.append("missing string 'sha256'")
    elif not errs and _checkpoint_payload_digest(cp) != cp["sha256"]:
        errs.append("checkpoint sha256 mismatch (corrupted or tampered)")
    return errs


def _scan_all_snapshots(gdir: Path) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Independently scan and validate all cp-*.json snapshots sorted by numeric revision.

    Returns (valid_snapshots_sorted, warnings, hard_errors).
    """
    cp_dir = gdir / "checkpoints"
    valid: list[dict[str, Any]] = []
    warnings: list[str] = []
    hard_errors: list[str] = []
    if not cp_dir.exists():
        return valid, warnings, hard_errors
    if _is_link_or_junction(cp_dir) or not cp_dir.is_dir():
        return valid, warnings, [f"checkpoints path is unsafe or not a directory: {cp_dir}"]

    by_rev: dict[int, list[str]] = {}
    for entry in sorted(cp_dir.iterdir(), key=lambda p: p.name):
        if entry.name == "index.json":
            continue
        if not entry.name.endswith(".json"):
            continue
        if _is_link_or_junction(entry):
            hard_errors.append(f"Unsafe symlink/junction checkpoint entry skipped: {entry.name}")
            continue
        stem = entry.stem
        try:
            safe_path = _safe_checkpoint_path(cp_dir, stem)
        except ValueError as exc:
            warnings.append(f"Ignored invalid checkpoint filename {entry.name!r}: {exc}")
            continue
        try:
            cp = _read_json(safe_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warnings.append(f"checkpoint {stem} unreadable ({exc})")
            continue
        errs = _validate_checkpoint_obj(cp, expected_id=stem)
        if errs:
            if any("unsupported schema_version" in e for e in errs):
                hard_errors.extend(errs)
            else:
                warnings.append(f"checkpoint {stem} invalid ({'; '.join(errs)})")
            continue
        rev = cp["revision"]
        by_rev.setdefault(rev, []).append(cp["checkpoint_id"])
        valid.append(cp)

    for rev, ids in by_rev.items():
        if len(ids) > 1:
            hard_errors.append(f"Duplicate checkpoint revision {rev}: {ids}")

    valid.sort(key=lambda c: c["revision"])
    # Check predecessor links where target exists in valid set or flag broken link.
    valid_ids = {c["checkpoint_id"] for c in valid}
    min_rev = valid[0]["revision"] if valid else 0
    for cp in valid:
        prev = cp.get("prev_checkpoint")
        if prev is None:
            continue
        prev_rev = _parse_checkpoint_id(prev)
        if prev not in valid_ids and prev_rev is not None and prev_rev >= min_rev:
            warnings.append(f"checkpoint {cp['checkpoint_id']} has broken predecessor link '{prev}'")
    return valid, warnings, hard_errors


def _load_and_validate_state(gdir: Path) -> tuple[dict[str, Any] | None, list[str], bool]:
    """Return (state_or_none, errors, is_unsupported_version)."""
    st_path = gdir / "state.json"
    if not st_path.exists():
        return None, [], False
    try:
        st = _read_json(st_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return None, [f"state.json unreadable/malformed: {exc}"], False
    errs = _validate_state_obj(st)
    unsupported = any("unsupported schema_version" in e for e in errs)
    return (None if errs else st), errs, unsupported


def _load_and_validate_index(gdir: Path) -> tuple[dict[str, Any] | None, list[str], bool]:
    idx_path = gdir / "checkpoints" / "index.json"
    if not idx_path.exists():
        return None, [], False
    try:
        idx = _read_json(idx_path)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        return None, [f"index.json unreadable/malformed: {exc}"], False
    errs = _validate_index_obj(idx)
    unsupported = any("unsupported schema_version" in e for e in errs)
    return (None if errs else idx), errs, unsupported


def _parse_modified_entries(items: list[str] | None, red: _Redactor) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in items or []:
        if ":" in raw:
            p, _, note = raw.partition(":")
            path_clean = red.text(p.replace("\\", "/"), "")
            note_clean = red.text(note, "modified")
        else:
            path_clean = red.text(raw.replace("\\", "/"), "")
            note_clean = "modified"
        if path_clean:
            out.append({"path": path_clean, "reason": note_clean})
    return out


def _parse_test_entries(items: list[str] | None, red: _Redactor) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in items or []:
        if "=>" in raw:
            cmd, _, outcome = raw.partition("=>")
            cmd_clean = red.text(cmd, "")
            out_clean = red.text(outcome, "recorded")
        else:
            cmd_clean = red.text(raw, "")
            out_clean = "recorded"
        if cmd_clean:
            out.append({"command": cmd_clean, "outcome": out_clean})
    return out


def render_handoff_markdown(cp: dict[str, Any]) -> str:
    def bullets(items: list[Any], fallback: str) -> str:
        return "\n".join(f"- {item}" for item in items) if items else f"- {fallback}"

    git_info = cp.get("git", {})
    mod_lines = [f"`{m['path']}` — {m['reason']}" for m in cp.get("modified_files", [])]
    test_lines = [f"`{t['command']}` → {t['outcome']}" for t in cp.get("tests", [])]
    dec_lines = [f"`{d['id']}` ({d['status']}) — {d['topic']}" for d in cp.get("decision_refs", [])]
    dirty_str = (
        f"{'DIRTY' if git_info.get('dirty') else 'CLEAN'} "
        f"(staged={len(git_info.get('staged', []))}, "
        f"unstaged={len(git_info.get('unstaged', []))}, "
        f"untracked={len(git_info.get('untracked', []))}, "
        f"conflicts={len(git_info.get('conflicts', []))})"
    )

    body = "\n".join([
        f"# Continuity Handoff — {cp.get('project', 'unknown')}",
        "",
        f"- **Checkpoint:** `{cp['checkpoint_id']}` (rev `{cp['revision']}`, prev `{cp.get('prev_checkpoint') or 'none'}`)",
        f"- **Recorded:** `{cp['timestamp']}` by agent `{cp.get('agent', 'unknown')}`",
        f"- **Task ID:** `{cp['task_id']}` | **Milestone:** {cp.get('milestone', 'unknown')}",
        f"- **Goal:** {cp.get('goal', 'unknown')}",
        f"- **Branch:** `{git_info.get('branch', 'unknown')}` | **HEAD:** `{str(git_info.get('head') or 'none')[:12]}` | **Tree:** {dirty_str}",
        "",
        "## Exact Next Action",
        f"- {cp.get('next_action', 'unknown')}",
        "",
        "## Acceptance Criteria",
        bullets(cp.get("acceptance_criteria", []), "unknown"),
        "",
        "## Completed (Do Not Repeat)",
        bullets(cp.get("completed_items", []), "none recorded"),
        "",
        "## Unfinished",
        bullets(cp.get("unfinished_items", []), "none recorded"),
        "",
        "## Modified Files",
        bullets(mod_lines, "none recorded"),
        "",
        "## Decisions Referenced",
        bullets(dec_lines, "none recorded"),
        "",
        "## Tests Executed",
        bullets(test_lines, "unverified (none recorded)"),
        "",
        "## Blockers & Open Questions",
        bullets([*cp.get("blockers", []), *(f"Question: {q}" for q in cp.get("open_questions", []))], "none recorded"),
        "",
        "## Minimal Files to Read on Resume",
        bullets([f"`{p}`" for p in cp.get("relevant_files", [])], "none specified"),
        "",
    ])
    digest = _digest(body)
    return f"{body}<!-- guardian-handoff-sha256: {digest} -->\n"


def _write_handoff_safe(gdir: Path, markdown: str, force: bool = False) -> tuple[bool, str]:
    if not markdown or not markdown.strip():
        return False, "Handoff content is empty"
    encoded = markdown.encode("utf-8")
    if len(encoded) > MAX_HANDOFF_BYTES:
        return False, f"Handoff exceeds {MAX_HANDOFF_BYTES} bytes ({len(encoded)} bytes)"
    target = gdir / "handoff.md"
    if target.exists():
        if _is_link_or_junction(target) or not target.is_file():
            return False, "handoff.md is a symlink/junction or non-file"
        existing = target.read_text(encoding="utf-8-sig")
        m = MARKER_RE.search(existing)
        if not m and not force:
            return False, "handoff.md appears user-maintained (missing marker); pass --force to replace"
        if m and (existing[m.end() :].strip() or _digest(existing[: m.start()]) != m.group(1)) and not force:
            return False, "handoff.md was edited by user; pass --force to replace"
    atomic_write_text(target, markdown)
    return True, str(target)


def _index_entry_from_cp(cp: dict[str, Any]) -> dict[str, Any]:
    return {
        "checkpoint_id": cp["checkpoint_id"],
        "revision": cp["revision"],
        "timestamp": cp["timestamp"],
        "agent": cp["agent"],
        "task_id": cp["task_id"],
        "head": cp["git"]["head"],
    }


def _state_from_cp(cp: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "revision": cp["revision"],
        "task_id": cp["task_id"],
        "goal": cp["goal"],
        "next_action": cp["next_action"],
        "latest_checkpoint": cp["checkpoint_id"],
        "updated_at": cp["timestamp"],
        "session_owner": {"agent": cp["agent"], "acquired_at": cp["timestamp"]},
    }


def create_checkpoint(
    repo: Path,
    agent: str = "unknown",
    task_id: str | None = None,
    goal: str | None = None,
    acceptance_criteria: list[str] | None = None,
    milestone: str | None = None,
    completed: list[str] | None = None,
    unfinished: list[str] | None = None,
    modified: list[str] | None = None,
    tests: list[str] | None = None,
    blockers: list[str] | None = None,
    questions: list[str] | None = None,
    next_action: str | None = None,
    relevant_files: list[str] | None = None,
    expected_revision: int | None = None,
    apply: bool = False,
    force_handoff: bool = False,
) -> dict[str, Any]:
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    nv = repo / ".neuroverse"
    project_yaml = _read_yaml_safe(nv / "project.yaml")
    roadmap_yaml = _read_yaml_safe(nv / "roadmap.yaml")
    pf = run_preflight(repo, check_secrets=False, check_artifacts=False)

    red = _Redactor()

    # Auto-reference recent decisions from durable ledger with FULL redaction (read-only on ledger).
    dec_refs: list[dict[str, str]] = []
    ledger_path = nv / "decisions.jsonl"
    if ledger_path.is_file():
        records, _ = load_ledger(ledger_path)
        for rec in records[-8:]:
            dec_refs.append({
                "id": red.text(rec.get("id"), "unknown"),
                "status": red.text(rec.get("status"), "unknown"),
                "topic": red.text(rec.get("topic"), "unknown"),
            })

    mod_entries = _parse_modified_entries(modified, red)
    test_entries = _parse_test_entries(tests, red)
    rel_files = red.text_list(relevant_files) or [m["path"] for m in mod_entries]

    raw_changed = list(pf.get("changed_files", [])) if pf.get("is_git_repo") else []
    dirty_hashes = _compute_dirty_hashes(repo, raw_changed) if pf.get("is_git_repo") else {}

    git_snapshot = {
        "is_git_repo": bool(pf.get("is_git_repo")),
        "branch": red.text(pf.get("branch"), "unknown") if pf.get("is_git_repo") else "unknown",
        "head": pf.get("head") if pf.get("is_git_repo") else None,
        "dirty": bool(pf.get("dirty")) if pf.get("is_git_repo") else False,
        "staged": red.git_path_list(pf.get("staged", [])),
        "unstaged": red.git_path_list(pf.get("unstaged", [])),
        "untracked": red.git_path_list(pf.get("untracked", [])),
        "conflicts": red.git_path_list(pf.get("conflicts", [])),
        "changed_files": red.git_path_list(raw_changed),
        "dirty_hashes": dirty_hashes,
    }

    def build_for_state(current_state: dict[str, Any] | None) -> tuple[dict[str, Any], str]:
        cur_rev = int(current_state["revision"]) if current_state else 0
        prev_cp = current_state["latest_checkpoint"] if current_state else None
        new_rev = cur_rev + 1
        cp_id = f"cp-{new_rev:04d}"

        cp: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "checkpoint_id": cp_id,
            "prev_checkpoint": prev_cp,
            "revision": new_rev,
            "timestamp": _utc_now(),
            "project": red.text(project_yaml.get("name") or repo.name, repo.name),
            "task_id": red.text(task_id or (current_state.get("task_id") if current_state else None), "task-0001"),
            "agent": red.text(agent, "unknown"),
            "milestone": red.text(milestone or project_yaml.get("milestone") or roadmap_yaml.get("active_milestone"), "unknown"),
            "goal": red.text(goal or (current_state.get("goal") if current_state else None) or project_yaml.get("vision"), "unknown"),
            "acceptance_criteria": red.text_list(acceptance_criteria),
            "completed_items": red.text_list(completed),
            "unfinished_items": red.text_list(unfinished),
            "decision_refs": dec_refs,
            "modified_files": mod_entries,
            "git": git_snapshot,
            "tests": test_entries,
            "blockers": red.text_list(blockers),
            "open_questions": red.text_list(questions),
            "next_action": red.text(next_action or (current_state.get("next_action") if current_state else None), "unknown"),
            "relevant_files": rel_files,
        }
        cp["sha256"] = _checkpoint_payload_digest(cp)
        return cp, render_handoff_markdown(cp)

    def _preflight_metadata() -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[str]]:
        st, st_errs, _ = _load_and_validate_state(gdir)
        idx, idx_errs, _ = _load_and_validate_index(gdir)
        blockers_found = [*st_errs, *idx_errs]
        if (gdir / "checkpoints").is_dir():
            snaps, snap_warns, snap_hard = _scan_all_snapshots(gdir)
            if snap_hard:
                blockers_found.extend(snap_hard)
            elif snaps:
                highest_rev = snaps[-1]["revision"]
                snap_ids = {c["checkpoint_id"] for c in snaps}
                if st is None and not st_errs:
                    blockers_found.append(
                        "state.json is missing while valid checkpoint snapshot(s) exist; "
                        "run `guardian.py recover --repo . --apply` first to prevent resetting revision to 0."
                    )
                if idx is None and not idx_errs:
                    blockers_found.append(
                        "index.json is missing while valid checkpoint snapshot(s) exist; "
                        "run `guardian.py recover --repo . --apply` first to prevent wiping checkpoint history."
                    )
                if st is not None:
                    if highest_rev > int(st["revision"]):
                        blockers_found.append(
                            f"orphan snapshot cp-{highest_rev:04d} exceeds state.json revision {st['revision']}; "
                            "run `guardian.py recover --repo . --apply` to reconcile before writing."
                        )
                    elif highest_rev < int(st["revision"]) or st.get("latest_checkpoint") not in snap_ids:
                        blockers_found.append(
                            f"state.json revision {st['revision']} ({st.get('latest_checkpoint')}) disagrees with highest valid snapshot cp-{highest_rev:04d}; "
                            "run `guardian.py recover --repo . --apply` before creating checkpoints."
                        )
                latest_id = snaps[-1]["checkpoint_id"]
                for w in snap_warns:
                    if f"checkpoint {latest_id} has broken predecessor link" in w:
                        blockers_found.append(f"{w}; resolve before creating checkpoints.")
            elif st is not None:
                blockers_found.append(
                    f"state.json references {st.get('latest_checkpoint')} (rev {st.get('revision')}), "
                    "but zero valid snapshots remain in checkpoints/."
                )
        elif st is not None:
            blockers_found.append(
                f"state.json references {st.get('latest_checkpoint')} (rev {st.get('revision')}), "
                "but checkpoints/ directory is missing."
            )
        return st, idx, blockers_found

    if not apply:
        cur_state, _, meta_errs = _preflight_metadata()
        if meta_errs:
            return {
                "ok": False,
                "action": "blocked",
                "note": "Continuity metadata is invalid; run `guardian.py recover --repo .` before creating checkpoints.",
                "errors": meta_errs,
            }
        cur_rev = int(cur_state["revision"]) if cur_state else 0
        if expected_revision is not None and cur_rev != expected_revision:
            return {
                "ok": False,
                "action": "conflict",
                "note": f"Revision conflict: expected {expected_revision}, current is {cur_rev}",
                "current_revision": cur_rev,
            }
        cp, md = build_for_state(cur_state)
        md_bytes = len(md.encode("utf-8"))
        if md_bytes > MAX_HANDOFF_BYTES:
            return {
                "ok": False,
                "action": "blocked",
                "note": f"Rendered handoff exceeds {MAX_HANDOFF_BYTES} bytes ({md_bytes} bytes); shorten fields before checkpointing.",
            }
        return {
            "ok": True,
            "action": "dry-run",
            "checkpoint": cp,
            "handoff_markdown": md,
            "redacted_items": red.count,
            "target_dir": str(gdir),
        }

    with _acquire_lock(gdir):
        cur_state, cur_index, meta_errs = _preflight_metadata()
        if meta_errs:
            return {
                "ok": False,
                "action": "blocked",
                "note": "Refusing to reset or overwrite invalid continuity metadata; run `guardian.py recover --repo .`.",
                "errors": meta_errs,
            }
        cur_rev = int(cur_state["revision"]) if cur_state else 0
        if expected_revision is not None and cur_rev != expected_revision:
            return {
                "ok": False,
                "action": "conflict",
                "note": f"Compare-and-swap conflict: expected revision {expected_revision}, actual {cur_rev}. Resume before retrying.",
                "current_revision": cur_rev,
            }

        cp, md = build_for_state(cur_state)
        md_bytes = len(md.encode("utf-8"))
        if md_bytes > MAX_HANDOFF_BYTES:
            return {
                "ok": False,
                "action": "blocked",
                "note": f"Rendered handoff exceeds {MAX_HANDOFF_BYTES} bytes ({md_bytes} bytes); shorten fields before checkpointing (no metadata written).",
            }
        cp_dir = gdir / "checkpoints"
        completed_steps: list[str] = []
        pruned = 0
        to_prune: list[str] = []
        try:
            cp_dir.mkdir(parents=True, exist_ok=True)
            cp_path = _safe_checkpoint_path(cp_dir, cp["checkpoint_id"])
            # 1. Immutable snapshot first (recovery anchor on crash).
            atomic_write_text(cp_path, json.dumps(cp, indent=2) + "\n")
            completed_steps.append("snapshot")

            # 2. Index update (preserve valid existing entries; defer unlinking until after metadata commits).
            entries = list(cur_index["entries"]) if cur_index else []
            entries.append(_index_entry_from_cp(cp))
            entries.sort(key=lambda e: int(e["revision"]))
            while len(entries) > MAX_CHECKPOINTS:
                removed = entries.pop(0)
                if isinstance(removed.get("checkpoint_id"), str):
                    to_prune.append(removed["checkpoint_id"])
            new_index = {
                "schema_version": SCHEMA_VERSION,
                "max_checkpoints": MAX_CHECKPOINTS,
                "entries": entries,
            }
            atomic_write_text(cp_dir / "index.json", json.dumps(new_index, indent=2) + "\n")
            completed_steps.append("index")

            # 3. Derived state.json update.
            atomic_write_text(gdir / "state.json", json.dumps(_state_from_cp(cp), indent=2) + "\n")
            completed_steps.append("state")
        except (OSError, ValueError) as exc:
            return {
                "ok": False,
                "action": "partial",
                "checkpoint_id": cp["checkpoint_id"],
                "revision": cp["revision"],
                "completed_steps": completed_steps,
                "failed_step": ["snapshot", "index", "state"][len(completed_steps)] if len(completed_steps) < 3 else "unknown",
                "note": f"Partial checkpoint write ({exc}); run `guardian.py recover --repo .` to reconcile safely.",
            }

        # Prune obsolete snapshots ONLY after index.json and state.json are atomically committed.
        for old_id in to_prune:
            try:
                old_path = _safe_checkpoint_path(cp_dir, old_id)
                if old_path.is_file():
                    old_path.unlink()
                    pruned += 1
            except (ValueError, OSError):
                pass

        # 4. Human-readable handoff.md (integrity-checked; never silently overwrites user edits or raises raw OSError).
        try:
            md_ok, md_info = _write_handoff_safe(gdir, md, force=force_handoff)
        except (OSError, ValueError) as exc:
            md_ok, md_info = False, f"Handoff write failed ({exc}); run `guardian.py handoff --repo . --apply` to retry."
        if md_ok:
            completed_steps.append("handoff")
        return {
            "ok": md_ok,
            "action": "written" if md_ok else "partial",
            "checkpoint_id": cp["checkpoint_id"],
            "revision": cp["revision"],
            "prev_checkpoint": cp["prev_checkpoint"],
            "redacted_items": red.count,
            "completed_steps": completed_steps,
            "failed_step": None if md_ok else "handoff",
            "handoff": md_info,
            "pruned_count": pruned,
            "note": None if md_ok else md_info,
        }


def recover_continuity(repo: Path, apply: bool = False, force_handoff: bool = False) -> dict[str, Any]:
    """Safely reconstruct derived state.json & index.json from immutable snapshots.

    Dry-run by default. Fails closed on unsupported future schema versions or duplicate revisions.
    Never modifies or deletes checkpoint snapshot files.
    """
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    if not gdir.is_dir():
        return {"ok": False, "action": "blocked", "note": "No .neuroverse/guardian/ directory found."}

    _, st_errs, st_unsupported = _load_and_validate_state(gdir)
    _, idx_errs, idx_unsupported = _load_and_validate_index(gdir)
    if st_unsupported or idx_unsupported:
        return {
            "ok": False,
            "action": "blocked",
            "note": "Refusing recovery: unsupported schema_version in state.json or index.json.",
            "errors": [*st_errs, *idx_errs],
        }

    valid, warnings, hard_errors = _scan_all_snapshots(gdir)
    if hard_errors:
        return {
            "ok": False,
            "action": "blocked",
            "note": "Refusing ambiguous recovery; existing files preserved untouched.",
            "errors": hard_errors,
            "warnings": warnings,
        }
    if not valid:
        return {
            "ok": False,
            "action": "blocked",
            "note": "No valid checkpoint snapshots found to recover from; existing files preserved untouched.",
            "errors": [*st_errs, *idx_errs],
            "warnings": warnings,
        }

    latest = valid[-1]
    rebuilt_index = {
        "schema_version": SCHEMA_VERSION,
        "max_checkpoints": MAX_CHECKPOINTS,
        "entries": [_index_entry_from_cp(cp) for cp in valid[-MAX_CHECKPOINTS:]],
    }
    rebuilt_state = _state_from_cp(latest)
    rebuilt_handoff = render_handoff_markdown(latest)

    if not apply:
        return {
            "ok": True,
            "action": "dry-run",
            "recovered_checkpoint": latest["checkpoint_id"],
            "recovered_revision": latest["revision"],
            "valid_snapshot_count": len(valid),
            "warnings": warnings,
            "prior_errors": [*st_errs, *idx_errs],
        }

    with _acquire_lock(gdir):
        cp_dir = gdir / "checkpoints"
        atomic_write_text(cp_dir / "index.json", json.dumps(rebuilt_index, indent=2) + "\n")
        atomic_write_text(gdir / "state.json", json.dumps(rebuilt_state, indent=2) + "\n")
        try:
            md_ok, md_info = _write_handoff_safe(gdir, rebuilt_handoff, force=force_handoff)
        except (OSError, ValueError) as exc:
            md_ok, md_info = False, f"Handoff write failed ({exc}); run `guardian.py handoff --repo . --apply` to retry."
        return {
            "ok": md_ok,
            "action": "recovered" if md_ok else "partial",
            "recovered_checkpoint": latest["checkpoint_id"],
            "recovered_revision": latest["revision"],
            "valid_snapshot_count": len(valid),
            "handoff": md_info,
            "warnings": warnings,
            "note": None if md_ok else md_info,
        }


def resume_from_continuity(repo: Path, agent: str | None = None, takeover: bool = False) -> dict[str, Any]:
    """Build a minimal, drift-aware resume brief for a new agent session."""
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    if not gdir.is_dir():
        legacy = repo / ".neuroverse" / "handoff.md"
        if legacy.is_file():
            return {
                "ok": False,
                "status": "skipped",
                "reason": "No .neuroverse/guardian/ continuity state found (legacy .neuroverse/handoff.md exists).",
                "fallback": "Run `python scripts/checkpoint.py --verify --repo .` for legacy handoff, or start fresh with `guardian.py check --repo .`.",
                "files_to_read": [".neuroverse/handoff.md"],
            }
        return {
            "ok": False,
            "status": "skipped",
            "reason": "No .neuroverse/guardian/ continuity state found.",
            "fallback": "Run `guardian.py context --repo .` and `guardian.py preflight --repo .` for proportionate discovery.",
            "files_to_read": ["NEUROVERSE.md"] if (repo / "NEUROVERSE.md").is_file() else [],
        }

    st, st_errs, st_unsupported = _load_and_validate_state(gdir)
    if st_unsupported:
        return {
            "ok": False,
            "status": "failed",
            "reason": "Unsupported schema_version in state.json.",
            "warnings": st_errs,
            "fallback": "Do not overwrite continuity files; upgrade Guardian or inspect state.json manually.",
            "files_to_read": [],
        }

    valid, warnings, hard_errors = _scan_all_snapshots(gdir)
    if hard_errors and any("unsupported schema_version" in e for e in hard_errors):
        return {
            "ok": False,
            "status": "failed",
            "reason": "Unsupported schema_version in checkpoint snapshot.",
            "warnings": [*warnings, *hard_errors],
            "fallback": "Do not overwrite continuity files; inspect with a matching Guardian version.",
            "files_to_read": [],
        }

    if st_errs:
        warnings.extend(st_errs)
    warnings.extend(hard_errors)

    if not valid:
        return {
            "ok": False,
            "status": "failed",
            "reason": "No valid checkpoint found in .neuroverse/guardian/checkpoints/.",
            "warnings": warnings,
            "fallback": "Run `guardian.py context --repo .` and `guardian.py preflight --repo .` to rebuild state.",
            "files_to_read": ["NEUROVERSE.md"] if (repo / "NEUROVERSE.md").is_file() else [],
        }

    cp = valid[-1]
    if st and st.get("latest_checkpoint") != cp["checkpoint_id"]:
        warnings.append(
            f"state.json points to {st.get('latest_checkpoint')}, recovered latest valid snapshot {cp['checkpoint_id']}; "
            "run `guardian.py recover --repo . --apply` to reconcile."
        )

    pf = run_preflight(repo, check_secrets=False, check_artifacts=False)
    rec_git = cp.get("git", {})
    drift: list[str] = []
    if pf.get("is_git_repo"):
        if pf.get("branch") != rec_git.get("branch"):
            drift.append(f"branch changed: recorded '{rec_git.get('branch')}', live '{pf.get('branch')}'")
        if pf.get("head") != rec_git.get("head"):
            drift.append(f"HEAD moved: recorded '{str(rec_git.get('head') or 'none')[:12]}', live '{str(pf.get('head') or 'none')[:12]}'")
        rec_changed = {
            p for p in rec_git.get("changed_files", [])
            if not p.replace("\\", "/").startswith(".neuroverse/guardian/")
        }
        live_raw_changed = [
            p for p in pf.get("changed_files", [])
            if not p.replace("\\", "/").startswith(".neuroverse/guardian/")
        ]
        live_changed = {
            (
                f"[REDACTED-PATH:{hashlib.sha256(p.replace(chr(92), '/').encode('utf-8')).hexdigest()[:12]}]"
                if _match_secret_label(p.replace("\\", "/"))
                else p.replace("\\", "/")
            )
            for p in live_raw_changed
        }
        added = sorted(live_changed - rec_changed)
        gone = sorted(rec_changed - live_changed)
        if added:
            drift.append(f"unexpected changed/untracked file(s) since checkpoint: {', '.join(added[:10])}")
        if gone:
            drift.append(f"file(s) no longer dirty since checkpoint: {', '.join(gone[:10])}")
        rec_hashes = rec_git.get("dirty_hashes")
        if isinstance(rec_hashes, dict) and live_raw_changed:
            live_hashes = _compute_dirty_hashes(repo, live_raw_changed)
            modified_dirty: list[str] = []
            uncheckable: list[str] = []
            legacy_size_only: list[str] = []
            for k in sorted(set(rec_hashes) & set(live_hashes)):
                rec_val = rec_hashes[k]
                live_val = live_hashes[k]
                if rec_val.startswith("SIZE:") or live_val.startswith("SIZE:"):
                    legacy_size_only.append(k)
                elif rec_val in UNCHECKABLE_HASH_VALUES or live_val in UNCHECKABLE_HASH_VALUES:
                    reason = live_val if live_val in UNCHECKABLE_HASH_VALUES else rec_val
                    uncheckable.append(f"{k} ({reason})")
                elif rec_val != live_val:
                    # Support legacy 16-hex SHA-256 prefixes compared against new 64-hex digests.
                    if HEX_SHA256_PREFIX_RE.fullmatch(rec_val) and HEX_SHA256_FULL_RE.fullmatch(live_val) and live_val.startswith(rec_val):
                        continue
                    modified_dirty.append(k)
            if modified_dirty:
                drift.append(f"content modified in already-dirty file(s) since checkpoint: {', '.join(modified_dirty[:10])}")
            if legacy_size_only:
                warnings.append(
                    f"legacy size-only fingerprint cannot verify content for: {', '.join(legacy_size_only[:10])}"
                )
            if uncheckable:
                warnings.append(
                    f"fingerprint could not be verified for: {', '.join(uncheckable[:10])}"
                )

    owner = st.get("session_owner") if st else None
    if st and takeover and agent:
        try:
            with _acquire_lock(gdir):
                cur_st, _, cur_unsup = _load_and_validate_state(gdir)
                if cur_st and not cur_unsup:
                    cur_st["session_owner"] = {"agent": agent, "acquired_at": _utc_now()}
                    atomic_write_text(gdir / "state.json", json.dumps(cur_st, indent=2) + "\n")
                    owner = cur_st["session_owner"]
        except (OSError, ValueError, TimeoutError) as exc:
            warnings.append(f"state.json takeover issue: {exc}")

    files_to_read: list[str] = []
    if (gdir / "handoff.md").is_file():
        files_to_read.append(".neuroverse/guardian/handoff.md")
    for rel in cp.get("relevant_files", []):
        if rel not in files_to_read:
            files_to_read.append(rel)

    missing_files: list[str] = []
    for rel in files_to_read:
        if rel.startswith("[REDACTED"):
            continue
        candidate = repo / rel
        if not candidate.exists():
            missing_files.append(rel)
            warnings.append(f"referenced file missing on disk: {rel}")

    status = "warning" if (drift or warnings) else "passed"
    return {
        "ok": True,
        "status": status,
        "checkpoint_id": cp["checkpoint_id"],
        "revision": cp["revision"],
        "prev_checkpoint": cp.get("prev_checkpoint"),
        "task_id": cp["task_id"],
        "project": cp.get("project"),
        "milestone": cp.get("milestone"),
        "goal": cp.get("goal"),
        "recorded_by": cp.get("agent"),
        "session_owner": owner,
        "completed_items": cp.get("completed_items", []),
        "unfinished_items": cp.get("unfinished_items", []),
        "decision_refs": cp.get("decision_refs", []),
        "tests": cp.get("tests", []),
        "blockers": cp.get("blockers", []),
        "open_questions": cp.get("open_questions", []),
        "next_action": cp.get("next_action"),
        "files_to_read": files_to_read,
        "missing_files": missing_files,
        "drift": drift,
        "warnings": warnings,
    }


def verify_continuity(repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    if not gdir.is_dir():
        return {"ok": True, "status": "skipped", "reason": "No .neuroverse/guardian/ directory present"}

    errors: list[str] = []
    warnings: list[str] = []

    st, st_errs, st_unsup = _load_and_validate_state(gdir)
    idx, idx_errs, idx_unsup = _load_and_validate_index(gdir)
    if st_unsup or idx_unsup:
        errors.extend([*st_errs, *idx_errs])
    else:
        warnings.extend([*st_errs, *idx_errs])

    valid, snap_warns, snap_hard = _scan_all_snapshots(gdir)
    warnings.extend(snap_warns)
    errors.extend(snap_hard)

    if not valid and not errors:
        errors.append("No valid checkpoint snapshots found in .neuroverse/guardian/checkpoints/")

    if valid and st is None and not st_errs:
        warnings.append("state.json missing while valid checkpoint snapshot(s) exist (run `guardian.py recover --repo . --apply`)")

    if valid and idx is None and not idx_errs:
        warnings.append("index.json missing while valid checkpoint snapshot(s) exist (run `guardian.py recover --repo . --apply`)")

    if valid and idx is not None:
        idx_ids = [e["checkpoint_id"] for e in idx["entries"]]
        snap_ids = [c["checkpoint_id"] for c in valid]
        for iid in idx_ids:
            if iid not in snap_ids:
                warnings.append(f"index.json references missing/invalid snapshot '{iid}'")

    res = resume_from_continuity(repo)
    warnings.extend(res.get("drift", []))
    if st and valid:
        if st.get("latest_checkpoint") != valid[-1]["checkpoint_id"]:
            warnings.append(
                f"state.json latest_checkpoint ({st.get('latest_checkpoint')}) != latest valid snapshot ({valid[-1]['checkpoint_id']})"
            )
        if int(st.get("revision", 0)) != int(valid[-1]["revision"]):
            warnings.append(
                f"state.json revision ({st.get('revision')}) != latest valid snapshot revision ({valid[-1]['revision']})"
            )

    handoff = gdir / "handoff.md"
    if handoff.is_file():
        if _is_link_or_junction(handoff):
            errors.append("handoff.md is a symlink/junction")
        else:
            raw = handoff.read_bytes()
            if len(raw) > MAX_HANDOFF_BYTES:
                errors.append(f"handoff.md exceeds {MAX_HANDOFF_BYTES} bytes")
            text = raw.decode("utf-8-sig", errors="replace")
            m = MARKER_RE.search(text)
            if not m:
                warnings.append("handoff.md missing integrity marker (user-maintained)")
            elif text[m.end() :].strip() or _digest(text[: m.start()]) != m.group(1):
                warnings.append("handoff.md body/trailing text modified by user (integrity marker mismatch)")
            cp_m = HANDOFF_CP_RE.search(text)
            if cp_m and valid:
                ho_cp = cp_m.group(1)
                ho_rev = int(cp_m.group(2)) if cp_m.group(2) else None
                if ho_cp != valid[-1]["checkpoint_id"] or (ho_rev is not None and ho_rev != valid[-1]["revision"]):
                    warnings.append(
                        f"handoff.md references stale checkpoint '{ho_cp}' (latest valid snapshot is '{valid[-1]['checkpoint_id']}')"
                    )
                if st and ho_cp != st.get("latest_checkpoint"):
                    warnings.append(
                        f"handoff.md checkpoint '{ho_cp}' disagrees with state.json '{st.get('latest_checkpoint')}'"
                    )
            for lineno, line in enumerate(text.splitlines(), 1):
                if _match_secret_label(line):
                    errors.append(f"handoff.md:{lineno}: potential secret pattern detected")
    else:
        warnings.append("handoff.md missing (run `guardian.py handoff --apply` to regenerate)")

    status = "failed" if errors else ("warning" if warnings else "passed")
    return {
        "ok": len(errors) == 0,
        "status": status,
        "checkpoint_id": valid[-1]["checkpoint_id"] if valid else None,
        "revision": valid[-1]["revision"] if valid else None,
        "warnings": sorted(set(warnings)),
        "errors": sorted(set(errors)),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_res = sub.add_parser("resume")
    p_res.add_argument("--repo", default=".")
    p_res.add_argument("--agent", default=None)
    p_res.add_argument("--takeover", action="store_true")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--repo", default=".")

    p_rec = sub.add_parser("recover")
    p_rec.add_argument("--repo", default=".")
    p_rec.add_argument("--apply", action="store_true")
    p_rec.add_argument("--force-handoff", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "resume":
        out = resume_from_continuity(Path(args.repo), agent=args.agent, takeover=args.takeover)
    elif args.cmd == "verify":
        out = verify_continuity(Path(args.repo))
    else:
        out = recover_continuity(Path(args.repo), apply=args.apply, force_handoff=args.force_handoff)
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
