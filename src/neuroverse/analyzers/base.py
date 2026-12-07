"""Analyzer extension point.

To add an analyzer (for example route discovery in a later milestone): subclass
:class:`Analyzer`, give it a unique ``name``, return an :class:`AnalyzerResult`, and
register it in :func:`neuroverse.analyzers.registry.default_registry`.
Analyzers must be read-only and must never execute repository code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from neuroverse.config import ScanConfig
from neuroverse.models.code import ModuleInfo
from neuroverse.models.dependencies import DependencyDecl
from neuroverse.models.files import FileInfo, ScanWarning
from neuroverse.models.findings import Finding
from neuroverse.models.routes import ApiBaseUrl, ApiCall, RouteDef


@dataclass(slots=True)
class AnalyzerResult:
    """Facts produced by one analyzer; the pipeline merges results from all analyzers."""

    modules: list[ModuleInfo] = field(default_factory=list)
    dependencies: list[DependencyDecl] = field(default_factory=list)
    routes: list[RouteDef] = field(default_factory=list)
    api_calls: list[ApiCall] = field(default_factory=list)
    api_bases: list[ApiBaseUrl] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    warnings: list[ScanWarning] = field(default_factory=list)

    def extend(self, other: AnalyzerResult) -> None:
        self.modules.extend(other.modules)
        self.dependencies.extend(other.dependencies)
        self.routes.extend(other.routes)
        self.api_calls.extend(other.api_calls)
        self.api_bases.extend(other.api_bases)
        self.findings.extend(other.findings)
        self.warnings.extend(other.warnings)


@dataclass(frozen=True, slots=True)
class AnalyzerContext:
    """Read-only inputs handed to every analyzer.

    ``prior`` holds the merged results of analyzers that ran earlier (registry order),
    so later analyzers can build on facts such as parsed Python modules.
    """

    root: Path
    files: tuple[FileInfo, ...]
    config: ScanConfig
    prior: AnalyzerResult | None = None
    cached_modules: dict[str, tuple[str, ModuleInfo]] | None = None


@dataclass(frozen=True, slots=True)
class AnalyzerMetadata:
    """Declarative metadata describing an analyzer's identity and ordering."""

    name: str
    version: str = "1.0.0"
    description: str = ""
    capabilities: tuple[str, ...] = ()
    languages: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    order: int = 100


class Analyzer(ABC):
    """Base class for analyzers."""

    name: ClassVar[str]
    version: ClassVar[str] = "1.0.0"
    description: ClassVar[str] = ""
    capabilities: ClassVar[tuple[str, ...]] = ()
    languages: ClassVar[tuple[str, ...]] = ()
    depends_on: ClassVar[tuple[str, ...]] = ()
    order: ClassVar[int] = 100

    def metadata(self) -> AnalyzerMetadata:
        """Return immutable metadata for registry validation and diagnostics."""
        return AnalyzerMetadata(
            name=self.name,
            version=self.version,
            description=self.description,
            capabilities=self.capabilities,
            languages=self.languages,
            depends_on=self.depends_on,
            order=self.order,
        )

    @abstractmethod
    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        """Analyze the files in ``context``. Must not raise for bad input files."""
