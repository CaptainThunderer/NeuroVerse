#!/usr/bin/env python3
"""Cross-agent, revision-checked continuity engine under `.neuroverse/guardian/`.

Stores vendor-neutral, bounded, atomic continuity state without touching
`.neuroverse/history.db` or relying on private agent transcripts.
"""

from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import sys
import time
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
MAX_CHECKPOINTS = 20
MAX_HANDOFF_BYTES = 16_384
STALE_LOCK_SECONDS = 30.0
MARKER_RE = re.compile(r"<!--\s*guardian-handoff-sha256:\s*([0-9a-f]{64})\s*-->")


def guardian_dir(repo: Path) -> Path:
    return repo.resolve() / ".neuroverse" / "guardian"


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _redact(text: str) -> tuple[str, bool]:
    if _match_secret_label(text):
        return "[REDACTED — matched secret heuristic]", True
    return text.strip(), False


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _read_yaml_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = parse_yaml_lite(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}


@contextlib.contextmanager
def _acquire_lock(gdir: Path, timeout: float = 5.0) -> Iterator[None]:
    """Short-lived exclusive lock file preventing concurrent agent write corruption."""
    gdir.mkdir(parents=True, exist_ok=True)
    lock_path = gdir / ".lock"
    deadline = time.monotonic() + timeout
    fd: int | None = None
    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time()}\n".encode("ascii"))
        except FileExistsError:
            # Recover stale lock left by a crashed session.
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > STALE_LOCK_SECONDS:
                    lock_path.unlink(missing_ok=True)
                    continue
            except OSError:
                pass
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Could not acquire continuity lock: {lock_path}") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def _parse_modified_entries(items: list[str] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in items or []:
        if ":" in raw:
            p, _, note = raw.partition(":")
            out.append({"path": p.strip().replace("\\", "/"), "reason": note.strip()})
        else:
            out.append({"path": raw.strip().replace("\\", "/"), "reason": "modified"})
    return [e for e in out if e["path"]]


def _parse_test_entries(items: list[str] | None) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for raw in items or []:
        # Format: "cmd => outcome" or plain string
        if "=>" in raw:
            cmd, _, outcome = raw.partition("=>")
            out.append({"command": cmd.strip(), "outcome": outcome.strip()})
        else:
            out.append({"command": raw.strip(), "outcome": "recorded"})
    return [e for e in out if e["command"]]


def _checkpoint_payload_digest(cp: dict[str, Any]) -> str:
    clone = {k: v for k, v in cp.items() if k != "sha256"}
    return _digest(json.dumps(clone, sort_keys=True, ensure_ascii=False))


def _validate_checkpoint_obj(cp: Any) -> list[str]:
    if not isinstance(cp, dict):
        return ["checkpoint is not a JSON object"]
    required = (
        "schema_version", "checkpoint_id", "revision", "timestamp", "task_id",
        "goal", "next_action", "git", "completed_items", "unfinished_items", "sha256",
    )
    errs = [f"missing field '{k}'" for k in required if k not in cp]
    if errs:
        return errs
    if _checkpoint_payload_digest(cp) != cp.get("sha256"):
        errs.append("checkpoint sha256 mismatch (corrupted or tampered)")
    return errs


def _load_index(gdir: Path) -> dict[str, Any]:
    idx_path = gdir / "checkpoints" / "index.json"
    if not idx_path.is_file():
        return {"schema_version": SCHEMA_VERSION, "max_checkpoints": MAX_CHECKPOINTS, "entries": []}
    data = _read_json(idx_path)
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ValueError("checkpoints/index.json is malformed")
    return data


def _load_state(gdir: Path) -> dict[str, Any] | None:
    st_path = gdir / "state.json"
    if not st_path.is_file():
        return None
    data = _read_json(st_path)
    if not isinstance(data, dict):
        raise ValueError("state.json is malformed")
    return data


