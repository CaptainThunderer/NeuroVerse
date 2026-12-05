"""Tests for the Python-first Project API and CLI analyze/visualize commands."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from neuroverse import ArchitectureGraph, ConfigurationError, Neuron, Neuroverse, Project
from neuroverse.cli.app import app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_project_aliases_scan_analyze_graph_and_report(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n")

    assert issubclass(Neuroverse, Project)
    assert Neuron is Neuroverse

    project = Project(tmp_path)
    result = project.scan()
    assert result.stats.files_total == 1

    # Modern Python-first property access on Project
    graph = project.graph
    assert isinstance(graph, ArchitectureGraph)
    assert len(graph.nodes) > 0

    # Backwards-compatible method access on Neuroverse / Neuron
    legacy = Neuroverse(tmp_path)
    legacy_graph = legacy.graph()
    assert isinstance(legacy_graph, ArchitectureGraph)
    assert legacy_graph.nodes == graph.nodes

    analyzed = project.analyze()
    assert analyzed.static_analysis.hotspots is not None
    assert "# NEUROVERSE Diagnostic Report" in project.report()


def test_project_visualize_missing_optional_deps_raises_configuration_error(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n")
    project = Project(tmp_path)

    with (
        patch.dict(sys.modules, {"neuroverse.server.app": None}),
        pytest.raises(ConfigurationError, match=r"neuroverse\[viz\]"),
    ):
        project.visualize(open_browser=False)


def test_project_visualize_refuses_non_loopback_host(tmp_path: Path) -> None:
    (tmp_path / "mod.py").write_text("x = 1\n")
    project = Project(tmp_path)

    with pytest.raises(ValueError, match="non-loopback"):
        project.visualize(host="0.0.0.0", port=0, open_browser=False)


def test_cli_analyze_and_visualize_help_and_execution() -> None:
    runner = CliRunner()
    help_res = runner.invoke(app, ["--help"])
    assert help_res.exit_code == 0
    assert "analyze" in help_res.stdout
    assert "visualize" in help_res.stdout
    assert "launch" in help_res.stdout

    res = runner.invoke(app, ["analyze", str(EXAMPLES / "flask_react_app"), "--json"])
    assert res.exit_code == 0
    payload = json.loads(res.stdout)
    assert "static_analysis" in payload
    assert "findings" in payload

    text_res = runner.invoke(app, ["analyze", str(EXAMPLES / "flask_react_app")])
    assert text_res.exit_code == 0
    assert "Static Intelligence:" in text_res.stdout
