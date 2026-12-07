"""Diagnostic findings: evidence-backed observations with stable IDs."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import Confidence, Evidence, NeuroModel


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class FindingKind(StrEnum):
    UNMATCHED_API_CALL = "unmatched-api-call"
    UNREFERENCED_ROUTE = "unreferenced-route"
    METHOD_MISMATCH = "method-mismatch"
    DYNAMIC_ENDPOINT = "dynamic-endpoint"
    TEST_FAILURE = "test-failure"
    TEST_REGRESSION = "test-regression"
    CIRCULAR_DEPENDENCY = "circular-dependency"
    UNRESOLVED_IMPORT = "unresolved-import"
    UNDECLARED_DEPENDENCY = "undeclared-dependency"
    MISSING_DEPENDENCY = "missing-dependency"
    BUG_PATTERN = "bug-pattern"
    SECURITY_PATTERN = "security-pattern"


class Finding(NeuroModel):
    """An observation about the repository. A finding is not proof of a bug."""

    id: str = Field(description="Stable across scans for the same subject (line-independent).")
    kind: FindingKind
    severity: Severity
    title: str
    message: str
    confidence: Confidence
    node_ids: list[str] = Field(default_factory=list, description="Affected graph nodes.")
    evidence: list[Evidence] = Field(min_length=1)
    rule_id: str | None = None
    explanation: str | None = None
    why_it_matters: str | None = None
    remediation: str | None = None