def _find_latest_valid_checkpoint(gdir: Path) -> tuple[dict[str, Any] | None, list[str]]:
    """Recover the most recent valid checkpoint, skipping corrupted tail entries."""
    warnings: list[str] = []
    cp_dir = gdir / "checkpoints"
    if not cp_dir.is_dir():
        return None, warnings
    try:
        idx = _load_index(gdir)
        candidates = [str(e["checkpoint_id"]) for e in reversed(idx.get("entries", [])) if isinstance(e, dict) and "checkpoint_id" in e]
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        warnings.append(f"index.json unreadable ({exc}); scanning checkpoints directory")
        candidates = sorted((p.stem for p in cp_dir.glob("cp-*.json")), reverse=True)

    for cp_id in candidates:
        cp_path = cp_dir / f"{cp_id}.json"
        if not cp_path.is_file():
            warnings.append(f"checkpoint {cp_id} missing on disk")
            continue
        try:
            cp = _read_json(cp_path)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            warnings.append(f"checkpoint {cp_id} unreadable ({exc}); trying earlier checkpoint")
            continue
        errs = _validate_checkpoint_obj(cp)
        if errs:
            warnings.append(f"checkpoint {cp_id} invalid ({'; '.join(errs)}); trying earlier checkpoint")
            continue
        return cp, warnings
    return None, warnings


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
    encoded = markdown.encode("utf-8")
    if len(encoded) > MAX_HANDOFF_BYTES:
        return False, f"Handoff exceeds {MAX_HANDOFF_BYTES} bytes ({len(encoded)} bytes)"
    target = gdir / "handoff.md"
    if target.exists():
        if target.is_symlink() or not target.is_file():
            return False, "handoff.md is a symlink or non-file"
        existing = target.read_text(encoding="utf-8-sig")
        m = MARKER_RE.search(existing)
        if not m and not force:
            return False, "handoff.md appears user-maintained (missing marker); pass --force to replace"
        if m and (existing[m.end() :].strip() or _digest(existing[: m.start()]) != m.group(1)) and not force:
            return False, "handoff.md was edited by user; pass --force to replace"
    atomic_write_text(target, markdown)
    return True, str(target)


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

    redacted_count = 0

    def r_str(val: str | None, fallback: str = "unknown") -> str:
        nonlocal redacted_count
        if not val:
            return fallback
        clean, was = _redact(val)
        if was:
            redacted_count += 1
        return clean

    def r_list(items: list[str] | None) -> list[str]:
        nonlocal redacted_count
        out: list[str] = []
        for raw in items or []:
            clean, was = _redact(str(raw))
            if was:
                redacted_count += 1
            if clean:
                out.append(clean)
        return out

    # Auto-reference recent decisions from existing durable ledger (no rewriting).
    dec_refs: list[dict[str, str]] = []
    ledger_path = nv / "decisions.jsonl"
    if ledger_path.is_file():
        records, _ = load_ledger(ledger_path)
        for rec in records[-8:]:
            dec_refs.append({"id": str(rec["id"]), "status": str(rec["status"]), "topic": str(rec["topic"])})

    mod_entries = _parse_modified_entries(modified)
    for m in mod_entries:
        m["reason"], was = _redact(m["reason"])
        if was:
            redacted_count += 1
    test_entries = _parse_test_entries(tests)
    for t in test_entries:
        t["command"], was1 = _redact(t["command"])
        t["outcome"], was2 = _redact(t["outcome"])
        if was1 or was2:
            redacted_count += 1

    git_snapshot = {
        "is_git_repo": bool(pf.get("is_git_repo")),
        "branch": str(pf.get("branch", "unknown")) if pf.get("is_git_repo") else "unknown",
        "head": pf.get("head") if pf.get("is_git_repo") else None,
        "dirty": bool(pf.get("dirty")) if pf.get("is_git_repo") else False,
        "staged": list(pf.get("staged", [])),
        "unstaged": list(pf.get("unstaged", [])),
        "untracked": list(pf.get("untracked", [])),
        "conflicts": list(pf.get("conflicts", [])),
        "changed_files": list(pf.get("changed_files", [])),
    }

    def build_for_state(current_state: dict[str, Any] | None) -> tuple[dict[str, Any], str]:
        cur_rev = int(current_state.get("revision", 0)) if current_state else 0
        prev_cp = current_state.get("latest_checkpoint") if current_state else None
        new_rev = cur_rev + 1
        cp_id = f"cp-{new_rev:04d}"
        eff_task = r_str(task_id or (current_state.get("task_id") if current_state else None), "task-0001")
        eff_goal = r_str(goal or (current_state.get("goal") if current_state else None) or str(project_yaml.get("vision") or ""), "unknown")
        eff_milestone = r_str(milestone or str(roadmap_yaml.get("active_milestone") or ""), "unknown")
        eff_next = r_str(next_action or (current_state.get("next_action") if current_state else None), "unknown")

        cp: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "checkpoint_id": cp_id,
            "prev_checkpoint": prev_cp,
            "revision": new_rev,
            "timestamp": _utc_now(),
            "project": str(project_yaml.get("name") or repo.name),
            "task_id": eff_task,
            "agent": r_str(agent, "unknown"),
            "milestone": eff_milestone,
            "goal": eff_goal,
            "acceptance_criteria": r_list(acceptance_criteria),
            "completed_items": r_list(completed),
            "unfinished_items": r_list(unfinished),
            "decision_refs": dec_refs,
            "modified_files": mod_entries,
            "git": git_snapshot,
            "tests": test_entries,
            "blockers": r_list(blockers),
            "open_questions": r_list(questions),
            "next_action": eff_next,
            "relevant_files": r_list(relevant_files) or [m["path"] for m in mod_entries],
        }
        cp["sha256"] = _checkpoint_payload_digest(cp)
        return cp, render_handoff_markdown(cp)

    if not apply:
        cur_state = None
        try:
            cur_state = _load_state(gdir)
        except (OSError, ValueError, json.JSONDecodeError):
            pass
        cur_rev = int(cur_state.get("revision", 0)) if cur_state else 0
        if expected_revision is not None and cur_rev != expected_revision:
            return {
                "ok": False, "action": "conflict",
                "note": f"Revision conflict: expected {expected_revision}, current is {cur_rev}",
                "current_revision": cur_rev,
            }
        cp, md = build_for_state(cur_state)
        return {
            "ok": True, "action": "dry-run", "checkpoint": cp, "handoff_markdown": md,
            "redacted_items": redacted_count, "target_dir": str(gdir),
        }

    with _acquire_lock(gdir):
        cur_state = None
        try:
            cur_state = _load_state(gdir)
        except (OSError, ValueError, json.JSONDecodeError):
            cur_state = None
        cur_rev = int(cur_state.get("revision", 0)) if cur_state else 0
        if expected_revision is not None and cur_rev != expected_revision:
            return {
                "ok": False, "action": "conflict",
                "note": f"Compare-and-swap conflict: expected revision {expected_revision}, actual {cur_rev}. Resume before retrying.",
                "current_revision": cur_rev,
            }
        cp, md = build_for_state(cur_state)
        cp_dir = gdir / "checkpoints"
        cp_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_text(cp_dir / f"{cp['checkpoint_id']}.json", json.dumps(cp, indent=2) + "\n")

        try:
            index = _load_index(gdir)
        except (OSError, ValueError, json.JSONDecodeError):
            index = {"schema_version": SCHEMA_VERSION, "max_checkpoints": MAX_CHECKPOINTS, "entries": []}
        entries = list(index.get("entries", []))
        entries.append({
            "checkpoint_id": cp["checkpoint_id"],
            "revision": cp["revision"],
            "timestamp": cp["timestamp"],
            "agent": cp["agent"],
            "task_id": cp["task_id"],
            "head": cp["git"]["head"],
        })
        while len(entries) > MAX_CHECKPOINTS:
            removed = entries.pop(0)
            old_path = cp_dir / f"{removed.get('checkpoint_id', '')}.json"
            if old_path.is_file():
                try:
                    old_path.unlink()
                except OSError:
                    pass
        index["schema_version"] = SCHEMA_VERSION
        index["max_checkpoints"] = MAX_CHECKPOINTS
        index["entries"] = entries
        atomic_write_text(cp_dir / "index.json", json.dumps(index, indent=2) + "\n")

        new_state = {
            "schema_version": SCHEMA_VERSION,
            "revision": cp["revision"],
            "task_id": cp["task_id"],
            "goal": cp["goal"],
            "next_action": cp["next_action"],
            "latest_checkpoint": cp["checkpoint_id"],
            "updated_at": cp["timestamp"],
            "session_owner": {"agent": cp["agent"], "acquired_at": cp["timestamp"]},
        }
        atomic_write_text(gdir / "state.json", json.dumps(new_state, indent=2) + "\n")

        md_ok, md_info = _write_handoff_safe(gdir, md, force=force_handoff)
        return {
            "ok": md_ok,
            "action": "written" if md_ok else "partial",
            "checkpoint_id": cp["checkpoint_id"],
            "revision": cp["revision"],
            "prev_checkpoint": cp["prev_checkpoint"],
            "redacted_items": redacted_count,
            "handoff": md_info,
            "pruned_count": max(0, (cur_rev + 1) - len(entries)),
            "note": None if md_ok else md_info,
        }


