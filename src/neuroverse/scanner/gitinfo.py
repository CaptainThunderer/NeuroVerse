"""Read the current commit/branch straight from ``.git`` files.

Git itself is never executed (so no hooks or configured helpers can run).
"""

from __future__ import annotations

import re
from pathlib import Path

from neuroverse.models.result import GitInfo
from neuroverse.scanner.paths import is_within, read_bytes_safe

_SHA = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
_LIMIT = 64 * 1024


def _read(path: Path) -> str | None:
    try:
        return read_bytes_safe(path, _LIMIT).decode("utf-8", errors="replace").strip()
    except OSError:
        return None


def read_git_info(root: Path) -> GitInfo | None:
    """Return commit and branch if ``root/.git`` is a regular repository directory."""
    git_dir = root / ".git"
    if git_dir.is_symlink() or not git_dir.is_dir():
        return None  # not a repo, a worktree/submodule file, or a symlink: not followed
    head = _read(git_dir / "HEAD")
    if not head:
        return None
    if _SHA.match(head):
        return GitInfo(commit=head, branch=None, detached=True)
    if not head.startswith("ref: "):
        return None
    ref = head[5:].strip()
    if not ref.startswith("refs/") or ".." in ref:
        return None
    branch = ref.removeprefix("refs/heads/") if ref.startswith("refs/heads/") else None
    commit: str | None = None
    ref_file = git_dir / ref
    if is_within(git_dir, ref_file) and not ref_file.is_symlink():
        value = _read(ref_file)
        if value and _SHA.match(value):
            commit = value
    if commit is None:
        packed = _read(git_dir / "packed-refs")
        for line in (packed or "").splitlines():
            if line.endswith(" " + ref):
                candidate = line.split(" ", 1)[0]
                if _SHA.match(candidate):
                    commit = candidate
                break
    return GitInfo(commit=commit, branch=branch, detached=False)
