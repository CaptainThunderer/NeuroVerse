"""Milestone 3 tests: Architecture Flow Engine, Component Path Finder, and FastAPI endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuroverse.intelligence.flow import discover_architecture_flows, find_component_paths
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.graph import EdgeKind, GraphEdge, ResolutionStatus
from neuroverse.scanner.pipeline import scan_repository
from neuroverse.server.app import create_app


def test_discover_flows_on_api_fullstack_and_flask_react() -> None:
    examples = Path(__file__).resolve().parents[1] / "examples"
    for name in ("api_fullstack", "flask_react_app"):
        result = scan_repository(examples / name)
        rep1 = discover_architecture_flows(result)
        rep2 = discover_architecture_flows(result)
        assert rep1.total_flows > 0
        assert rep1.model_dump() == rep2.model_dump(), "Flows must be deterministic"
        assert any(f.related_routes for f in rep1.flows)


def test_partial_flow_and_unresolved_transition(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text(
        "def start():\n    pass\n\nif __name__ == '__main__':\n    start()\n",
        encoding="utf-8",
    )
    (tmp_path / "leaf.py").write_text("def end():\n    pass\n", encoding="utf-8")
    result = scan_repository(tmp_path)
    result.graph.edges.append(
        GraphEdge(
            id="calls:module:main.py->module:leaf.py",
            kind=EdgeKind.CALLS,
            source="module:main.py",
            target="module:leaf.py",
            confidence=Confidence.LOW,
            resolution_status=ResolutionStatus.UNRESOLVED,
            evidence=[
                Evidence(
                    analyzer="test",
                    kind=EvidenceKind.PATTERN,
                    path="main.py",
                    line=1,
                    detail="Dynamic dispatch",
                    confidence=Confidence.LOW,
                )
            ],
        )
    )
    rep = discover_architecture_flows(result)
    assert rep.total_flows >= 1
    flow = rep.flows[0]
    assert flow.completeness == "partial"
    assert flow.unresolved_count >= 1
    assert flow.missing_transitions


def test_path_finder_directed_reverse_cycles_and_limits(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import c\nimport a\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "isolated.py").write_text("X = 2\n", encoding="utf-8")
    result = scan_repository(tmp_path)

    directed = find_component_paths(result, "module:a.py", "module:c.py", direction="directed")
    assert directed.found is True
    assert directed.paths[0].node_ids == ["module:a.py", "module:b.py", "module:c.py"]
    assert directed.paths[0].confirmed_count >= 2

    # Reverse from c.py -> a.py
    rev = find_component_paths(result, "module:c.py", "module:a.py", direction="reverse")
    assert rev.found is True
    assert rev.paths[0].node_ids == ["module:c.py", "module:b.py", "module:a.py"]
    assert all(st.direction == "reverse" for st in rev.paths[0].steps)

    # Disconnected node
    disc = find_component_paths(result, "module:a.py", "module:isolated.py", direction="both")
    assert disc.found is False
    assert "no both static relationship path" in disc.explanation.lower()

    # Depth limit 1 cannot reach a -> c (2 hops)
    shallow = find_component_paths(result, "module:a.py", "module:c.py", max_depth=1)
    assert shallow.found is False

    # Invalid node IDs
    with pytest.raises(ValueError):
        find_component_paths(result, "module:missing.py", "module:c.py")
    with pytest.raises(ValueError):
        find_component_paths(result, "module:a.py", "module:missing.py")


def test_flows_and_path_api_endpoints_auth_and_cache(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("X = 1\n", encoding="utf-8")

    app = create_app(session_token="tok-m3", static_dir=None)
    client = TestClient(app)

    assert client.get("/api/intelligence/flows").status_code == 401
    assert client.post("/api/intelligence/path", json={"source": "a", "target": "b"}).status_code == 401

    headers = {"X-Neuroverse-Token": "tok-m3"}
    scan_resp = client.post("/api/scan", json={"path": str(tmp_path)}, headers=headers)
    assert scan_resp.status_code == 200

    flows_resp = client.get("/api/intelligence/flows", headers=headers)
    assert flows_resp.status_code == 200
    assert "flows" in flows_resp.json()

    path_resp = client.post(
        "/api/intelligence/path",
        json={"source": "module:a.py", "target": "module:b.py", "direction": "directed"},
        headers=headers,
    )
    assert path_resp.status_code == 200
    assert path_resp.json()["found"] is True

    bad_resp = client.post(
        "/api/intelligence/path",
        json={"source": "module:nope.py", "target": "module:b.py"},
        headers=headers,
    )
    assert bad_resp.status_code == 400

    # New scan invalidates flow/path caches cleanly
    (tmp_path / "c.py").write_text("import a\n", encoding="utf-8")
    assert client.post("/api/scan", json={"path": str(tmp_path)}, headers=headers).status_code == 200
    path2 = client.post(
        "/api/intelligence/path",
        json={"source": "module:c.py", "target": "module:b.py", "direction": "directed"},
        headers=headers,
    )
    assert path2.status_code == 200
    assert path2.json()["found"] is True
