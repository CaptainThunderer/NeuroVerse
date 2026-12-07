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
    ) -> TestRunResult:
        """Execute tests in a controlled subprocess. Requires ``authorized=True``."""
        run = execute_tests(
            self.root,
            authorized=authorized,
            framework=framework,
            target=target,
            timeout_seconds=timeout_seconds,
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


# Backwards-compatible legacy handles preserving ``graph()`` as a method
class Neuroverse(Project):
    """Legacy alias for :class:`Project` preserving the ``graph()`` method."""

    def graph(self) -> ArchitectureGraph:  # type: ignore[override]
        """Return the evidence-backed architecture graph."""
        return self._ensure_scan().graph


Neuron = Neuroverse
