"""Architecture graph models.

Every edge must carry at least one :class:`Evidence` record. Node health defaults to
``unknown`` and is never inferred.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import (
    Confidence,
    Evidence,
    HealthStatus,
    JsonScalar,
    NeuroModel,
)


class NodeKind(StrEnum):
    REPOSITORY = "repository"
    DIRECTORY = "directory"
    FILE = "file"
    MODULE = "module"  # a Python or JS/TS source module
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"
    DEPENDENCY = "dependency"  # declared in a manifest
    EXTERNAL_PACKAGE = "external_package"  # imported/external dependency
    FRAMEWORK = "framework"
    ROUTE = "route"  # a backend HTTP route
    API_CALL = "api_call"  # a frontend HTTP call site


class EdgeKind(StrEnum):
    CONTAINS = "contains"
    IMPORTS = "imports"  # module -> module
    IMPORTS_PACKAGE = "imports_package"  # module -> dependency / external package
    CALLS = "calls"  # function/method/module -> function/method
    INHERITS = "inherits"  # class -> base class
    USES = "uses"  # repository -> framework or module -> symbol
    DEPENDS_ON = "depends_on"  # module/package -> dependency
    DECLARES = "declares"  # manifest file -> dependency
    LOCKS = "locks"  # lockfile -> resolved dependency version
    DEFINES_ROUTE = "defines_route"  # module -> route
    CALLS_API = "calls_api"  # frontend file / api_call -> route
    IMPLEMENTS = "implements"  # class -> interface/protocol
    REFERENCES = "references"  # symbol/module -> class/symbol


class ResolutionStatus(StrEnum):
    CONFIRMED = "confirmed"
    RESOLVED_STRUCTURAL = "resolved_structural"
    HEURISTIC = "heuristic"
    RUNTIME_OBSERVED = "runtime_observed"
    UNRESOLVED = "unresolved"
    UNSUPPORTED = "unsupported"


class GraphNode(NeuroModel):
    id: str
    kind: NodeKind
    label: str
    path: str | None = None
    line: int | None = Field(default=None, ge=1)
    health: HealthStatus = HealthStatus.UNKNOWN
    attributes: dict[str, JsonScalar] = Field(default_factory=dict)


class GraphEdge(NeuroModel):
    id: str
    kind: EdgeKind
    source: str
    target: str
    confidence: Confidence
    resolution_status: ResolutionStatus = ResolutionStatus.CONFIRMED
    source_location: str | None = None
    evidence: list[Evidence] = Field(min_length=1)


class ArchitectureGraph(NeuroModel):
    nodes: list[GraphNode] = Field(default_factory=list)
    edges: list[GraphEdge] = Field(default_factory=list)


class GeneratorInfo(NeuroModel):
    name: str = "neuroverse"
    version: str


class GraphDocument(NeuroModel):
    """Standalone graph export, intended for consumers such as the visualization UI."""

    schema_version: str
    generator: GeneratorInfo
    repository_name: str
    scanned_at: datetime
    graph: ArchitectureGraph
