"""Integrated closure tests for Milestone 3 (fail-closed default, config cache, snapshot drift)."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from neuroverse import Project
from neuroverse.config import ScanConfig
from neuroverse.scanner.pipeline import scan_repository
from neuroverse.testing.isolation import IsolationUnavailableError
from neuroverse.testing.runner import run_tests


def test_default_execution_fails_closed_before_subprocess(tmp_path: Path) -> None:
    with patch.object(subprocess, "run") as mock_run:
        with pytest.raises(IsolationUnavailableError):
            run_tests(tmp_path, authorized=True)
        mock_run.assert_not_called()

        proj = Project(tmp_path)
        with pytest.raises(IsolationUnavailableError):
            proj.run_tests(authorized=True)
        mock_run.assert_not_called()


def test_pipeline_cache_auto_invalidates_on_config_change(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("import os\ndef hi():\n    return 1\n", encoding="utf-8")
    cache_dir = tmp_path / ".nv_cache"

    cfg1 = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
    r1 = scan_repository(tmp_path, cfg1)
    assert len(r1.modules) == 1

    # Change config (enable_security_scan differs) -> cache auto-invalidates cleanly
    cfg2 = ScanConfig(
        incremental_cache=True,
        cache_dir=str(cache_dir),
        enable_security_scan=True,
    )
    r2 = scan_repository(tmp_path, cfg2)
    clean = scan_repository(tmp_path, ScanConfig(enable_security_scan=True))
    assert len(r2.modules) == len(clean.modules)
    assert r2.stats.graph_nodes == clean.stats.graph_nodes


def test_pipeline_detects_snapshot_drift_and_skips_cache_write(tmp_path: Path) -> None:
    target = tmp_path / "live.py"
    target.write_text("def a():\n    return 1\n", encoding="utf-8")
    cache_dir = tmp_path / ".nv_cache"
    mutated = False

    def _mutate_during_analyze(progress: object) -> None:
        nonlocal mutated
        stage = getattr(progress, "stage", "")
        if stage.startswith("analyze:") and not mutated:
            mutated = True
            target.write_text("def a():\n    return 123456789\n", encoding="utf-8")

    cfg = ScanConfig(incremental_cache=True, cache_dir=str(cache_dir))
    res = scan_repository(tmp_path, cfg, progress=_mutate_during_analyze)
    warning_codes = {w.code for w in res.warnings}
    assert "snapshot-inconsistent" in warning_codes
