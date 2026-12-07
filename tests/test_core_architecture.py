"""Tests for Phase 1 core architecture: registry ordering, metadata, and cancellation."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

import pytest

from neuroverse import CancellationToken, Project, ScanCancelledError
from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.registry import AnalyzerRegistry, default_registry
from neuroverse.errors import ConfigurationError
from neuroverse.scanner.pipeline import scan_repository


class _DummyAnalyzer(Analyzer):
    name: ClassVar[str] = "dummy"

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _SecondAnalyzer(Analyzer):
    name: ClassVar[str] = "second"
    depends_on: ClassVar[tuple[str, ...]] = ("first",)
    order: ClassVar[int] = 10

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _FirstAnalyzer(Analyzer):
    name: ClassVar[str] = "first"
    order: ClassVar[int] = 50

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _BrokenDepAnalyzer(Analyzer):
    name: ClassVar[str] = "broken-dep"
    depends_on: ClassVar[tuple[str, ...]] = ("missing",)

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _CycleA(Analyzer):
    name: ClassVar[str] = "cycle-a"
    depends_on: ClassVar[tuple[str, ...]] = ("cycle-b",)

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _CycleB(Analyzer):
    name: ClassVar[str] = "cycle-b"
    depends_on: ClassVar[tuple[str, ...]] = ("cycle-a",)

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        return AnalyzerResult()


class _FailingAnalyzer(Analyzer):
    name: ClassVar[str] = "failing"
    order: ClassVar[int] = 1

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        raise RuntimeError("boom")


def test_default_registry_metadata_and_order() -> None:
    registry = default_registry()
    enabled = registry.enabled()
    names = [a.name for a in enabled]
    assert names == [
        "manifests",
        "python-imports",
        "python-routes",
        "js-ts-ast",
        "polyglot-structural",
        "js-api",
        "js-routes",
    ]
    routes_meta = next(a.metadata() for a in enabled if a.name == "python-routes")
    assert routes_meta.depends_on == ("python-imports",)
    assert "routes" in routes_meta.capabilities


def test_registry_topological_order_respects_depends_on() -> None:
    registry = AnalyzerRegistry([_SecondAnalyzer(), _FirstAnalyzer()])
    assert [a.name for a in registry.enabled()] == ["first", "second"]


def test_registry_rejects_duplicate_unknown_and_cyclic_dependencies() -> None:
    with pytest.raises(ConfigurationError, match="already registered"):
        AnalyzerRegistry([_DummyAnalyzer(), _DummyAnalyzer()])

    bad_dep = AnalyzerRegistry([_BrokenDepAnalyzer()])
    with pytest.raises(ConfigurationError, match="unknown analyzer"):
        bad_dep.validate()

    cyclic = AnalyzerRegistry([_CycleA(), _CycleB()])
    with pytest.raises(ConfigurationError, match="Cyclic"):
        cyclic.validate()


def test_cancellation_token_aborts_scan(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("x = 1\n", encoding="utf-8")
    token = CancellationToken()
    token.cancel()
    with pytest.raises(ScanCancelledError):
        Project(tmp_path).scan(cancel_token=token)


def test_failing_analyzer_is_isolated_and_recorded(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("import os\n", encoding="utf-8")
    registry = AnalyzerRegistry([_FailingAnalyzer(), _FirstAnalyzer()])
    result = scan_repository(tmp_path, registry=registry)
    assert any(w.code == "analyzer-failed" and "failing" in w.message for w in result.warnings)