def resume_from_continuity(repo: Path, agent: str | None = None, takeover: bool = False) -> dict[str, Any]:
    """Build a minimal, drift-aware resume brief for a new agent session."""
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    if not gdir.is_dir():
        return {
            "ok": False,
            "status": "skipped",
            "reason": "No .neuroverse/guardian/ continuity state found.",
            "fallback": "Run `guardian.py context --repo .` and `guardian.py preflight --repo .` for proportionate discovery.",
            "files_to_read": ["NEUROVERSE.md"] if (repo / "NEUROVERSE.md").is_file() else [],
        }

    cp, warnings = _find_latest_valid_checkpoint(gdir)
    if cp is None:
        return {
            "ok": False,
            "status": "failed",
            "reason": "No valid checkpoint found in .neuroverse/guardian/checkpoints/.",
            "warnings": warnings,
            "fallback": "Run `guardian.py context --repo .` and `guardian.py preflight --repo .` to rebuild state.",
            "files_to_read": ["NEUROVERSE.md"] if (repo / "NEUROVERSE.md").is_file() else [],
        }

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
        live_changed = {
            p for p in pf.get("changed_files", [])
            if not p.replace("\\", "/").startswith(".neuroverse/guardian/")
        }
        added = sorted(live_changed - rec_changed)
        gone = sorted(rec_changed - live_changed)
        if added:
            drift.append(f"unexpected changed/untracked file(s) since checkpoint: {', '.join(added[:10])}")
        if gone:
            drift.append(f"file(s) no longer dirty since checkpoint: {', '.join(gone[:10])}")

    # Optional advisory session takeover.
    owner = None
    try:
        st = _load_state(gdir)
        owner = st.get("session_owner") if st else None
        if st and takeover and agent:
            with _acquire_lock(gdir):
                st["session_owner"] = {"agent": agent, "acquired_at": _utc_now()}
                atomic_write_text(gdir / "state.json", json.dumps(st, indent=2) + "\n")
                owner = st["session_owner"]
    except (OSError, ValueError, json.JSONDecodeError, TimeoutError) as exc:
        warnings.append(f"state.json check issue: {exc}")

    # Minimal file read set (never whole repo).
    files_to_read: list[str] = []
    if (gdir / "handoff.md").is_file():
        files_to_read.append(".neuroverse/guardian/handoff.md")
    for rel in cp.get("relevant_files", []):
        if rel not in files_to_read:
            files_to_read.append(rel)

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
        "drift": drift,
        "warnings": warnings,
    }


