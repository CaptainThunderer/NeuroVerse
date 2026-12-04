import pytest
from pydantic import ValidationError

from neuroverse.models import (
    Confidence,
    Evidence,
    EvidenceKind,
    GraphEdge,
    GraphNode,
    HealthStatus,
    HealthSummary,
    NodeKind,
)


def _evidence() -> Evidence:
    return Evidence(analyzer="t", kind=EvidenceKind.AST, path="a.py", line=1, detail="d")


def test_health_status_values_are_the_five_blueprint_states():
    assert {s.value for s in HealthStatus} == {
        "healthy", "warning", "failed", "unknown", "not_tested"
    }  # fmt: skip


def test_node_health_defaults_to_unknown():
    node = GraphNode(id="n", kind=NodeKind.FILE, label="n")
    assert node.health is HealthStatus.UNKNOWN


def test_models_are_immutable():
    node = GraphNode(id="n", kind=NodeKind.FILE, label="n")
    with pytest.raises(Exception):  # noqa: B017 - pydantic raises ValidationError
        node.label = "changed"  # type: ignore[misc]


def test_unknown_fields_are_rejected():
    with pytest.raises(ValidationError):
        GraphNode(id="n", kind=NodeKind.FILE, label="n", bogus=1)  # type: ignore[call-arg]


def test_edge_requires_at_least_one_evidence():
    with pytest.raises(ValidationError):
        GraphEdge(
            id="e", kind="imports", source="a", target="b", confidence=Confidence.HIGH, evidence=[]
        )  # type: ignore[arg-type]


def test_evidence_line_must_be_positive():
    with pytest.raises(ValidationError):
        Evidence(analyzer="t", kind=EvidenceKind.AST, line=0, detail="d")


def test_health_score_bounds():
    with pytest.raises(ValidationError):
        HealthSummary(status=HealthStatus.UNKNOWN, score=101, explanation="x")
    assert HealthSummary(status=HealthStatus.UNKNOWN, explanation="x").score is None


def test_evidence_roundtrips_through_json():
    original = _evidence()
    again = Evidence.model_validate_json(original.model_dump_json())
    assert again == original
