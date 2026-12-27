"""Shared base model, enums and the Evidence record."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

JsonScalar = str | int | float | bool | None


class NeuroModel(BaseModel):
    """Base class: immutable and strict about unknown fields."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class HealthStatus(StrEnum):
    """Health of a component. ``UNKNOWN`` and ``NOT_TESTED`` are never healthy."""

    HEALTHY = "healthy"
    WARNING = "warning"
    FAILED = "failed"
    UNKNOWN = "unknown"
    NOT_TESTED = "not_tested"


class Confidence(StrEnum):
    """How strongly a piece of evidence supports a claim."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EvidenceKind(StrEnum):
    """Where a piece of evidence came from."""

    FILESYSTEM = "filesystem"
    AST = "ast"
    MANIFEST = "manifest"
    PATTERN = "pattern"  # lexical pattern match (not a full parse)
    TEST_EXECUTION = "test_execution"
    COVERAGE = "coverage"
    API_SPEC = "api_spec"


class Provenance(StrEnum):
    """Whether an observation came from static analysis or runtime evidence."""

    STATIC = "static"
    RUNTIME = "runtime"


class AnalysisCompleteness(StrEnum):
    """Whether analysis of a scope/query was complete or constrained."""

    COMPLETE = "complete"
    PARTIAL = "partial"
    BOUNDED = "bounded"
    UNSUPPORTED = "unsupported"


_CONFIDENCE_RANK = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}


def strongest(confidences: list[Confidence]) -> Confidence:
    """Return the highest confidence in a non-empty list."""
    return max(confidences, key=lambda c: _CONFIDENCE_RANK[c])


class Evidence(NeuroModel):
    """A concrete, checkable observation that supports a claim or graph edge."""

    analyzer: str = Field(description="Name of the analyzer that produced the observation.")
    kind: EvidenceKind
    path: str | None = Field(default=None, description="Repository-relative POSIX path.")
    line: int | None = Field(default=None, ge=1)
    column: int | None = Field(default=None, ge=0)
    detail: str = Field(description="Human-readable description of what was observed.")
    confidence: Confidence = Confidence.HIGH
    extraction_method: str | None = Field(
        default=None, description="Parser/extraction strategy (e.g. ast, tree-sitter, structural)."
    )
    adapter_version: str | None = None
    provenance: Provenance = Provenance.STATIC
    conditional_context: str | None = Field(
        default=None, description="Guard or platform condition when applicable."
    )
    limitation: str | None = Field(
        default=None, description="Known analysis boundary affecting this observation."
    )
