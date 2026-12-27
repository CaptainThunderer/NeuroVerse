"""API tests for NEUROVERSE 2.2.0 Milestone 7 workspace endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.server.app import create_app


def _make_m7_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "m7_repo"
    repo.mkdir()
    (repo / "requirements.txt").write_text("flask==2.0.0\nrequests>=2.30.0\n", encoding="utf-8")
    (repo / "poetry.lock").write_text(
        """[[package]]
name = "flask"
version = "2.1.0"

[[package]]
name = "werkzeug"
version = "2.2.0"
""",
        encoding="utf-8",
    )
    (repo / "app.py").write_text(
        """from flask import Flask
app = Flask(__name__)

@app.get("/health")
def health():
    return {"ok": True}

def getUser():
    return {"id": 1}

class UserService:
    def GetUser(self):
        return {"id": 1}
""",
        encoding="utf-8",
    )
    (repo / "openapi.json").write_text(
        json.dumps(
            {
                "openapi": "3.0.0",
                "paths": {
                    "/health": {"get": {}},
                    "/missing": {"post": {}},
                },
            }
        ),
        encoding="utf-8",
    )
    (repo / "schema.graphql").write_text(
        """type Query {
  getUser: String
  unmatchedQuery: String
}
""",
        encoding="utf-8",
    )
    (repo / "service.proto").write_text(
        """syntax = "proto3";
service UserService {
  rpc GetUser (Req) returns (Resp);
  rpc DeleteUser (Req) returns (Resp);
}
""",
        encoding="utf-8",
    )
    return repo


def _setup(tmp_path: Path) -> tuple[TestClient, dict[str, str], Path]:
    repo = _make_m7_repo(tmp_path)
    token = "m7-test-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    return TestClient(app), {"X-Neuroverse-Token": token}, repo


def test_m7_endpoints_auth_and_no_scan(tmp_path: Path) -> None:
    client, headers, _repo = _setup(tmp_path)
    bad = {"X-Neuroverse-Token": "wrong"}
    for h in ({}, bad):
        assert client.get("/api/intelligence/dependencies", headers=h).status_code == 401
        assert client.get("/api/intelligence/diff-impact", headers=h).status_code == 401
        assert (
            client.post("/api/intelligence/coverage", headers=h, json={"content": ""}).status_code
            == 401
        )
        assert client.get("/api/intelligence/api-specs", headers=h).status_code == 401

    assert client.get("/api/intelligence/dependencies", headers=headers).status_code == 404
    assert client.get("/api/intelligence/diff-impact", headers=headers).status_code == 404
    assert (
        client.post("/api/intelligence/coverage", headers=headers, json={"content": ""}).status_code
        == 404
    )
    assert client.get("/api/intelligence/api-specs", headers=headers).status_code == 404


def test_m7_dependencies_and_reconciliation(tmp_path: Path) -> None:
    client, headers, repo = _setup(tmp_path)
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    res = client.get("/api/intelligence/dependencies", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert "poetry.lock" in body["lockfiles_discovered"]
    assert body["totals"]["declared"] >= 2
    assert body["totals"]["locked"] >= 2
    statuses = {r["name"].lower(): r["status"] for r in body["reconciled"]}
    assert statuses.get("flask") == "conflict"
    assert statuses.get("werkzeug") == "transitive"
    assert statuses.get("requests") == "declared_only"
    assert "DECLARES and LOCKS" in body["note"]


def test_m7_diff_impact_security_and_non_git(tmp_path: Path) -> None:
    client, headers, repo = _setup(tmp_path)
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    # Option injection rejected
    bad = client.get("/api/intelligence/diff-impact?rev_range=--exec=evil", headers=headers)
    assert bad.status_code == 400

    # Non-git repo returns clean empty report
    ok = client.get("/api/intelligence/diff-impact", headers=headers)
    assert ok.status_code == 200
    assert ok.json()["changed_files"] == []


def test_m7_coverage_import_validation(tmp_path: Path) -> None:
    client, headers, repo = _setup(tmp_path)
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    # coverage.py JSON inline
    cov_json = json.dumps(
        {
            "files": {
                "app.py": {
                    "executed_lines": [1, 2, 5, 6],
                    "missing_lines": [8, 9],
                }
            }
        }
    )
    res_json = client.post(
        "/api/intelligence/coverage",
        headers=headers,
        json={"content": cov_json, "format": "coverage_py_json"},
    )
    assert res_json.status_code == 200
    body = res_json.json()
    assert body["format"] == "coverage_py_json"
    assert body["covered_total"] == 4
    assert body["uncovered_total"] == 2
    assert body["coverage_percent"] == 66.7

    # LCOV inline
    lcov = "SF:app.py\nDA:1,3\nDA:2,0\nend_of_record\n"
    res_lcov = client.post(
        "/api/intelligence/coverage",
        headers=headers,
        json={"content": lcov, "format": "lcov"},
    )
    assert res_lcov.status_code == 200
    assert res_lcov.json()["covered_total"] == 1
    assert res_lcov.json()["uncovered_total"] == 1

    # Traversal rejected
    assert (
        client.post(
            "/api/intelligence/coverage",
            headers=headers,
            json={"coverage_path": "../secret.json"},
        ).status_code
        == 400
    )

    # Missing file -> 404
    assert (
        client.post(
            "/api/intelligence/coverage",
            headers=headers,
            json={"coverage_path": "nope.json"},
        ).status_code
        == 404
    )

    # Malformed JSON -> 400
    assert (
        client.post(
            "/api/intelligence/coverage",
            headers=headers,
            json={"content": "{bad", "format": "coverage_py_json"},
        ).status_code
        == 400
    )

    # Oversized -> 413
    assert (
        client.post(
            "/api/intelligence/coverage",
            headers=headers,
            json={"content": "x" * (10 * 1024 * 1024 + 16)},
        ).status_code
        == 413
    )


def test_m7_api_specs_matching(tmp_path: Path) -> None:
    client, headers, repo = _setup(tmp_path)
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    res = client.get("/api/intelligence/api-specs", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert set(body["format_counts"].keys()) == {"openapi", "graphql", "proto"}
    assert body["totals"]["operations"] == 6
    match_map = {(m["spec_format"], m["path"]): m["status"] for m in body["matches"]}
    assert match_map.get(("openapi", "/missing")) == "unresolved"
    assert match_map.get(("graphql", "getUser")) == "resolved_structural"
    assert match_map.get(("graphql", "unmatchedQuery")) == "unresolved"
    assert match_map.get(("proto", "UserService.GetUser")) == "resolved_structural"
    assert match_map.get(("proto", "UserService.DeleteUser")) == "unresolved"
