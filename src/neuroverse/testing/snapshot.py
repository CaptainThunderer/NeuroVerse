"""NEUROVERSE V3 (M12.2) — Safe, Deterministic, Bounded Repository Snapshot Staging.

Prepares an immutable, verified copy of a repository for a future trusted isolation provider.
- Never writes to the original repository.
- Never executes staged code.
- Never follows symlinks or Windows junctions/reparse points.
- Enforces mandatory sensitive-file exclusions (cannot be overridden by user include rules).
- Streams chunked copies while computing SHA-256 and checking source metadata stability.
- Writes an atomic JSON manifest with canonical integrity digest and zero host-absolute paths.
- Cleans up only staging directories explicitly owned by the current operation.

IMPORTANT: A staged snapshot is controlled *input* for a future isolation provider.
It is **not** a security sandbox on its own, and filename filtering cannot guarantee
secret-free file contents.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import stat
import threading
import uuid
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

from neuroverse.errors import NeuroverseError
from neuroverse.scanner.paths import is_within, open_regular_file, sha256_file

SNAPSHOT_MANIFEST_SCHEMA_VERSION = "1.0"
STAGING_POLICY_VERSION = "m12.2-v1"
MANIFEST_FILENAME = ".neuroverse-snapshot-manifest.json"
_COPY_CHUNK = 64 * 1024
_REPARSE_ATTR = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
_LOG = logging.getLogger(__name__)

MANDATORY_SENSITIVE_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".ssh",
        ".aws",
        ".azure",
        ".gcloud",
        ".kube",
    }
)
MANDATORY_SENSITIVE_FILE_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".git-credentials",
        "credentials.json",
        "service-account.json",
        "id_rsa",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
    }
)
MANDATORY_SENSITIVE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".pem",
        ".key",
        ".p12",
        ".pfx",
        ".p8",
        ".jks",
        ".keystore",
    }
)
DEFAULT_EXCLUDED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".venv",
        "venv",
        "node_modules",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }
)


class SnapshotError(NeuroverseError):
    """Raised when snapshot staging, verification, or cleanup fails safely."""


class SnapshotStatus(StrEnum):
    CREATED = "created"
    VERIFIED = "verified"
    INVALID = "invalid"
    INCOMPLETE = "incomplete"
    CLEANED = "cleaned"


@dataclass(frozen=True, slots=True)
class SnapshotPolicy:
    max_files: int = 10_000
    max_total_bytes: int = 100 * 1024 * 1024
    max_file_bytes: int = 10 * 1024 * 1024
    max_depth: int = 32
    max_path_length: int = 240
    max_manifest_bytes: int = 5 * 1024 * 1024
    extra_excluded_dirs: frozenset[str] = field(default_factory=frozenset)
    extra_excluded_files: frozenset[str] = field(default_factory=frozenset)
    mark_read_only: bool = True

    def __post_init__(self) -> None:
        if self.max_files < 1:
            raise ValueError("max_files must be >= 1.")
        if self.max_total_bytes < 1:
            raise ValueError("max_total_bytes must be >= 1.")
        if self.max_file_bytes < 1:
            raise ValueError("max_file_bytes must be >= 1.")
        if self.max_depth < 1:
            raise ValueError("max_depth must be >= 1.")
        if self.max_path_length < 16:
            raise ValueError("max_path_length must be >= 16.")
        if self.max_manifest_bytes < 256:
            raise ValueError("max_manifest_bytes must be >= 256.")


@dataclass(frozen=True, slots=True)
class SnapshotEntry:
    source_rel_path: str
    snapshot_rel_path: str | None
    status: str  # "included" | "excluded"
    reason: str | None = None
    size_bytes: int = 0
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class SnapshotManifest:
    schema_version: str
    snapshot_id: str
    created_at: str
    policy_version: str
    complete: bool
    included_count: int
    excluded_count: int
    total_copied_bytes: int
    entries: tuple[SnapshotEntry, ...]
    integrity_digest: str


@dataclass(frozen=True, slots=True)
class StagedSnapshot:
    snapshot_id: str
    staging_root: Path
    content_dir: Path
    manifest_path: Path
    manifest: SnapshotManifest
    status: SnapshotStatus
    owner_token: str


def _is_reparse_point(path: Path) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    file_attrs = getattr(st, "st_file_attributes", 0)
    return bool(file_attrs & _REPARSE_ATTR)


def _norm_case(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def _paths_overlap(a: Path, b: Path) -> bool:
    na = _norm_case(a)
    nb = _norm_case(b)
    if na == nb:
        return True
    a_prefix = na if na.endswith(os.sep) else na + os.sep
    b_prefix = nb if nb.endswith(os.sep) else nb + os.sep
    return na.startswith(b_prefix) or nb.startswith(a_prefix)


def _mandatory_sensitive_reason(name: str, is_dir: bool) -> str | None:
    lower = name.lower()
    if is_dir:
        if lower in MANDATORY_SENSITIVE_DIR_NAMES:
            return "sensitive_dir"
        return None
    if lower in MANDATORY_SENSITIVE_FILE_NAMES or lower.startswith(".env."):
        return "sensitive_file"
    if PurePosixPath(lower).suffix in MANDATORY_SENSITIVE_EXTENSIONS:
        return "sensitive_extension"
    return None


def _canonical_manifest_payload(
    *,
    schema_version: str,
    snapshot_id: str,
    created_at: str,
    policy_version: str,
    complete: bool,
    included_count: int,
    excluded_count: int,
    total_copied_bytes: int,
    entries: tuple[SnapshotEntry, ...],
) -> dict[str, Any]:
    return {
        "schema_version": schema_version,
        "snapshot_id": snapshot_id,
        "created_at": created_at,
        "policy_version": policy_version,
        "complete": complete,
        "included_count": included_count,
        "excluded_count": excluded_count,
        "total_copied_bytes": total_copied_bytes,
        "entries": [
            {
                "source_rel_path": e.source_rel_path,
                "snapshot_rel_path": e.snapshot_rel_path,
                "status": e.status,
                "reason": e.reason,
                "size_bytes": e.size_bytes,
                "sha256": e.sha256,
            }
            for e in entries
        ],
    }


def _compute_manifest_digest(payload_without_digest: dict[str, Any]) -> str:
    canonical = json.dumps(payload_without_digest, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(canonical).hexdigest()


def _make_writable_for_cleanup(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for name in filenames:
            fp = dp / name
            try:
                if not _is_reparse_point(fp):
                    os.chmod(fp, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
        for name in dirnames:
            sub = dp / name
            try:
                if not _is_reparse_point(sub):
                    os.chmod(sub, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
            except OSError:
                pass


def _remove_owned_dir(path: Path, expected_parent: Path) -> None:
    if not path.exists():
        return
    if _is_reparse_point(path):
        raise SnapshotError(f"Refusing to remove reparse point: {path}")
    resolved_path = path.resolve()
    resolved_parent = expected_parent.resolve()
    if not resolved_path.is_relative_to(resolved_parent) or resolved_path == resolved_parent:
        raise SnapshotError(
            f"Refusing to remove directory outside owned staging parent: {resolved_path}"
        )
    _make_writable_for_cleanup(resolved_path)
    shutil.rmtree(resolved_path)


def _same_file_identity(a: os.stat_result, b: os.stat_result) -> bool:
    if a.st_size != b.st_size or a.st_mtime_ns != b.st_mtime_ns:
        return False
    # st_ino/st_dev may be 0 on some virtual or network filesystems; compare when present.
    if a.st_dev and b.st_dev and a.st_dev != b.st_dev:
        return False
    return not (a.st_ino and b.st_ino and a.st_ino != b.st_ino)


def _is_valid_manifest_rel_path(rel: object) -> bool:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        return False
    if "\\" in rel or rel.startswith(("/", "//")):
        return False
    if len(rel) >= 2 and rel[1] == ":":
        return False
    parts = rel.split("/")
    return all(part and part not in (".", "..") for part in parts)


def _is_nonneg_int(val: object) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val >= 0


def _copy_file_streaming(
    src: Path,
    dst: Path,
    max_file_bytes: int,
    *,
    cancel_event: threading.Event | None = None,
) -> tuple[int, str]:
    before_lstat = os.lstat(src)
    if not stat.S_ISREG(before_lstat.st_mode) or _is_reparse_point(src):
        raise SnapshotError(f"Source entry is not a regular file: {src.name}")
    if before_lstat.st_size > max_file_bytes:
        raise SnapshotError(
            f"File exceeds max_file_bytes ({before_lstat.st_size} > {max_file_bytes})."
        )

    dst.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    copied = 0
    with open_regular_file(src) as rf:
        before_fstat = os.fstat(rf.fileno())
        if not stat.S_ISREG(before_fstat.st_mode) or not _same_file_identity(
            before_lstat, before_fstat
        ):
            raise SnapshotError(f"Source file changed between inspection and open: {src.name}")
        with dst.open("wb") as wf:
            while chunk := rf.read(_COPY_CHUNK):
                if cancel_event is not None and cancel_event.is_set():
                    raise SnapshotError("Snapshot staging cancelled.")
                copied += len(chunk)
                if copied > max_file_bytes:
                    raise SnapshotError(
                        f"File grew past max_file_bytes ({max_file_bytes}) during copy."
                    )
                digest.update(chunk)
                wf.write(chunk)
            wf.flush()
        after_fstat = os.fstat(rf.fileno())

    after_lstat = os.lstat(src)
    if not _same_file_identity(before_fstat, after_fstat) or not _same_file_identity(
        before_lstat, after_lstat
    ):
        raise SnapshotError(f"Source file changed while staging: {src.name}")

    expected_sha = digest.hexdigest()
    actual_sha = sha256_file(dst)
    if actual_sha != expected_sha:
        raise SnapshotError(f"Staged file SHA-256 mismatch for {src.name}")
    return copied, expected_sha


def _write_manifest_atomic(manifest_path: Path, content: bytes) -> None:
    tmp_path = manifest_path.with_suffix(".tmp")
    with tmp_path.open("wb") as fh:
        fh.write(content)
        fh.flush()
    os.replace(tmp_path, manifest_path)


def create_repository_snapshot(
    source_root: str | os.PathLike[str],
    staging_parent: str | os.PathLike[str],
    *,
    policy: SnapshotPolicy | None = None,
    cancel_event: threading.Event | None = None,
) -> StagedSnapshot:
    """Create an immutable, verified snapshot of ``source_root`` inside ``staging_parent``.

    Builds inside a uniquely named subdirectory under ``staging_parent`` and cleans it up
    completely on any error or limit breach.
    """
    cfg = policy or SnapshotPolicy()
    src_raw = Path(source_root)
    dst_parent_raw = Path(staging_parent)

    if not src_raw.exists() or not src_raw.is_dir():
        raise SnapshotError(
            f"Source repository root does not exist or is not a directory: {src_raw}"
        )
    if _is_reparse_point(src_raw):
        raise SnapshotError("Source repository root must not be a symlink or reparse point.")
    if dst_parent_raw.exists() and _is_reparse_point(dst_parent_raw):
        raise SnapshotError("Staging parent directory must not be a symlink or reparse point.")

    resolved_src = src_raw.resolve(strict=True)
    dst_parent_raw.mkdir(parents=True, exist_ok=True)
    resolved_parent = dst_parent_raw.resolve(strict=True)

    if _paths_overlap(resolved_src, resolved_parent):
        raise SnapshotError(
            "Staging directory must not equal, contain, or reside inside the source repository."
        )

    snapshot_id = uuid.uuid4().hex[:16]
    owner_token = uuid.uuid4().hex
    staging_root = resolved_parent / f"nv-snapshot-{snapshot_id}"
    if staging_root.exists():
        raise SnapshotError(f"Staging destination already exists: {staging_root}")
    content_dir = staging_root / "repo"
    manifest_path = staging_root / MANIFEST_FILENAME

    entries: list[SnapshotEntry] = []
    seen_casefold: set[str] = set()
    included_count = 0
    excluded_count = 0
    total_bytes = 0
    extra_dirs = {d.lower() for d in cfg.extra_excluded_dirs}
    extra_files = {f.lower() for f in cfg.extra_excluded_files}

    try:
        content_dir.mkdir(parents=True, exist_ok=False)

        def _walk(current_dir: Path, rel_parts: tuple[str, ...]) -> None:
            nonlocal included_count, excluded_count, total_bytes
            if cancel_event is not None and cancel_event.is_set():
                raise SnapshotError("Snapshot staging cancelled.")
            if len(rel_parts) > cfg.max_depth:
                raise SnapshotError(f"Directory depth exceeded max_depth ({cfg.max_depth}).")

            try:
                children = sorted(os.scandir(current_dir), key=lambda e: e.name)
            except OSError as exc:
                raise SnapshotError(f"Cannot read directory: {exc}") from exc

            for child in children:
                if cancel_event is not None and cancel_event.is_set():
                    raise SnapshotError("Snapshot staging cancelled.")
                child_path = Path(child.path)
                rel_posix = "/".join((*rel_parts, child.name))
                if len(rel_posix) > cfg.max_path_length:
                    raise SnapshotError(
                        f"Path length exceeded max_path_length ({cfg.max_path_length}): {rel_posix}"
                    )

                if _is_reparse_point(child_path):
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason="symlink_or_reparse_point",
                        )
                    )
                    excluded_count += 1
                    continue

                if not is_within(resolved_src, child_path):
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason="outside_source_root",
                        )
                    )
                    excluded_count += 1
                    continue

                try:
                    st = os.lstat(child_path)
                except OSError:
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason="stat_failed",
                        )
                    )
                    excluded_count += 1
                    continue

                if stat.S_ISDIR(st.st_mode):
                    sens = _mandatory_sensitive_reason(child.name, is_dir=True)
                    if sens is not None:
                        entries.append(
                            SnapshotEntry(
                                source_rel_path=rel_posix,
                                snapshot_rel_path=None,
                                status="excluded",
                                reason=sens,
                            )
                        )
                        excluded_count += 1
                        continue
                    if (
                        child.name.lower() in DEFAULT_EXCLUDED_DIR_NAMES
                        or child.name.lower() in extra_dirs
                    ):
                        entries.append(
                            SnapshotEntry(
                                source_rel_path=rel_posix,
                                snapshot_rel_path=None,
                                status="excluded",
                                reason="excluded_dir",
                            )
                        )
                        excluded_count += 1
                        continue
                    _walk(child_path, (*rel_parts, child.name))
                    continue

                if not stat.S_ISREG(st.st_mode):
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason="unsupported_file_type",
                        )
                    )
                    excluded_count += 1
                    continue

                sens_file = _mandatory_sensitive_reason(child.name, is_dir=False)
                if sens_file is not None:
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason=sens_file,
                        )
                    )
                    excluded_count += 1
                    continue

                if child.name.lower() in extra_files or rel_posix.lower() in extra_files:
                    entries.append(
                        SnapshotEntry(
                            source_rel_path=rel_posix,
                            snapshot_rel_path=None,
                            status="excluded",
                            reason="policy_excluded_file",
                        )
                    )
                    excluded_count += 1
                    continue

                cf = rel_posix.casefold()
                if cf in seen_casefold:
                    raise SnapshotError(f"Case-insensitive path collision detected: {rel_posix}")
                seen_casefold.add(cf)

                if included_count >= cfg.max_files:
                    raise SnapshotError(f"File count exceeded max_files ({cfg.max_files}).")
                if st.st_size > cfg.max_file_bytes:
                    raise SnapshotError(
                        f"File exceeded max_file_bytes ({st.st_size} > {cfg.max_file_bytes}): "
                        f"{rel_posix}"
                    )
                if total_bytes + st.st_size > cfg.max_total_bytes:
                    raise SnapshotError(
                        f"Total snapshot size exceeded max_total_bytes ({cfg.max_total_bytes})."
                    )

                dst_file = content_dir / rel_posix
                copied, digest = _copy_file_streaming(
                    child_path,
                    dst_file,
                    cfg.max_file_bytes,
                    cancel_event=cancel_event,
                )
                if cfg.mark_read_only:
                    with suppress(OSError):
                        os.chmod(dst_file, stat.S_IREAD)
                total_bytes += copied
                included_count += 1
                entries.append(
                    SnapshotEntry(
                        source_rel_path=rel_posix,
                        snapshot_rel_path=rel_posix,
                        status="included",
                        reason=None,
                        size_bytes=copied,
                        sha256=digest,
                    )
                )

        _walk(resolved_src, ())
        entries.sort(key=lambda e: e.source_rel_path)
        created_at = datetime.now(UTC).isoformat()
        payload = _canonical_manifest_payload(
            schema_version=SNAPSHOT_MANIFEST_SCHEMA_VERSION,
            snapshot_id=snapshot_id,
            created_at=created_at,
            policy_version=STAGING_POLICY_VERSION,
            complete=True,
            included_count=included_count,
            excluded_count=excluded_count,
            total_copied_bytes=total_bytes,
            entries=tuple(entries),
        )
        digest = _compute_manifest_digest(payload)
        payload["integrity_digest"] = digest
        manifest_bytes = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
        if len(manifest_bytes) > cfg.max_manifest_bytes:
            raise SnapshotError(
                f"Manifest size exceeded max_manifest_bytes "
                f"({len(manifest_bytes)} > {cfg.max_manifest_bytes})."
            )
        _write_manifest_atomic(manifest_path, manifest_bytes)
        manifest = SnapshotManifest(
            schema_version=SNAPSHOT_MANIFEST_SCHEMA_VERSION,
            snapshot_id=snapshot_id,
            created_at=created_at,
            policy_version=STAGING_POLICY_VERSION,
            complete=True,
            included_count=included_count,
            excluded_count=excluded_count,
            total_copied_bytes=total_bytes,
            entries=tuple(entries),
            integrity_digest=digest,
        )
        return StagedSnapshot(
            snapshot_id=snapshot_id,
            staging_root=staging_root,
            content_dir=content_dir,
            manifest_path=manifest_path,
            manifest=manifest,
            status=SnapshotStatus.CREATED,
            owner_token=owner_token,
        )
    except BaseException:
        try:
            _remove_owned_dir(staging_root, resolved_parent)
        except (OSError, SnapshotError) as cleanup_exc:
            _LOG.warning(
                "Snapshot failure cleanup failed for %s: %s",
                staging_root.name,
                type(cleanup_exc).__name__,
            )
        raise


def verify_repository_snapshot(
    staging_root: str | os.PathLike[str],
) -> tuple[bool, tuple[str, ...]]:
    """Read-only verification of a staged snapshot's manifest, digest, and files."""
    root = Path(staging_root)
    problems: list[str] = []
    if not root.exists() or not root.is_dir() or _is_reparse_point(root):
        return False, ("invalid_or_missing_staging_root",)

    resolved_root = root.resolve()
    manifest_path = resolved_root / MANIFEST_FILENAME
    content_dir = resolved_root / "repo"
    if not manifest_path.is_file() or _is_reparse_point(manifest_path):
        return False, ("missing_or_invalid_manifest",)
    if not content_dir.is_dir() or _is_reparse_point(content_dir):
        return False, ("missing_or_invalid_content_dir",)

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False, ("corrupt_manifest_json",)

    if not isinstance(data, dict):
        return False, ("manifest_not_object",)

    if data.get("schema_version") != SNAPSHOT_MANIFEST_SCHEMA_VERSION:
        problems.append("unsupported_manifest_schema_version")
    if data.get("complete") is not True:
        problems.append("snapshot_incomplete")

    recorded_digest = data.pop("integrity_digest", None)
    try:
        expected_digest = _compute_manifest_digest(data)
    except TypeError:
        return False, ("corrupt_manifest_payload",)
    if not isinstance(recorded_digest, str) or recorded_digest != expected_digest:
        problems.append("manifest_digest_mismatch")

    entries = data.get("entries")
    if not isinstance(entries, list):
        problems.append("entries_not_list")
        return False, tuple(problems)

    expected_files: dict[str, dict[str, Any]] = {}
    seen_casefold: set[str] = set()
    excluded_seen = 0
    computed_total = 0
    resolved_content_dir = content_dir.resolve()
    for entry in entries:
        if not isinstance(entry, dict):
            problems.append("manifest_entry_not_object")
            continue
        status = entry.get("status")
        if status == "excluded":
            excluded_seen += 1
            continue
        if status != "included":
            problems.append(f"invalid_entry_status:{status}")
            continue
        rel = entry.get("snapshot_rel_path")
        if not _is_valid_manifest_rel_path(rel):
            problems.append(f"unsafe_manifest_path:{rel}")
            continue
        assert isinstance(rel, str)
        cf = rel.casefold()
        if cf in seen_casefold:
            problems.append(f"duplicate_manifest_path:{rel}")
            continue
        target = content_dir / rel
        if not target.exists() and not target.is_symlink():
            problems.append(f"missing_staged_file:{rel}")
            continue
        if _is_reparse_point(target):
            problems.append(f"unexpected_symlink:{rel}")
            continue
        try:
            resolved_target = target.resolve()
        except OSError:
            problems.append(f"unresolvable_staged_path:{rel}")
            continue
        if not resolved_target.is_relative_to(resolved_content_dir):
            problems.append(f"path_escape:{rel}")
            continue
        seen_casefold.add(cf)
        expected_files[rel] = entry
        if not target.is_file():
            problems.append(f"missing_staged_file:{rel}")
            continue
        entry_size = entry.get("size_bytes")
        actual_size = target.stat().st_size
        if not _is_nonneg_int(entry_size) or actual_size != entry_size:
            problems.append(f"size_mismatch:{rel}")
        actual_sha = sha256_file(target)
        if not isinstance(entry.get("sha256"), str) or actual_sha != entry.get("sha256"):
            problems.append(f"sha256_mismatch:{rel}")
        computed_total += actual_size

    inc_count = data.get("included_count")
    exc_count = data.get("excluded_count")
    tot_bytes = data.get("total_copied_bytes")
    if not _is_nonneg_int(inc_count) or len(expected_files) != inc_count:
        problems.append("included_count_mismatch")
    if not _is_nonneg_int(exc_count) or excluded_seen != exc_count:
        problems.append("excluded_count_mismatch")
    if not _is_nonneg_int(tot_bytes) or computed_total != tot_bytes:
        problems.append("total_bytes_mismatch")

    # Detect unexpected extra files or symlinks in content_dir.
    actual_rel_files: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(content_dir, followlinks=False):
        dp = Path(dirpath)
        for name in dirnames:
            sub = dp / name
            if _is_reparse_point(sub):
                problems.append(f"unexpected_symlink_dir:{sub.relative_to(content_dir).as_posix()}")
        for name in filenames:
            fp = dp / name
            rel = fp.relative_to(content_dir).as_posix()
            if _is_reparse_point(fp):
                problems.append(f"unexpected_symlink:{rel}")
            actual_rel_files.add(rel)

    for extra in sorted(actual_rel_files - set(expected_files)):
        problems.append(f"unexpected_extra_file:{extra}")

    return (len(problems) == 0), tuple(problems)


def cleanup_repository_snapshot(
    snapshot: StagedSnapshot,
    *,
    allowed_parent: str | os.PathLike[str],
) -> None:
    """Safely delete a previously staged snapshot after strict containment verification."""
    parent = Path(allowed_parent)
    if not parent.exists() or not parent.is_dir() or _is_reparse_point(parent):
        raise SnapshotError(f"Invalid allowed_parent for snapshot cleanup: {parent}")
    if not snapshot.staging_root.name.startswith("nv-snapshot-"):
        raise SnapshotError("Refusing to remove directory without owned snapshot prefix.")
    _remove_owned_dir(snapshot.staging_root, parent)
