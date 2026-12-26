"""Milestone 1 regression tests: framework impact bridging, zero-impact, and test intelligence."""

from __future__ import annotations

from pathlib import Path

from neuroverse.intelligence.impact import analyze_impact
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.graph import EdgeKind, GraphEdge, GraphNode, NodeKind
from neuroverse.models.result import FrameworkDetection
from neuroverse.scanner.pipeline import scan_repository


def test_framework_impact_bridges_to_package_without_duplicates() -> None:
    repo = Path(__file__).resolve().parents[1] / "examples" / "flask_react_app"
    result = scan_repository(repo)
    fw_nodes = [n for n in result.graph.nodes if n.kind is NodeKind.FRAMEWORK]
    assert fw_nodes, "Expected framework nodes in flask_react_app"

    react_nodes = [n for n in fw_nodes if n.label.lower() == "react"]
    assert react_nodes, "Expected React framework node in flask_react_app"

    report = analyze_impact(result, react_nodes[0].id)
    assert report.target_kind == "framework"
    assert len(report.direct_dependents) > 0
    assert len(report.direct_dependents) == len(set(report.direct_dependents))
    assert len(report.transitive_dependents) == len(set(report.transitive_dependents))
    assert "repo" not in report.direct_dependents
    assert len(report.evidence_summary) > 0


def test_unused_framework_and_readme_report_zero_impact(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "main.py").write_text("def run() -> int:\n    return 1\n", encoding="utf-8")
    result = scan_repository(tmp_path)

    readme_report = analyze_impact(result, "file:README.md")
    assert readme_report.direct_dependents == []
    assert readme_report.transitive_dependents == []
    assert "no incoming static" in readme_report.summary.lower()

    # Inject a config-only framework node with only USES from repo
    fw_id = "framework:python:unreferenced_fw"
    result.frameworks.append(
        FrameworkDetection(
            name="UnreferencedFW",
            slug="unreferenced_fw",
            language="python",
            category="tooling",
            confidence=Confidence.MEDIUM,
            evidence=[
                Evidence(
                    analyzer="test",
                    kind=EvidenceKind.MANIFEST,
                    detail="Config only",
                    confidence=Confidence.MEDIUM,
                )
            ],
            evidence_count=1,
        )
    )
    result.graph.nodes.append(
        GraphNode(id=fw_id, kind=NodeKind.FRAMEWORK, label="UnreferencedFW")
    )
    result.graph.edges.append(
        GraphEdge(
            id=f"uses:repo->{fw_id}",
            kind=EdgeKind.USES,
            source="repo",
            target=fw_id,
            confidence=Confidence.MEDIUM,
            evidence=[
                Evidence(
                    analyzer="test",
                    kind=EvidenceKind.MANIFEST,
                    detail="Config only",
                    confidence=Confidence.MEDIUM,
                )
            ],
        )
    )
    fw_report = analyze_impact(result, fw_id)
    assert fw_report.direct_dependents == []
    assert fw_report.transitive_dependents == []
    assert "no source modules" in fw_report.summary.lower()


def test_affected_tests_requires_real_dependency_not_similar_name(tmp_path: Path) -> None:
    pkg = tmp_path / "billing"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "calc.py").write_text("def total(x: int) -> int:\n    return x * 2\n", encoding="utf-8")
    (pkg / "other.py").write_text("def ping() -> str:\n    return 'ok'\n", encoding="utf-8")

    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    # Real test that imports billing.calc
    (tests_dir / "test_calc.py").write_text(
        "from billing.calc import total\n\ndef test_total():\n    assert total(2) == 4\n",
        encoding="utf-8",
    )
    # Similarly named test directory/file that does NOT import billing.calc
    similar_dir = tmp_path / "tests_billing"
    similar_dir.mkdir()
    (similar_dir / "test_billing_other.py").write_text(
        "from billing.other import ping\n\ndef test_ping():\n    assert ping() == 'ok'\n",
        encoding="utf-8",
    )

    result = scan_repository(tmp_path)
    report = analyze_impact(result, "module:billing/calc.py")
    assert "tests/test_calc.py" in report.affected_tests
    assert "tests_billing/test_billing_other.py" not in report.affected_tests
