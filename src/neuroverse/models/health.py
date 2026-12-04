"""Health summary models."""

from __future__ import annotations

from pydantic import Field

from neuroverse.models.common import HealthStatus, NeuroModel


class HealthDimension(NeuroModel):
    name: str
    status: HealthStatus
    explanation: str


class HealthSummary(NeuroModel):
    status: HealthStatus
    score: float | None = Field(
        default=None, ge=0, le=100, description="Null unless backed by measured evidence."
    )
    explanation: str
    dimensions: list[HealthDimension] = Field(default_factory=list)
