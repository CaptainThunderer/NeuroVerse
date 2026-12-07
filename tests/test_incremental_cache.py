"""Tests for Phase 3 incremental scan cache, corruption recovery, and large-repo warnings."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project, ScanConfig
from neuroverse.storage.cache import ScanCache


def test_incremental_cache_preserves_target_repo_when_external_cache_dir(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    cache_dir = tmp_path / "cache"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "b.py").write_text("from a import x\ny = x + 1\n", encoding="utf-8")

    cfg = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
    res1 = Project(repo, cfg).scan()
    assert (cache_dir / "scan_cache.db").is_file()
    assert not (repo / ".neuroverse").exists()

    # Second scan reuses cached hashes and produces identical graph/file hashes.
    res2 = Project(repo, cfg).scan()
    assert [f.sha256 for f in res1.files] == [f.sha256 for f in res2.files]

    # Modify a.py and delete b.py -> cache updates cleanly.
    (repo / "a.py").write_text("x = 999\n", encoding="utf-8")
    (repo / "b.py").unlink()
    res3 = Project(repo, cfg).scan()
    assert len(res3.files) == 1
    assert res3.files[0].sha256 != res1.files[0].sha256


def test_scan_cache_recovers_from_corrupted_sqlite_file(tmp_path: Path) -> None:
    db_path = tmp_path / "scan_cache.db"
    db_path.write_bytes(b"not a valid sqlite database!!!")
    cache = ScanCache(db_path)
    assert cache.load_fingerprints(str(tmp_path)) == {}


def test_large_repo_warning_threshold(tmp_path: Path) -> None:
    for i in range(105):
        (tmp_path / f"m_{i}.py").write_text(f"VAL = {i}\n", encoding="utf-8")
    cfg = ScanConfig(large_repo_warning_threshold=100)
    res = Project(tmp_path, cfg).scan()
    assert any(w.code == "large-repository" for w in res.warnings)
