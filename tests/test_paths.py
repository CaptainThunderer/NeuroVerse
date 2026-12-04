import hashlib
import os
from pathlib import Path

import pytest

from helpers import can_symlink
from neuroverse.errors import InvalidRepositoryPathError
from neuroverse.scanner.paths import (
    is_within,
    open_regular_file,
    read_bytes_safe,
    resolve_root,
    sha256_file,
)


def test_resolve_root_accepts_directory(tmp_path):
    assert resolve_root(tmp_path) == tmp_path.resolve()


def test_resolve_root_rejects_missing_path(tmp_path):
    with pytest.raises(InvalidRepositoryPathError):
        resolve_root(tmp_path / "nope")


def test_resolve_root_rejects_files(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    with pytest.raises(InvalidRepositoryPathError, match="Not a directory"):
        resolve_root(f)


def test_resolve_root_refuses_filesystem_root_even_with_override():
    anchor = Path(Path.cwd().anchor)
    with pytest.raises(InvalidRepositoryPathError):
        resolve_root(anchor, allow_broad_root=True)


def test_resolve_root_refuses_home_unless_overridden():
    home = Path.home()
    if not home.is_dir() or home == Path(home.anchor):
        pytest.skip("no usable home directory")
    with pytest.raises(InvalidRepositoryPathError, match="home directory"):
        resolve_root(home)
    assert resolve_root(home, allow_broad_root=True) == home.resolve()


def test_sha256_matches_hashlib(tmp_path):
    data = b"hello neuroverse" * 10_000
    f = tmp_path / "blob.bin"
    f.write_bytes(data)
    assert sha256_file(f) == hashlib.sha256(data).hexdigest()


def test_sha256_known_vector(tmp_path):
    f = tmp_path / "abc"
    f.write_bytes(b"abc")
    assert sha256_file(f) == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_read_bytes_safe_enforces_limit(tmp_path):
    f = tmp_path / "big"
    f.write_bytes(b"x" * 100)
    assert len(read_bytes_safe(f, 100)) == 100
    with pytest.raises(OSError):
        read_bytes_safe(f, 99)


def test_open_regular_file_refuses_symlinks_and_directories(tmp_path):
    if not can_symlink(tmp_path) or not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("symlinks/O_NOFOLLOW unavailable")
    (tmp_path / "real.txt").write_text("secret")
    os.symlink(tmp_path / "real.txt", tmp_path / "link.txt")
    with pytest.raises(OSError):
        open_regular_file(tmp_path / "link.txt")
    with pytest.raises(OSError):
        open_regular_file(tmp_path)


def test_is_within(tmp_path):
    inner = tmp_path / "a" / "b"
    inner.mkdir(parents=True)
    assert is_within(tmp_path, inner)
    assert not is_within(inner, tmp_path)
