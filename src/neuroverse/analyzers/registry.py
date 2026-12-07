"""Analyzer registry."""

from __future__ import annotations

from collections.abc import Iterable

from neuroverse.analyzers.base import Analyzer
from neuroverse.analyzers.js_api import JsApiAnalyzer
from neuroverse.analyzers.manifests import ManifestAnalyzer
from neuroverse.analyzers.polyglot import PolyglotAnalyzer
from neuroverse.analyzers.python_imports import PythonImportAnalyzer
from neuroverse.analyzers.routes_js import JsRouteAnalyzer
from neuroverse.analyzers.routes_python import PythonRouteAnalyzer
from neuroverse.analyzers.tree_sitter_js import JsTsAnalyzer
from neuroverse.errors import ConfigurationError


class AnalyzerRegistry:
    """Ordered, dependency-aware collection of analyzers, keyed by unique name."""

    def __init__(self, analyzers: Iterable[Analyzer] = ()) -> None:
        self._analyzers: dict[str, Analyzer] = {}
        self._registration_order: dict[str, int] = {}
        for analyzer in analyzers:
            self.register(analyzer)

    def register(self, analyzer: Analyzer) -> None:
        name = getattr(analyzer, "name", "")
        if not isinstance(name, str) or not name.strip():
            raise ConfigurationError("Analyzer must define a non-empty string 'name'.")
        if name in self._analyzers:
            raise ConfigurationError(f"Analyzer already registered: {name}")
        self._registration_order[name] = len(self._analyzers)
        self._analyzers[name] = analyzer

    @property
    def names(self) -> list[str]:
        return list(self._analyzers)

    def validate(self) -> None:
        """Verify all declared ``depends_on`` targets exist and contain no cycles."""
        for name, analyzer in self._analyzers.items():
            meta = analyzer.metadata()
            for dep in meta.depends_on:
                if dep == name:
                    raise ConfigurationError(f"Analyzer '{name}' cannot depend on itself.")
                if dep not in self._analyzers:
                    raise ConfigurationError(
                        f"Analyzer '{name}' depends on unknown analyzer '{dep}'."
                    )
        self._topological_order(set(self._analyzers))

    def _topological_order(self, active_names: set[str]) -> list[Analyzer]:
        """Return ``active_names`` sorted deterministically respecting ``depends_on``."""
        in_degree: dict[str, int] = {name: 0 for name in active_names}
        dependents: dict[str, list[str]] = {name: [] for name in active_names}
        for name in active_names:
            meta = self._analyzers[name].metadata()
            for dep in meta.depends_on:
                if dep in active_names:
                    in_degree[name] += 1
                    dependents[dep].append(name)

        def _sort_key(name: str) -> tuple[int, int, str]:
            return (
                self._analyzers[name].metadata().order,
                self._registration_order[name],
                name,
            )

        ready = sorted((n for n, deg in in_degree.items() if deg == 0), key=_sort_key)
        ordered: list[Analyzer] = []
        while ready:
            current = ready.pop(0)
            ordered.append(self._analyzers[current])
            for dep_name in dependents[current]:
                in_degree[dep_name] -= 1
                if in_degree[dep_name] == 0:
                    ready.append(dep_name)
                    ready.sort(key=_sort_key)

        if len(ordered) != len(active_names):
            remaining = sorted(n for n, deg in in_degree.items() if deg > 0)
            raise ConfigurationError(
                f"Cyclic analyzer dependencies detected: {', '.join(remaining)}"
            )
        return ordered

    def enabled(self, disabled: Iterable[str] = ()) -> list[Analyzer]:
        """Return analyzers minus ``disabled`` in deterministic dependency order."""
        disabled_set = set(disabled)
        unknown = disabled_set - set(self._analyzers)
        if unknown:
            raise ConfigurationError(
                f"Unknown analyzer(s): {', '.join(sorted(unknown))}. "
                f"Available: {', '.join(self.names)}"
            )
        self.validate()
        active = {name for name in self._analyzers if name not in disabled_set}
        return self._topological_order(active)


def default_registry() -> AnalyzerRegistry:
    """Registry with all built-in analyzers."""
    return AnalyzerRegistry(
        [
            ManifestAnalyzer(),
            PythonImportAnalyzer(),
            PythonRouteAnalyzer(),
            JsTsAnalyzer(),
            PolyglotAnalyzer(),
            JsApiAnalyzer(),
            JsRouteAnalyzer(),
        ]
    )
