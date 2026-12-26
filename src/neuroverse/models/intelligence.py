"""Models for M4/M14 dependency intelligence, static analysis, and impact simulation."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import Confidence, Evidence, NeuroModel
from neuroverse.models.findings import Severity


class CycleEdge(NeuroModel):
    """A single import link participating in a dependency cycle or SCC."""

    source: str
    target: str
    line: int | None = Field(default=None, ge=1)
    statement: str = ""
    resolution_status: str = "confirmed"
    confidence: Confidence = Confidence.HIGH


class CircularDependency(NeuroModel):
    """A cycle in the internal module import graph."""

    cycle: list[str] = Field(min_length=2, description="Ordered module paths forming the cycle.")
    node_ids: list[str] = Field(default_factory=list)
    edges: list[CycleEdge] = Field(default_factory=list)
    all_confirmed: bool = True


class StronglyConnectedComponent(NeuroModel):
    """A strongly connected component of size >= 2 (or self-loop) in module dependencies."""

    id: str
    modules: list[str] = Field(default_factory=list)
    node_ids: list[str] = Field(default_factory=list)
    edge_count: int = 0
    edges: list[CycleEdge] = Field(default_factory=list)
    all_confirmed: bool = True


class FeatureCluster(NeuroModel):
    """A discovered logical feature or architectural subsystem."""

    id: str
    name: str
    kind: str = "subsystem"
    module_paths: list[str] = Field(default_factory=list)
    file_paths: list[str] = Field(default_factory=list)
    route_ids: list[str] = Field(default_factory=list)
    test_paths: list[str] = Field(default_factory=list)
    finding_ids: list[str] = Field(default_factory=list)


class CallChainNode(NeuroModel):
    """A callable, route, or unresolved call site inside a traced call chain."""

    id: str
    label: str
    kind: str
    path: str | None = None
    line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    depth: int = 0
    is_recursive: bool = False
    is_entry_point: bool = False


class CallChainEdge(NeuroModel):
    """A caller -> callee step in a traced call chain."""

    source_id: str
    target_id: str
    source_label: str
    target_label: str
    path: str | None = None
    line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    resolution_status: str = "confirmed"
    confidence: Confidence = Confidence.HIGH
    is_recursive: bool = False


class CallChainPath(NeuroModel):
    """An acyclic execution path from an origin or root callable."""

    steps: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    has_cycle: bool = False
    has_unresolved: bool = False


class CallChainReport(NeuroModel):
    """Multi-level caller/callee call chain exploration report."""

    target: str
    target_label: str = ""
    direction: str = "both"
    max_depth: int = 5
    nodes: list[CallChainNode] = Field(default_factory=list)
    edges: list[CallChainEdge] = Field(default_factory=list)
    downstream_paths: list[CallChainPath] = Field(default_factory=list)
    upstream_paths: list[CallChainPath] = Field(default_factory=list)
    recursive_cycles: list[list[str]] = Field(default_factory=list)
    unresolved_calls: list[CallChainEdge] = Field(default_factory=list)
    confirmed_edge_count: int = 0
    heuristic_edge_count: int = 0
    unresolved_count: int = 0


class DeadCodeConfidence(StrEnum):
    CONFIRMED = "confirmed"
    LIKELY = "likely"
    UNCERTAIN = "uncertain"


class DeadCodeKind(StrEnum):
    UNUSED_IMPORT = "unused-import"
    UNUSED_FUNCTION = "unused-function"
    UNUSED_CLASS = "unused-class"
    UNUSED_METHOD = "unused-method"
    UNUSED_MODULE = "unused-module"
    UNUSED_EXPORT = "unused-export"


class DeadCodeFinding(NeuroModel):
    """Potentially unused import, symbol, module, or export with evidence."""

    id: str
    kind: DeadCodeKind
    symbol_name: str
    node_id: str | None = None
    path: str
    line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    confidence: DeadCodeConfidence
    severity: Severity = Severity.INFO
    reason: str
    evidence: list[Evidence] = Field(min_length=1)


class ComplexityMetric(NeuroModel):
    """Deterministic structural complexity metrics for a callable, class, or module."""

    id: str
    target_id: str
    name: str
    kind: str
    language: str
    path: str
    line: int = Field(default=1, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    cyclomatic_complexity: int | None = Field(default=None, ge=1)
    line_count: int | None = Field(default=None, ge=1)
    nesting_depth: int | None = Field(default=None, ge=0)
    parameter_count: int | None = Field(default=None, ge=0)
    method_count: int | None = Field(default=None, ge=0)
    structural_complexity: float | None = Field(default=None, ge=0.0)
    exceeded_thresholds: list[str] = Field(default_factory=list)
    severity: Severity = Severity.INFO
    explanation: str = ""


class HotspotBreakdown(NeuroModel):
    """Underlying structural indicators contributing to a hotspot score."""

    incoming_dependencies: int = 0
    outgoing_dependencies: int = 0
    call_relationships: int = 0
    max_cyclomatic: int | None = None
    structural_complexity: float | None = None
    cycle_participations: int = 0
    symbol_count: int = 0
    unresolved_relationships: int = 0


class HotspotEntry(NeuroModel):
    """Deterministic structural hotspot score and breakdown for a module or file."""

    id: str
    node_id: str
    name: str
    kind: str
    path: str
    line: int = Field(default=1, ge=1)
    score: float = Field(ge=0.0, le=100.0)
    rank: int = Field(ge=1)
    severity: Severity = Severity.INFO
    indicators: HotspotBreakdown = Field(default_factory=HotspotBreakdown)
    explanations: list[str] = Field(default_factory=list)


class BoundaryRule(NeuroModel):
    """Configurable rule forbidding dependencies from one subsystem/pattern to another."""

    name: str
    source_pattern: str
    forbidden_target_pattern: str
    description: str = ""
    severity: Severity = Severity.WARNING


class BoundaryViolationKind(StrEnum):
    CROSS_SUBSYSTEM = "unexpected-cross-subsystem"
    CIRCULAR_SUBSYSTEM = "circular-subsystem"
    HIGHLY_COUPLED = "highly-coupled-module"
    LAYERING_VIOLATION = "layering-violation"
    EXCESSIVE_RESPONSIBILITY = "excessive-responsibility"


class BoundaryViolation(NeuroModel):
    """Architectural boundary, layering, coupling, or responsibility finding."""

    id: str
    kind: BoundaryViolationKind
    title: str
    message: str
    source_subsystem: str | None = None
    target_subsystem: str | None = None
    node_id: str | None = None
    path: str
    line: int | None = Field(default=None, ge=1)
    severity: Severity = Severity.WARNING
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = Field(min_length=1)


class StaticAnalysisReport(NeuroModel):
    """Aggregated M14 deterministic static analysis and structural intelligence."""

    sccs: list[StronglyConnectedComponent] = Field(default_factory=list)
    dead_code: list[DeadCodeFinding] = Field(default_factory=list)
    complexity_metrics: list[ComplexityMetric] = Field(default_factory=list)
    hotspots: list[HotspotEntry] = Field(default_factory=list)
    boundary_violations: list[BoundaryViolation] = Field(default_factory=list)
    entry_point_callers: list[str] = Field(default_factory=list)
    summary_counts: dict[str, int] = Field(default_factory=dict)


class ImpactReport(NeuroModel):
    """Change-impact simulation for a file, module, symbol, or dependency."""

    target: str
    target_kind: str
    direct_dependents: list[str] = Field(default_factory=list)
    direct_dependencies: list[str] = Field(default_factory=list)
    transitive_dependents: list[str] = Field(default_factory=list)
    callers: list[str] = Field(default_factory=list)
    callees: list[str] = Field(default_factory=list)
    inheritance: list[str] = Field(default_factory=list)
    affected_files: list[str] = Field(default_factory=list)
    affected_functions: list[str] = Field(default_factory=list)
    affected_classes: list[str] = Field(default_factory=list)
    affected_routes: list[str] = Field(default_factory=list)
    affected_features: list[str] = Field(default_factory=list)
    affected_tests: list[str] = Field(default_factory=list)
    affected_node_ids: list[str] = Field(default_factory=list)
    dependency_depths: dict[str, int] = Field(default_factory=dict)
    evidence_summary: list[str] = Field(default_factory=list)
    circular_dependencies: list[list[str]] = Field(default_factory=list)
    complexity_metrics: list[ComplexityMetric] = Field(default_factory=list)
    hotspot: HotspotEntry | None = None
    confirmed_count: int = 0
    heuristic_count: int = 0
    summary: str = ""


class ArchitectureIntelligence(NeuroModel):
    """Aggregated M4/M14 dependency and feature intelligence."""

    circular_dependencies: list[CircularDependency] = Field(default_factory=list)
    undeclared_imports: list[str] = Field(default_factory=list)
    unresolved_imports: list[str] = Field(default_factory=list)
    features: list[FeatureCluster] = Field(default_factory=list)


class FlowStep(NeuroModel):
    """One evidence-backed step in a static architectural flow."""

    node_id: str
    label: str
    kind: str
    role: str = "module"
    path: str | None = None
    line: int | None = None
    edge_kind: str | None = None
    resolution_status: str = "confirmed"
    source_location: str | None = None
    explanation: str = ""


class ArchitectureFlow(NeuroModel):
    """Discovered static flow from an entry point, API call, or route."""

    id: str
    title: str
    entry_node: str
    steps: list[FlowStep] = Field(default_factory=list)
    related_files: list[str] = Field(default_factory=list)
    related_routes: list[str] = Field(default_factory=list)
    related_dependencies: list[str] = Field(default_factory=list)
    completeness: str = "complete"
    confirmed_count: int = 0
    heuristic_count: int = 0
    unresolved_count: int = 0
    missing_transitions: list[str] = Field(default_factory=list)


class ArchitectureFlowReport(NeuroModel):
    """Aggregated architectural flows discovered statically for a repository."""

    flows: list[ArchitectureFlow] = Field(default_factory=list)
    total_flows: int = 0
    summary: str = ""


class PathStep(NeuroModel):
    """A single directed or reverse edge transition in a component path."""

    source_id: str
    source_label: str
    target_id: str
    target_label: str
    edge_kind: str
    direction: str = "forward"
    resolution_status: str = "confirmed"
    source_location: str | None = None
    explanation: str = ""


class ComponentPath(NeuroModel):
    """One simple path connecting source_id and target_id."""

    id: str
    node_ids: list[str] = Field(default_factory=list)
    labels: list[str] = Field(default_factory=list)
    steps: list[PathStep] = Field(default_factory=list)
    confirmed_count: int = 0
    heuristic_count: int = 0
    unresolved_count: int = 0
    is_partial: bool = False


class PathFinderReport(NeuroModel):
    """Result of component-to-component path search."""

    source_id: str
    target_id: str
    direction: str = "directed"
    max_depth: int = 6
    paths: list[ComponentPath] = Field(default_factory=list)
    found: bool = False
    explanation: str = ""
