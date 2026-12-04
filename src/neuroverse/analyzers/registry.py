"""Analyzer registry."""

from __future__ import annotations

from collections.abc import Iterable

from neuroverse.analyzers.base import Analyzer
from neuroverse.analyzers.js_api import JsApiAnalyzer
from neuroverse.analyzers.manifests import ManifestAnalyzer
from neuroverse.analyzers.python_imports import PythonImportAnalyzer
from neuroverse.analyzers.routes_python import PythonRouteAnalyzer
from neuroverse.analyzers.tree_sitter_js import JsTsAnalyzer
from neuroverse.errors import ConfigurationError


class AnalyzerRegistry:
    """Ordered collection of analyzers, keyed by unique name."""

    def __init__(self, analyzers: Iterable[Analyzer] = ()) -> None:
        self._analyzers: dict[str, Analyzer] = {}
        for analyzer in analyzers:
            self.register(analyzer)

    def register(self, analyzer: Analyzer) -> None:
        if analyzer.name in self._analyzers:
            raise ConfigurationError(f"Analyzer already registered: {analyzer.name}")
        self._analyzers[analyzer.name] = analyzer

    @property
    def names(self) -> list[str]:
        return list(self._analyzers)

    def enabled(self, disabled: Iterable[str] = ()) -> list[Analyzer]:
        """Return analyzers minus ``disabled``; unknown names raise ``ConfigurationError``."""
        disabled_set = set(disabled)
        unknown = disabled_set - set(self._analyzers)
        if unknown:
            raise ConfigurationError(
                f"Unknown analyzer(s): {', '.join(sorted(unknown))}. "
                f"Available: {', '.join(self.names)}"
            )
        return [a for name, a in self._analyzers.items() if name not in disabled_set]


def default_registry() -> AnalyzerRegistry:
    """Registry with all built-in analyzers."""
    return AnalyzerRegistry(
        [
            ManifestAnalyzer(),
            PythonImportAnalyzer(),
            PythonRouteAnalyzer(),
            JsTsAnalyzer(),
            JsApiAnalyzer(),
        ]
    )
