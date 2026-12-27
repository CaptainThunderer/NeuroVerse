"""Deterministic repository snapshot identity and drift verification.

Detects files created, deleted, or modified (size/mtime drift) between scan phases.
Does *not* claim OS-level atomic filesystem snapshots.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from neuroverse.scanner.paths import read_bytes_safe


@dataclass(frozen=True, slots=True)
class FileStatStamp:
    rel_path: str
    size_bytes: int
    mtime_ns: int
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class SnapshotRecord:
    snapshot_id: str
    files: dict[str, FileStatStamp] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SnapshotVerification:
    consistent: bool
    modified_paths: tuple[str, ...] = ()
    deleted_paths: tuple[str, ...] = ()
    added_paths: tuple[str, ...] = ()
    verification_mode: str = "stat"  # "stat" | "content"
    note: str = (
        "Snapshot verification detects drift between scan phases; "
        "it is not an OS-level atomic filesystem snapshot."
    )


def compute_snapshot_id(stamps: dict[str, FileStatStamp]) -> str:
    """Compute a deterministic SHA-256 identity over sorted file stamps."""
    h = hashlib.sha256()
    for path in sorted(stamps):
        s = stamps[path]
        h.update(f"{s.rel_path}\0{s.size_bytes}\0{s.mtime_ns}\0{s.sha256 or ''}\n".encode())
    return h.hexdigest()[:16]


def capture_snapshot(
    repo_root: Path,
    rel_paths: list[str],
    *,
    sha256_by_path: dict[str, str] | None = None,
) -> SnapshotRecord:
    """Capture non-mutating stat (and optional SHA-256) stamps under ``repo_root``."""
    stamps: dict[str, FileStatStamp] = {}
    for rel in sorted(rel_paths):
        p = repo_root / rel
        try:
            st = p.lstat()
        except OSError:
            continue
        stamps[rel] = FileStatStamp(
            rel_path=rel,
            size_bytes=st.st_size,
            mtime_ns=st.st_mtime_ns,
            sha256=sha256_by_path.get(rel) if sha256_by_path else None,
        )
    return SnapshotRecord(snapshot_id=compute_snapshot_id(stamps), files=stamps)


def _sha256_file(path: Path, max_bytes: int = 5 * 1024 * 1024) -> str | None:
    try:
        return hashlib.sha256(read_bytes_safe(path, max_bytes)).hexdigest()
    except OSError:
        return None


def verify_snapshot(
    repo_root: Path,
    before: SnapshotRecord,
    *,
    verify_content: bool = False,
    max_file_size_bytes: int = 5 * 1024 * 1024,
    current_paths: set[str] | None = None,
) -> SnapshotVerification:
    """Verify whether any tracked file in ``before`` was modified, deleted, or added.

    When ``verify_content=True`` and ``before`` carries ``sha256`` digests, also detects
    same-size modifications with preserved modification timestamps. When ``current_paths``
    is provided (from a safe repository re-walk), newly created files are also reported.
    """
    modified: list[str] = []
    deleted: list[str] = []
    for rel, old in sorted(before.files.items()):
        p = repo_root / rel
        try:
            st = p.lstat()
        except OSError:
            deleted.append(rel)
            continue
        if st.st_size != old.size_bytes or st.st_mtime_ns != old.mtime_ns:
            modified.append(rel)
            continue
        if verify_content and old.sha256 is not None:
            current_sha = _sha256_file(p, max_file_size_bytes)
            if current_sha is None or current_sha != old.sha256:
                modified.append(rel)
    added = sorted(current_paths - set(before.files)) if current_paths is not None else []
    return SnapshotVerification(
        consistent=(not modified and not deleted and not added),
        modified_paths=tuple(modified),
        deleted_paths=tuple(deleted),
        added_paths=tuple(added),
        verification_mode="content" if verify_content else "stat",
    )
