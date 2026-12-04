import os

import pytest

from helpers import can_symlink, make_repo, paths, scan, tree_state
from neuroverse import ScanConfig
from neuroverse.scanner.walker import walk_repository


def test_files_are_sorted_and_posix_relative(tmp_path):
    make_repo(tmp_path, {"b/z.py": "", "a.py": "", "b/a.py": ""})
    assert paths(scan(tmp_path)) == ["a.py", "b/a.py", "b/z.py"]


def test_empty_repository(tmp_path):
    result = scan(tmp_path)
    assert result.files == []
    assert result.graph.nodes[0].id == "repo"
    assert result.graph.edges == []


def test_symlinks_are_never_followed(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symlinks unavailable")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("SECRET = 1\n")
    repo = tmp_path / "repo"
    make_repo(repo, {"real.py": ""})
    os.symlink(outside, repo / "linked_dir")
    os.symlink(outside / "secret.py", repo / "linked_file.py")
    result = scan(repo)
    assert paths(result) == ["real.py"]
    skipped = {w.path for w in result.warnings if w.code == "symlink-skipped"}
    assert skipped == {"linked_dir", "linked_file.py"}


def test_symlink_loop_terminates(tmp_path):
    if not can_symlink(tmp_path):
        pytest.skip("symlinks unavailable")
    repo = tmp_path / "repo"
    make_repo(repo, {"a/x.py": ""})
    os.symlink(repo, repo / "a" / "loop")
    assert paths(scan(repo)) == ["a/x.py"]


def test_max_files_truncates_with_warning(tmp_path):
    make_repo(tmp_path, {f"f{i}.txt": "" for i in range(10)})
    result = scan(tmp_path, max_files=4)
    assert len(result.files) == 4
    assert result.stats.truncated
    assert any(w.code == "max-files-reached" for w in result.warnings)


def test_walk_does_not_modify_repository(tmp_path):
    make_repo(tmp_path, {"a.py": "import os\n", ".gitignore": "x\n", "d/e.txt": "e"})
    before = tree_state(tmp_path)
    walk_repository(tmp_path, ScanConfig())
    assert tree_state(tmp_path) == before


def test_special_files_are_skipped(tmp_path):
    if not hasattr(os, "mkfifo"):
        pytest.skip("mkfifo unavailable")
    make_repo(tmp_path, {"a.py": ""})
    os.mkfifo(tmp_path / "pipe")
    assert paths(scan(tmp_path)) == ["a.py"]
