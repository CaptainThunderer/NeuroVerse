"""Shared test helpers (importable as ``helpers`` because tests/ has no __init__.py)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from neuroverse import ScanConfig, ScanResult, scan_repository

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = REPO_ROOT / "examples"


def make_repo(root: Path, files: dict[str, str | bytes]) -> Path:
    """Create ``files`` (relative path -> content) under ``root`` and return ``root``."""
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            target.write_bytes(content)
        else:
            target.write_text(content, encoding="utf-8")
    return root


def scan(root: Path, **config: Any) -> ScanResult:
    return scan_repository(root, ScanConfig(**config))


def paths(result: ScanResult) -> list[str]:
    return [f.path for f in result.files]


def tree_state(root: Path) -> dict[str, tuple[str, int]]:
    """Snapshot of every file (sha256, mtime_ns) and directory under root."""
    state: dict[str, tuple[str, int]] = {}
    for current, dirs, names in os.walk(root):
        for name in dirs:
            p = Path(current, name)
            state[str(p.relative_to(root)) + "/"] = ("", p.stat().st_mtime_ns)
        for name in names:
            p = Path(current, name)
            if p.is_symlink():
                state[str(p.relative_to(root))] = ("symlink:" + os.readlink(p), 0)
            else:
                digest = hashlib.sha256(p.read_bytes()).hexdigest()
                state[str(p.relative_to(root))] = (digest, p.stat().st_mtime_ns)
    return state


def normalized(result: ScanResult) -> dict[str, Any]:
    """Dump a result with run-specific fields removed, for determinism comparisons."""
    data = result.model_dump(mode="json")
    data.pop("scanned_at")
    data["stats"].pop("duration_seconds")
    return data


def can_symlink(tmp: Path) -> bool:
    try:
        (tmp / "_probe_target").write_text("x")
        os.symlink(tmp / "_probe_target", tmp / "_probe_link")
    except (OSError, NotImplementedError):
        return False
    return True
