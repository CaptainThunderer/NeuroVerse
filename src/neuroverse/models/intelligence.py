"""Models for M4 dependency intelligence, feature mapping, and impact analysis."""

from __future__ import annotations

from pydantic import Field

from neuroverse.models.common import NeuroModel


class CircularDependency(NeuroModel):
    """A cycle in the internal module import graph."""

    cycle: list[str] = Field(min_length=2, description="Ordered module paths forming the cycle.")
    node_ids: list[str] = Field(default_factory=list)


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


class ImpactReport(NeuroModel):
    """Change-impact analysis for a file, module, or dependency."""

    target: str
    target_kind: str
    direct_dependents: list[str] = Field(default_factory=list)
    transitive_dependents: list[str] = Field(default_factory=list)
    affected_routes: list[str] = Field(default_factory=list)
    affected_features: list[str] = Field(default_factory=list)
    affected_tests: list[str] = Field(default_factory=list)
    affected_node_ids: list[str] = Field(default_factory=list)
    summary: str = ""


class ArchitectureIntelligence(NeuroModel):
    """Aggregated M4 dependency and feature intelligence."""

    circular_dependencies: list[CircularDependency] = Field(default_factory=list)
    undeclared_imports: list[str] = Field(default_factory=list)
    unresolved_imports: list[str] = Field(default_factory=list)
    features: list[FeatureCluster] = Field(default_factory=list)