def verify_continuity(repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    gdir = guardian_dir(repo)
    if not gdir.is_dir():
        return {"ok": True, "status": "skipped", "reason": "No .neuroverse/guardian/ directory present"}
    res = resume_from_continuity(repo)
    errors: list[str] = []
    warnings = list(res.get("warnings", [])) + list(res.get("drift", []))
    if not res.get("ok"):
        errors.append(res.get("reason", "Invalid continuity state"))

    handoff = gdir / "handoff.md"
    if handoff.is_file():
        raw = handoff.read_bytes()
        if len(raw) > MAX_HANDOFF_BYTES:
            errors.append(f"handoff.md exceeds {MAX_HANDOFF_BYTES} bytes")
        text = raw.decode("utf-8-sig", errors="replace")
        m = MARKER_RE.search(text)
        if not m:
            warnings.append("handoff.md missing integrity marker (user-maintained)")
        elif text[m.end() :].strip() or _digest(text[: m.start()]) != m.group(1):
            warnings.append("handoff.md body/trailing text modified by user")
        for lineno, line in enumerate(text.splitlines(), 1):
            if _match_secret_label(line):
                errors.append(f"handoff.md:{lineno}: potential secret pattern detected")
    else:
        warnings.append("handoff.md missing (run `guardian.py handoff --apply` to regenerate)")

    status = "failed" if errors else ("warning" if warnings else "passed")
    return {
        "ok": len(errors) == 0,
        "status": status,
        "checkpoint_id": res.get("checkpoint_id"),
        "revision": res.get("revision"),
        "warnings": warnings,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    # Minimal standalone entrypoint; primary interface is `guardian.py`.
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_res = sub.add_parser("resume")
    p_res.add_argument("--repo", default=".")
    p_res.add_argument("--agent", default=None)
    p_res.add_argument("--takeover", action="store_true")
    p_res.add_argument("--json", action="store_true")

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--repo", default=".")
    p_ver.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    out = (
        resume_from_continuity(Path(args.repo), agent=args.agent, takeover=args.takeover)
        if args.cmd == "resume"
        else verify_continuity(Path(args.repo))
    )
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
