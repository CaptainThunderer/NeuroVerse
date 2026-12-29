"""Live tests for Windows-native AppContainer + Job Object isolation (win32 only)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows-only native isolation")


def test_windows_appcontainer_enforces_fs_network_and_env_boundaries(tmp_path: Path) -> None:
    from neuroverse.testing.native._windows import run_in_windows_appcontainer

    py_exe = Path(sys.base_prefix) / "python.exe"
    snap_dir = tmp_path / "snap"
    out_dir = tmp_path / "out"
    secret_dir = tmp_path / "host_secret"
    snap_dir.mkdir()
    out_dir.mkdir()
    secret_dir.mkdir()
    (snap_dir / "hello.txt").write_text("READ_OK", encoding="utf-8")
    sentinel = secret_dir / "sentinel.txt"
    sentinel.write_text("HOST_SECRET_DO_NOT_READ", encoding="utf-8")

    probe_py = snap_dir / "probe.py"
    probe_py.write_text(
        f"""
import json, os, socket
from pathlib import Path

results = {{}}
snap = Path({str(snap_dir)!r})
out = Path({str(out_dir)!r})
sentinel = Path({str(sentinel)!r})

results["read_staged"] = (snap / "hello.txt").read_text() == "READ_OK"
try:
    (snap / "hello.txt").write_text("PWNED")
    results["deny_write_staged"] = False
except PermissionError:
    results["deny_write_staged"] = True

(out / "ok.txt").write_text("OK")
results["write_output"] = (out / "ok.txt").read_text() == "OK"

try:
    sentinel.read_text()
    results["deny_read_sentinel"] = False
except PermissionError:
    results["deny_read_sentinel"] = True

for label, fam, addr in (
    ("deny_ipv4", socket.AF_INET, ("1.1.1.1", 80)),
    ("deny_ipv6", socket.AF_INET6, ("2606:4700:4700::1111", 80)),
    ("deny_localhost", socket.AF_INET, ("127.0.0.1", 443)),
):
    try:
        s = socket.socket(fam, socket.SOCK_STREAM)
        s.settimeout(1.0)
        s.connect(addr)
        s.close()
        results[label] = False
    except OSError:
        results[label] = True

results["no_host_secret_env"] = "NV_HOST_SECRET_SENTINEL" not in os.environ
(out / "results.json").write_text(json.dumps(results), encoding="utf-8")
""",
        encoding="utf-8",
    )

    os.environ["NV_HOST_SECRET_SENTINEL"] = "TOP_SECRET_123"
    try:
        res = run_in_windows_appcontainer(
            py_exe,
            ["-I", "-B", str(probe_py)],
            cwd=snap_dir,
            read_only_dirs=(Path(sys.base_prefix), snap_dir),
            writable_dirs=(out_dir,),
            env={},
            timeout_seconds=15.0,
        )
    finally:
        os.environ.pop("NV_HOST_SECRET_SENTINEL", None)

    assert res.exit_code == 0
    assert res.timed_out is False
    assert res.peak_memory_bytes > 0
    results = json.loads((out_dir / "results.json").read_text(encoding="utf-8"))
    for key, val in results.items():
        assert val is True, f"Probe {key} failed: {results}"


def test_windows_appcontainer_timeout_terminates_process(tmp_path: Path) -> None:
    from neuroverse.testing.native._windows import run_in_windows_appcontainer

    py_exe = Path(sys.base_prefix) / "python.exe"
    snap_dir = tmp_path / "snap"
    out_dir = tmp_path / "out"
    snap_dir.mkdir()
    out_dir.mkdir()
    sleeper = snap_dir / "sleep.py"
    sleeper.write_text("import time\ntime.sleep(30)\n", encoding="utf-8")

    res = run_in_windows_appcontainer(
        py_exe,
        ["-I", "-B", str(sleeper)],
        cwd=snap_dir,
        read_only_dirs=(Path(sys.base_prefix), snap_dir),
        writable_dirs=(out_dir,),
        env={},
        timeout_seconds=1.5,
    )
    assert res.timed_out is True
