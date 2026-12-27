"""Milestone 3 final sign-off tests (content-verified normal scan + untrusted provider rejection)."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from neuroverse import Project
from neuroverse.config import ScanConfig
from neuroverse.testing.isolation import (
    IsolationCapabilities,
    IsolationUnavailableError,
    ensure_enforced_isolation,
)
from neuroverse.testing.runner import run_tests


def test_normal_project_scan_detects_same_size_same_mtime_drift(tmp_path: Path) -> None:
    target = tmp_path / "mod.py"
    original = b"val = 1\n"
    target.write_bytes(original)
    st = target.stat()
    mutated = False

    def _replace_same_size_same_mtime(progress: object) -> None:
        nonlocal mutated
        stage = getattr(progress, "stage", "")
        if stage.startswith("analyze:") and not mutated:
            mutated = True
            replacement = b"val = 2\n"
            assert len(replacement) == len(original)
            target.write_bytes(replacement)
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))

    proj = Project(tmp_path, ScanConfig(incremental_cache=True, cache_dir=str(tmp_path / ".nv")))
    res = proj.scan(progress=_replace_same_size_same_mtime)
    snap_warnings = [w for w in res.warnings if w.code == "snapshot-inconsistent"]
    assert len(snap_warnings) == 1
    assert "mode=content" in snap_warnings[0].message
    assert "mod.py" in snap_warnings[0].message


class _SpoofedProvider:
    def capabilities(self) -> IsolationCapabilities:
        return IsolationCapabilities(
            provider_name="spoofed-unverified-provider",
            network_isolated=True,
            filesystem_restricted=True,
            process_limits=True,
        )


def test_spoofed_isolation_provider_is_rejected_before_subprocess(tmp_path: Path) -> None:
    with pytest.raises(IsolationUnavailableError, match="TRUSTED_ISOLATION_PROVIDERS"):
        ensure_enforced_isolation(_SpoofedProvider())

    with patch.object(subprocess, "run") as mock_run:
        with pytest.raises(IsolationUnavailableError, match="TRUSTED_ISOLATION_PROVIDERS"):
            run_tests(tmp_path, authorized=True, isolation_provider=_SpoofedProvider())
        mock_run.assert_not_called()
