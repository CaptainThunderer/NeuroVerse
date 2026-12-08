"""Path validation and safe, read-only file access.

Nothing here ever writes to the scanned repository. Files are opened with
``O_NOFOLLOW`` where available so a symlink swapped in after discovery is not followed.
"""

from __future__ import annotations

import errno
import hashlib
import os
import stat
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from neuroverse.errors import InvalidRepositoryPathError

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)
_CHUNK = 64 * 1024


def resolve_root(path: str | os.PathLike[str], *, allow_broad_root: bool = False) -> Path:
    """Resolve and validate the directory to scan.

    Refuses the filesystem root always, and the user's home directory (or any of its
    parents) unless ``allow_broad_root`` is set, so a typo cannot trigger a scan of
    an entire disk.
    """
    try:
        root = Path(path).expanduser().resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise InvalidRepositoryPathError(f"Path does not exist: {path}") from exc
    except (OSError, RuntimeError) as exc:
        raise InvalidRepositoryPathError(f"Cannot resolve path {path}: {exc}") from exc

    if not root.is_dir():
        raise InvalidRepositoryPathError(f"Not a directory: {root}")
    if root == Path(root.anchor):
        raise InvalidRepositoryPathError("Refusing to scan the filesystem root.")
    if not allow_broad_root and _is_broad(root):
        raise InvalidRepositoryPathError(
            f"Refusing to scan {root}: it is your home directory or one of its parents.\n"
            "NEUROVERSE is designed to analyze a specific project folder rather than your "
            "entire home directory.\n"
            "Example:\n"
            f'  cd "{root / "Desktop" / "MyProject"}"\n'
            "  neuroverse scan .\n"
            "  neuroverse visualize .\n"
            "Advanced override (not recommended for routine use): "
            "pass allow_broad_root=True (CLI: --allow-broad-root)."
        )
    return root


def _is_broad(root: Path) -> bool:
    try:
        home = Path.home().resolve()
    except (OSError, RuntimeError):
        return False
    if home == Path(home.anchor):
        return False
    return root == home or root in home.parents


def is_within(root: Path, candidate: Path) -> bool:
    """True if ``candidate`` (after resolving symlinks) lies inside ``root``."""
    try:
        candidate.resolve().relative_to(root.resolve())
    except (ValueError, OSError, RuntimeError):
        return False
    return True


def to_posix(*parts: str) -> str:
    """Join path parts into a repository-relative POSIX path."""
    return str(PurePosixPath(*parts)) if parts else ""


def open_regular_file(path: Path) -> BinaryIO:
    """Open a regular file read-only without following a final symlink."""
    fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | _O_BINARY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "not a regular file", str(path))
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def read_bytes_safe(path: Path, max_bytes: int) -> bytes:
    """Read a whole regular file, raising ``OSError(EFBIG)`` if it exceeds ``max_bytes``."""
    with open_regular_file(path) as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise OSError(errno.EFBIG, "file exceeds size limit", str(path))
    return data


def read_head(path: Path, count: int = 128) -> bytes:
    """Read the first ``count`` bytes of a regular file."""
    with open_regular_file(path) as handle:
        return handle.read(count)


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 digest of a regular file, streaming its content."""
    digest = hashlib.sha256()
    with open_regular_file(path) as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
