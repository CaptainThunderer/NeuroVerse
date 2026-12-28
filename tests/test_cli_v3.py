"""Regression tests for NEUROVERSE V3 CLI reliability and discoverability."""

from __future__ import annotations

import re
import subprocess
import sys

import pytest
from typer.testing import CliRunner

from neuroverse import SCHEMA_VERSION, __version__
from neuroverse.cli import app

runner = CliRunner()
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_RE.sub("", text)


ALL_REGISTERED_COMMANDS = (
    "scan",
    "graph",
    "health",
    "routes",
    "validate",
    "schema",
    "version",
    "analyze",
    "diagnose",
    "test",
    "report",
    "watch",
    "visualize",
    "launch",
    "diff-impact",
    "coverage",
    "api-specs",
    "deps",
    "taint",
    "trace",
    "dataflow",
    "interproc",
)


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_global_version_option(flag: str) -> None:
    result = runner.invoke(app, [flag])
    assert result.exit_code == 0, result.output
    assert f"neuroverse {__version__} (schema {SCHEMA_VERSION})" in result.output
    assert "Traceback" not in result.output


def test_version_subcommand_matches_global_flag() -> None:
    flag_result = runner.invoke(app, ["--version"])
    cmd_result = runner.invoke(app, ["version"])
    assert flag_result.exit_code == 0
    assert cmd_result.exit_code == 0
    assert flag_result.output.strip() == cmd_result.output.strip()


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_global_help_option_lists_all_commands(flag: str) -> None:
    result = runner.invoke(app, [flag])
    assert result.exit_code == 0, result.output
    output = _plain(result.output)
    assert "Usage:" in output
    assert "-V" in output and "--version" in output
    assert "-h" in output and "--help" in output
    for command in ALL_REGISTERED_COMMANDS:
        assert command in output, f"Missing command {command!r} in {flag} output"


def test_no_arguments_displays_help() -> None:
    result = runner.invoke(app, [])
    assert "Usage:" in result.output
    assert "Traceback" not in result.output


def test_unknown_command_fails_cleanly() -> None:
    result = runner.invoke(app, ["definitely-not-a-command"])
    assert result.exit_code == 2
    assert "No such command" in result.output
    assert "Traceback" not in result.output


def test_invalid_global_option_fails_cleanly() -> None:
    result = runner.invoke(app, ["--definitely-not-an-option"])
    assert result.exit_code == 2
    assert "No such option" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize("command", ALL_REGISTERED_COMMANDS)
@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_every_subcommand_supports_help(command: str, flag: str) -> None:
    result = runner.invoke(app, [command, flag])
    assert result.exit_code == 0, f"{command} {flag} failed: {result.output}"
    assert "Usage:" in result.output
    assert "Traceback" not in result.output


def test_missing_path_fails_cleanly_without_traceback(tmp_path) -> None:
    missing = tmp_path / "does_not_exist_repo"
    result = runner.invoke(app, ["scan", str(missing)])
    assert result.exit_code == 1
    assert "does not exist" in result.output
    assert "Traceback" not in result.output


@pytest.mark.parametrize(
    "args",
    [
        ["--version"],
        ["-V"],
        ["version"],
        ["--help"],
        ["-h"],
    ],
)
def test_python_module_invocation_from_outside_repo(tmp_path, args: list[str]) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "neuroverse", *args],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
    assert "Traceback" not in proc.stderr
    if args[0] in ("--version", "-V", "version"):
        assert f"neuroverse {__version__} (schema {SCHEMA_VERSION})" in proc.stdout
    else:
        assert "Usage:" in proc.stdout


def test_version_does_not_import_optional_viz_dependencies(tmp_path) -> None:
    code = (
        "import sys; "
        "from typer.testing import CliRunner; "
        "from neuroverse.cli import app; "
        "r = CliRunner().invoke(app, ['--version']); "
        "assert r.exit_code == 0; "
        "assert 'fastapi' not in sys.modules, 'fastapi should not be loaded'; "
        "assert 'uvicorn' not in sys.modules, 'uvicorn should not be loaded'; "
        "assert 'watchdog' not in sys.modules, 'watchdog should not be loaded'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r} stdout={proc.stdout!r}"
