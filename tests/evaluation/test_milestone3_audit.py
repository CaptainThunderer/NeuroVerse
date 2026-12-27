"""Final verification audit tests for Milestone 3 (cache version, content snapshot, CLI fail-closed)."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from typer.testing import CliRunner

from neuroverse.cli.app import app
from neuroverse.config import ScanConfig
from neuroverse.scanner.pipeline import scan_repository
from neuroverse.storage.cache import ANALYZER_CACHE_VERSION, CACHE_FORMAT_VERSION
from neuroverse.storage.snapshot import capture_snapshot, verify_snapshot


def test_analyzer_cache_version_embedded_in_format_version() -> None:
    assert ANALYZER_CACHE_VERSION in CACHE_FORMAT_VERSION


def test_content_verified_snapshot_catches_same_size_same_mtime_edit(tmp_path: Path) -> None:
    f = tmp_path / "mod.py"
    original = b"x = 1\n"
    f.write_bytes(original)
    st = f.stat()
    sha = hashlib.sha256(original).hexdigest()

    snap = capture_snapshot(tmp_path, ["mod.py"], sha256_by_path={"mod.py": sha})

    # Replace with exact same byte length AND restore exact mtime/atime
    replacement = b"x = 2\n"
    assert len(replacement) == len(original)
    f.write_bytes(replacement)
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))

    # Stat-only mode cannot detect same-size/same-mtime edit (honest limitation)
    stat_res = verify_snapshot(tmp_path, snap, verify_content=False)
    assert stat_res.verification_mode == "stat"
    assert stat_res.consistent is True

    # Content-verified mode catches it immediately
    content_res = verify_snapshot(tmp_path, snap, verify_content=True)
    assert content_res.verification_mode == "content"
    assert content_res.consistent is False
    assert content_res.modified_paths == ("mod.py",)


def test_cached_scan_matches_clean_scan_after_edit_add_delete(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import b\ndef f(): return b.g()\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("def g(): return 1\n", encoding="utf-8")
    cache_dir = tmp_path / ".nv_cache"
    cfg_cached = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))

    # Prime cache
    scan_repository(tmp_path, cfg_cached)

    # Modify a.py, add c.py, delete b.py
    (tmp_path / "a.py").write_text("import c\ndef f(): return c.h()\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("def h(): return 2\n", encoding="utf-8")
    (tmp_path / "b.py").unlink()

    cached_res = scan_repository(tmp_path, cfg_cached)
    clean_res = scan_repository(tmp_path, ScanConfig())

    assert sorted(m.path for m in cached_res.modules) == sorted(m.path for m in clean_res.modules)
    assert sorted(e.id for e in cached_res.graph.edges) == sorted(
        e.id for e in clean_res.graph.edges
    )


def test_cli_test_command_fails_closed_without_subprocess(tmp_path: Path) -> None:
    (tmp_path / "test_x.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    runner = CliRunner()
    with patch.object(subprocess, "run") as mock_run:
        res = runner.invoke(app, ["test", str(tmp_path), "--yes"])
        assert res.exit_code != 0
        mock_run.assert_not_called()
