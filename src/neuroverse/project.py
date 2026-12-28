"""High-level public Python API for NEUROVERSE."""

from __future__ import annotations

import os
from pathlib import Path

from neuroverse.config import ScanConfig
from neuroverse.intelligence.call_chains import analyze_call_chain
from neuroverse.intelligence.impact import analyze_impact
from neuroverse.models.findings import Finding
from neuroverse.models.graph import ArchitectureGraph
from neuroverse.models.health import HealthSummary
from neuroverse.models.intelligence import CallChainReport, ImpactReport
from neuroverse.models.result import ScanResult
from neuroverse.models.routes import ApiIntelligence
from neuroverse.models.testing import TestFramework, TestRunResult
from neuroverse.reports import generate_markdown_report
from neuroverse.scanner.paths import resolve_root
from neuroverse.scanner.pipeline import CancellationToken, ProgressCallback, scan_repository
from neuroverse.storage.db import HistoryStore, default_db_path
from neuroverse.testing.regression import build_test_findings, compare_test_runs
from neuroverse.testing.runner import run_tests as execute_tests
from neuroverse.viz import launch_browser_visualization


class Project:
    """A software repository to scan, analyze, inspect, and visualize.

    >>> project = Project("./my-project")  # doctest: +SKIP
    >>> result = project.scan()            # doctest: +SKIP
    >>> graph = project.graph              # doctest: +SKIP
    >>> project.visualize()                # doctest: +SKIP
    """

    def __init__(
        self,
        path: str | os.PathLike[str],
        config: ScanConfig | None = None,
    ) -> None:
        self.config = config or ScanConfig()
        self.root: Path = resolve_root(path, allow_broad_root=self.config.allow_broad_root)
        self._last_scan: ScanResult | None = None

    def scan(
        self,
        *,
        progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> ScanResult:
        """Scan the repository (read-only) and return the structured result."""
        self._last_scan = scan_repository(
            self.root, self.config, progress=progress, cancel_token=cancel_token
        )
        return self._last_scan

    def analyze(
        self,
        *,
        progress: ProgressCallback | None = None,
        cancel_token: CancellationToken | None = None,
    ) -> ScanResult:
        """Run full repository scan and deterministic static code intelligence."""
        return self.scan(progress=progress, cancel_token=cancel_token)

    def _ensure_scan(self) -> ScanResult:
        return self._last_scan if self._last_scan is not None else self.scan()

    @property
    def graph(self) -> ArchitectureGraph:
        """Return the evidence-backed architecture graph for this repository."""
        return self._ensure_scan().graph

    def diagnose(self, *, progress: ProgressCallback | None = None) -> list[Finding]:
        """Run a scan and return all evidence-backed diagnostic findings."""
        return self.scan(progress=progress).findings

    def security_scan(self) -> list[Finding]:
        """Run optional offline security-pattern analysis (separate from core scan)."""
        from neuroverse.diagnostics.security import run_security_analysis

        res = self._ensure_scan()
        return run_security_analysis(self.root, res.files, res.modules, self.config)

    def routes(self) -> ApiIntelligence:
        """Return discovered backend routes, frontend API calls, and matches."""
        return self._ensure_scan().api

    def health(self) -> HealthSummary:
        """Return the conservative repository health summary."""
        return self._ensure_scan().health

    def impact(self, target: str) -> ImpactReport:
        """Analyze what modules, routes, features, and tests are affected by changing ``target``."""
        return analyze_impact(self._ensure_scan(), target)

    def call_chain(
        self, target: str, *, direction: str = "both", max_depth: int = 5
    ) -> CallChainReport:
        """Trace multi-level callers and callees for ``target``."""
        return analyze_call_chain(
            self._ensure_scan(), target, direction=direction, max_depth=max_depth
        )

    def visualize(
        self,
        *,
        host: str = "127.0.0.1",
        port: int = 0,
        open_browser: bool = True,
        allow_network: bool = False,
    ) -> str:
        """Start the local server (optional ``neuroverse[viz]`` extras) and open the 3D UI."""
        return launch_browser_visualization(
            self.root,
            host=host,
            port=port,
            open_browser=open_browser,
            allow_network=allow_network,
            allow_broad_root=self.config.allow_broad_root,
        )

    def run_tests(
        self,
        *,
        authorized: bool = False,
        framework: TestFramework = TestFramework.PYTEST,
        target: str | None = None,
        timeout_seconds: int = 120,
        save_history: bool = True,
        save_as_baseline: bool = False,
        require_isolation: bool = True,
        isolation_provider: object | None = None,
    ) -> TestRunResult:
        """Execute tests in a controlled subprocess. Requires ``authorized=True``.

        Defaults to ``require_isolation=True`` (fails closed if no enforced isolation
        provider is available on this host).
        """
        run = execute_tests(
            self.root,
            authorized=authorized,
            framework=framework,
            target=target,
            timeout_seconds=timeout_seconds,
            require_isolation=require_isolation,
            isolation_provider=isolation_provider,  # type: ignore[arg-type]
        )
        if save_history:
            store = HistoryStore(default_db_path(self.root))
            baseline = store.get_baseline_test_run(str(self.root))
            regressions = compare_test_runs(run, baseline)
            store.save_test_run(str(self.root), run, as_baseline=save_as_baseline)
            if self._last_scan is not None:
                extra_findings = build_test_findings(run, regressions)
                self._last_scan = self._last_scan.model_copy(
                    update={"findings": self._last_scan.findings + extra_findings}
                )
        return run

    def report(self) -> str:
        """Generate a Markdown diagnostic report for the repository."""
        return generate_markdown_report(self._ensure_scan())

    def diff_impact(self, rev_range: str | None = None) -> list[ImpactReport]:
        """Run optional read-only Git diff impact analysis across changed repository files."""
        from neuroverse.intelligence.diff_impact import get_git_changed_files

        res = self._ensure_scan()
        changed = get_git_changed_files(self.root, rev_range=rev_range)
        return [analyze_impact(res, path) for path in changed]

    def import_coverage(self, coverage_path: str | os.PathLike[str]) -> object:
        """Import a trusted ``coverage.py`` JSON or LCOV report without executing code."""
        from neuroverse.intelligence.coverage_import import (
            import_coverage_py_json,
            import_lcov,
        )

        p = Path(coverage_path)
        if p.suffix.lower() == ".json":
            return import_coverage_py_json(p)
        return import_lcov(p)

    def api_specs(self) -> list[object]:
        """Parse local OpenAPI JSON, GraphQL SDL, and ``.proto`` specs found during scanning."""
        from neuroverse.analyzers.api_specs import (
            ApiSpecOperation,
            parse_graphql_sdl,
            parse_openapi_json,
            parse_proto_services,
        )
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        ops: list[ApiSpecOperation] = []
        for f in res.files:
            if f.skipped_reason is not None:
                continue
            low = f.path.lower()
            if not low.endswith((".json", ".graphql", ".gql", ".proto")):
                continue
            try:
                text = read_bytes_safe(self.root / f.path, self.config.max_file_size_bytes).decode(
                    "utf-8", errors="replace"
                )
            except OSError:
                continue
            if low.endswith(".json"):
                ops.extend(parse_openapi_json(text, f.path))
            elif low.endswith((".graphql", ".gql")):
                ops.extend(parse_graphql_sdl(text, f.path))
            elif low.endswith(".proto"):
                ops.extend(parse_proto_services(text, f.path))
        return list(ops)

    def lockfiles(self) -> list[object]:
        """Parse supported offline lockfiles discovered in the repository."""
        from neuroverse.analyzers.lockfiles import (
            LockfilePackage,
            parse_cargo_lock,
            parse_composer_lock,
            parse_gemfile_lock,
            parse_go_sum,
            parse_package_lock_json,
            parse_package_resolved,
            parse_packages_lock_json,
            parse_pnpm_lock_yaml,
            parse_python_toml_lock,
            parse_yarn_lock,
        )
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        parsers = {
            "go.sum": parse_go_sum,
            "cargo.lock": parse_cargo_lock,
            "composer.lock": parse_composer_lock,
            "gemfile.lock": parse_gemfile_lock,
            "packages.lock.json": parse_packages_lock_json,
            "package.resolved": parse_package_resolved,
            "package-lock.json": parse_package_lock_json,
            "pnpm-lock.yaml": parse_pnpm_lock_yaml,
            "yarn.lock": parse_yarn_lock,
            "poetry.lock": parse_python_toml_lock,
            "uv.lock": parse_python_toml_lock,
            "pdm.lock": parse_python_toml_lock,
        }
        out: list[LockfilePackage] = []
        for f in res.files:
            if f.skipped_reason is not None:
                continue
            name = Path(f.path).name.lower()
            parser = parsers.get(name)
            if parser is None:
                continue
            try:
                text = read_bytes_safe(self.root / f.path, self.config.max_file_size_bytes).decode(
                    "utf-8", errors="replace"
                )
            except OSError:
                continue
            out.extend(parser(text, f.path).packages)
        return list(out)

    def dependencies_reconciled(self) -> list[object]:
        """Reconcile declared manifest dependencies against discovered lockfile packages."""
        from neuroverse.analyzers.lockfiles import LockfilePackage, reconcile_manifest_and_lockfiles

        res = self._ensure_scan()
        locked = [p for p in self.lockfiles() if isinstance(p, LockfilePackage)]
        return list(reconcile_manifest_and_lockfiles(res.dependencies, locked))

    def match_api_specs(self) -> list[object]:
        """Match discovered OpenAPI operations against scanned backend routes."""
        from neuroverse.analyzers.api_specs import ApiSpecOperation, match_openapi_to_routes

        res = self._ensure_scan()
        ops = [o for o in self.api_specs() if isinstance(o, ApiSpecOperation)]
        routes = [(r.id, r.method, r.normalized_path, r.file, r.line) for r in res.api.routes]
        return list(match_openapi_to_routes(ops, routes))

    def analyze_dataflow(self) -> list[object]:
        """Run intraprocedural Python AST data-flow analysis across scanned Python files."""
        from neuroverse.intelligence.dataflow import FunctionDataFlow, analyze_python_dataflow
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        out: list[FunctionDataFlow] = []
        for f in res.files:
            if f.skipped_reason is not None or f.language != "python":
                continue
            try:
                text = read_bytes_safe(self.root / f.path, self.config.max_file_size_bytes).decode(
                    "utf-8", errors="replace"
                )
            except OSError:
                continue
            out.extend(analyze_python_dataflow(f.path, text))
        return list(out)

    def analyze_taint(self) -> list[object]:
        """Run conservative intraprocedural Python taint analysis (context-sensitive sanitizers)."""
        from neuroverse.intelligence.taint import TaintFinding, analyze_python_taint
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        out: list[TaintFinding] = []
        for f in res.files:
            if f.skipped_reason is not None or f.language != "python":
                continue
            try:
                text = read_bytes_safe(self.root / f.path, self.config.max_file_size_bytes).decode(
                    "utf-8", errors="replace"
                )
            except OSError:
                continue
            out.extend(analyze_python_taint(f.path, text))
        return list(out)

    def import_runtime_trace(
        self,
        trace_path: str | os.PathLike[str],
        *,
        expected_repository: str | None = None,
        expected_revision: str | None = None,
    ) -> object:
        """Safely import an external JSONL runtime trace without executing repository code."""
        from neuroverse.intelligence.runtime_trace import import_runtime_trace as _import_trace

        return _import_trace(
            Path(trace_path),
            expected_repository=expected_repository,
            expected_revision=expected_revision,
            repo_root=self.root,
        )

    def runtime_capabilities(self, isolation_provider: object | None = None) -> object:
        """Return honest runtime observation capability discovery without executing code."""
        from neuroverse.intelligence.runtime_observer import observe_capabilities

        return observe_capabilities(isolation_provider)  # type: ignore[arg-type]

    def correlate_runtime_trace(
        self,
        trace_path: str | os.PathLike[str],
        *,
        expected_repository: str | None = None,
        expected_revision: str | None = None,
    ) -> object:
        """Import a runtime trace via strict validation and correlate with static functions."""
        from neuroverse.intelligence.runtime_correlation import (
            StaticFunctionRef,
            correlate_runtime_with_static,
        )
        from neuroverse.intelligence.runtime_trace import import_runtime_trace as _import_trace

        scan_res = self._ensure_scan()
        report = _import_trace(
            Path(trace_path),
            expected_repository=expected_repository,
            expected_revision=expected_revision,
            repo_root=self.root,
        )
        static_fns = [
            StaticFunctionRef(
                id=n.id,
                path=n.path or "",
                name=n.label,
                qualname=n.label,
                line=n.line,
            )
            for n in scan_res.graph.nodes
            if n.kind.value in ("function", "method") and n.path
        ]
        return correlate_runtime_with_static(static_fns, report.events)

    def _python_sources(self) -> dict[str, str]:
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        files: dict[str, str] = {}
        for f in res.files:
            if f.skipped_reason is not None or f.language != "python":
                continue
            try:
                files[f.path] = read_bytes_safe(
                    self.root / f.path, self.config.max_file_size_bytes
                ).decode("utf-8", errors="replace")
            except OSError:
                continue
        return files

    def analyze_interprocedural_dataflow(self) -> object:
        """Run conservative cross-function Python data-flow analysis."""
        from neuroverse.intelligence.interprocedural import analyze_interprocedural

        return analyze_interprocedural(self._python_sources())

    def analyze_interprocedural_taint(self) -> list[object]:
        """Return conservative cross-function Python taint findings."""
        from neuroverse.intelligence.interprocedural import analyze_interprocedural

        return list(analyze_interprocedural(self._python_sources()).taint_findings)

    def _jsts_sources(self) -> dict[str, str]:
        from neuroverse.scanner.paths import read_bytes_safe

        res = self._ensure_scan()
        files: dict[str, str] = {}
        for f in res.files:
            if f.skipped_reason is not None or f.language not in (
                "javascript",
                "typescript",
                "tsx",
            ):
                continue
            try:
                files[f.path] = read_bytes_safe(
                    self.root / f.path, self.config.max_file_size_bytes
                ).decode("utf-8", errors="replace")
            except OSError:
                continue
        return files

    def analyze_jsts_dataflow(self) -> list[object]:
        """Run intraprocedural JavaScript/TypeScript Tree-sitter data-flow analysis."""
        from neuroverse.intelligence.js_dataflow import JsFunctionDataFlow, analyze_jsts_dataflow

        out: list[JsFunctionDataFlow] = []
        for rel, text in sorted(self._jsts_sources().items()):
            out.extend(analyze_jsts_dataflow(rel, text))
        return list(out)

    def analyze_jsts_taint(self) -> list[object]:
        """Run conservative intraprocedural JavaScript/TypeScript taint analysis."""
        from neuroverse.intelligence.js_dataflow import JsTaintFinding, analyze_jsts_taint

        out: list[JsTaintFinding] = []
        for rel, text in sorted(self._jsts_sources().items()):
            out.extend(analyze_jsts_taint(rel, text))
        return list(out)

    def analyze_jsts_interprocedural_dataflow(self) -> object:
        """Run conservative cross-function JavaScript/TypeScript data-flow analysis."""
        from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural

        return analyze_jsts_interprocedural(self._jsts_sources())

    def analyze_jsts_interprocedural_taint(self) -> list[object]:
        """Return conservative cross-function JavaScript/TypeScript taint findings."""
        from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural

        return list(analyze_jsts_interprocedural(self._jsts_sources()).taint_findings)


# Backwards-compatible legacy handles preserving ``graph()`` as a method
class Neuroverse(Project):
    """Legacy alias for :class:`Project` preserving the ``graph()`` method."""

    def graph(self) -> ArchitectureGraph:  # type: ignore[override]
        """Return the evidence-backed architecture graph."""
        return self._ensure_scan().graph


Neuron = Neuroverse
