"""Tests for Phase 2 static code intelligence upgrades."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project


def test_dynamic_relationships_and_dead_code_protection(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        """
import importlib

HANDLERS = {}

def handle_ping():
    return "pong"

HANDLERS["ping"] = handle_ping

def load_plugin(name):
    mod = importlib.import_module(name)
    fn = getattr(mod, "run")
    setattr(mod, "patched", True)
    return globals().get("x"), fn

class Base:
    def render(self):
        return 1

class Child(Base):
    def render(self):
        return 2
""".lstrip(),
        encoding="utf-8",
    )

    result = Project(tmp_path).scan()
    mod = next(m for m in result.modules if m.path == "app.py")
    kinds = {r.kind: r for r in mod.dynamic_relationships}

    assert "dynamic-import" in kinds
    assert kinds["dynamic-import"].resolution_status == "unresolved"
    assert "runtime" in kinds["dynamic-import"].reason.lower()

    assert "getattr-setattr" in kinds
    assert "monkey-patch" in kinds
    assert "reflection" in kinds
    assert "container-dispatch" in kinds
    assert "inheritance-override" in kinds

    dead_symbols = {d.symbol_name for d in result.static_analysis.dead_code}
    # handle_ping is stored in HANDLERS container so it must not be flagged dead.
    assert "handle_ping" not in dead_symbols


def test_impact_report_depths_functions_and_evidence(tmp_path: Path) -> None:
    (tmp_path / "core.py").write_text(
        "def helper():\n    return 42\n",
        encoding="utf-8",
    )
    (tmp_path / "service.py").write_text(
        "from core import helper\n\ndef run_service():\n    return helper()\n",
        encoding="utf-8",
    )
    (tmp_path / "api.py").write_text(
        "from service import run_service\n\ndef endpoint():\n    return run_service()\n",
        encoding="utf-8",
    )

    proj = Project(tmp_path)
    proj.scan()
    report = proj.impact("core.py")

    assert "module:service.py" in report.direct_dependents
    assert "module:api.py" in report.transitive_dependents
    assert report.dependency_depths["module:service.py"] == 1
    assert report.dependency_depths["module:api.py"] == 2
    assert len(report.evidence_summary) >= 1
