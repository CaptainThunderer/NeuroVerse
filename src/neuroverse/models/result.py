"""Top-level scan result model."""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from neuroverse.models.code import ModuleInfo
from neuroverse.models.common import Confidence, Evidence, NeuroModel
from neuroverse.models.config import ScanConfig
from neuroverse.models.dependencies import DependencyDecl
from neuroverse.models.files import FileInfo, LanguageStat, ScanWarning
from neuroverse.models.findings import Finding
from neuroverse.models.graph import ArchitectureGraph, GeneratorInfo
from neuroverse.models.health import HealthSummary
from neuroverse.models.intelligence import ArchitectureIntelligence, StaticAnalysisReport
from neuroverse.models.routes import ApiIntelligence
from neuroverse.models.testing import TestIntelligence


class GitInfo(NeuroModel):
    commit: str | None = None
    branch: str | None = None
    detached: bool = False


class RepositoryInfo(NeuroModel):
    name: str
    root_path: str
    git: GitInfo | None = None


class FrameworkDetection(NeuroModel):
    name: str
    slug: str
    language: str
    category: str
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)
    evidence_count: int = Field(ge=1, description="Total pieces of evidence (list may be capped).")


class ScanStats(NeuroModel):
    files_total: int = 0
    files_hashed: int = 0
    files_by_role: dict[str, int] = Field(default_factory=dict)
    python_modules: int = 0
    python_parse_failures: int = 0
    imports_total: int = 0
    routes: int = 0
    api_calls: int = 0
    api_matches: int = 0
    findings: int = 0
    dependencies_total: int = 0
    ignored_entries: int = 0
    truncated: bool = False
    graph_nodes: int = 0
    graph_edges: int = 0
    duration_seconds: float = 0.0


class ScanResult(NeuroModel):
    schema_version: str
    generator: GeneratorInfo
    scanned_at: datetime
    repository: RepositoryInfo
    config: ScanConfig
    files: list[FileInfo] = Field(default_factory=list)
    languages: list[LanguageStat] = Field(default_factory=list)
    frameworks: list[FrameworkDetection] = Field(default_factory=list)
    modules: list[ModuleInfo] = Field(default_factory=list)
    dependencies: list[DependencyDecl] = Field(default_factory=list)
    api: ApiIntelligence = Field(default_factory=ApiIntelligence)
    architecture: ArchitectureIntelligence = Field(default_factory=ArchitectureIntelligence)
    static_analysis: StaticAnalysisReport = Field(default_factory=StaticAnalysisReport)
    tests: TestIntelligence = Field(default_factory=TestIntelligence)
    findings: list[Finding] = Field(default_factory=list)
    graph: ArchitectureGraph
    health: HealthSummary
    warnings: list[ScanWarning] = Field(default_factory=list)
    stats: ScanStats

    @property
    def health_score(self) -> float | None:
        """Numeric health score; ``None`` when no evidence-based score exists (always in M1)."""
        return self.health.score
