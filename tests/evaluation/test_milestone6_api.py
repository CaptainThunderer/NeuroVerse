"""API tests for NEUROVERSE 2.2.0 Milestone 6 visual intelligence endpoints."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.server.app import create_app


def _make_sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample_repo"
    repo.mkdir()
    (repo / "app.py").write_text(
        """import html
import os
from pathlib import Path
from helpers import run_cmd

Path("EXECUTED_MARKER.txt").write_text("boom", encoding="utf-8")


def handle():
    raw = request.args.get("name")
    cleaned = html.escape(raw)
    out = cleaned
    render_template_string(out)


def entry():
    raw = input("cmd> ")
    run_cmd(raw)
    return raw


def self_rec(n):
    return self_rec(n - 1) if n > 0 else 0
""",
        encoding="utf-8",
    )
    (repo / "helpers.py").write_text(
        """import os


def run_cmd(cmd):
    os.system(cmd)
""",
        encoding="utf-8",
    )
    (repo / "notes.js").write_text("export function ping() { return 1; }\n", encoding="utf-8")
    return repo


def _setup_client(tmp_path: Path) -> tuple[TestClient, dict[str, str], Path]:
    repo = _make_sample_repo(tmp_path)
    token = "test-secret-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}
    return client, headers, repo


def test_endpoints_require_auth(tmp_path: Path) -> None:
    client, _headers, _repo = _setup_client(tmp_path)
    # Missing token
    assert client.get("/api/intelligence/dataflow").status_code == 401
    assert client.get("/api/intelligence/taint").status_code == 401
    assert client.get("/api/intelligence/interproc").status_code == 401
    assert client.post("/api/intelligence/trace", json={"content": ""}).status_code == 401

    # Invalid token
    bad_headers = {"X-Neuroverse-Token": "wrong-token"}
    assert client.get("/api/intelligence/dataflow", headers=bad_headers).status_code == 401
    assert client.get("/api/intelligence/taint", headers=bad_headers).status_code == 401
    assert client.get("/api/intelligence/interproc", headers=bad_headers).status_code == 401
    assert (
        client.post(
            "/api/intelligence/trace", headers=bad_headers, json={"content": ""}
        ).status_code
        == 401
    )


def test_endpoints_require_scan(tmp_path: Path) -> None:
    client, headers, _repo = _setup_client(tmp_path)
    assert client.get("/api/intelligence/dataflow", headers=headers).status_code == 404
    assert client.get("/api/intelligence/taint", headers=headers).status_code == 404
    assert client.get("/api/intelligence/interproc", headers=headers).status_code == 404
    assert (
        client.post("/api/intelligence/trace", headers=headers, json={"content": ""}).status_code
        == 404
    )


def test_dataflow_taint_interproc_end_to_end(tmp_path: Path) -> None:
    client, headers, repo = _setup_client(tmp_path)
    scan_res = client.post("/api/scan", headers=headers, json={"path": str(repo)})
    assert scan_res.status_code == 200

    # Zero target execution guarantee
    assert not (repo / "EXECUTED_MARKER.txt").exists()

    # Dataflow
    df_res = client.get("/api/intelligence/dataflow", headers=headers)
    assert df_res.status_code == 200
    df = df_res.json()
    assert df["supported_languages"] == ["python", "javascript", "typescript", "tsx"]
    assert "javascript" not in df["unsupported_languages"]
    assert df["python_files_analyzed"] == 2
    assert df["jsts_files_analyzed"] == 1
    assert df["functions_total"] >= 4
    scopes = {fn["scope"] for fn in df["functions"]}
    assert "handle" in scopes
    assert "run_cmd" in scopes

    # Taint: advisory sanitizer must remain visible with low confidence
    taint_res = client.get("/api/intelligence/taint", headers=headers)
    assert taint_res.status_code == 200
    taint = taint_res.json()
    assert "html.escape" in taint["advisory_sanitizers"]
    assert "advisory-only" in taint["sanitizer_policy"]
    assert taint["total"] >= 1
    assert any(
        f["confidence"] == "low" and any("html.escape" in n for n in f["advisory_notes"])
        for f in taint["findings"]
    )

    # Interprocedural
    ip_res = client.get("/api/intelligence/interproc", headers=headers)
    assert ip_res.status_code == 200
    ip = ip_res.json()
    assert ip["fixed_point_converged"] is True
    assert "app.py:self_rec" in ip["recursive_functions"]
    assert ip["totals"]["summaries"] >= 4
    assert any(
        e["kind"] == "arg_to_param" and e["callee_id"] == "helpers.py:run_cmd"
        for e in ip["dataflow_edges"]
    )
    assert any(
        f["caller_id"] == "app.py:entry" and f["callee_id"] == "helpers.py:run_cmd"
        for f in ip["taint_findings"]
    )
    assert "not persisted in SQLite" in ip["persistence_note"]

    # Still zero target execution
    assert not (repo / "EXECUTED_MARKER.txt").exists()


def test_trace_import_validation_and_safety(tmp_path: Path) -> None:
    client, headers, repo = _setup_client(tmp_path)
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    app_bytes = (repo / "app.py").read_bytes()
    good_sha = hashlib.sha256(app_bytes).hexdigest()

    # Valid trace via inline JSONL content
    valid_event = {
        "schema_version": "1.0",
        "trace_id": "t-1",
        "event_id": "e-1",
        "event_type": "call",
        "repository_id": repo.name,
        "file_path": "app.py",
        "file_sha256": good_sha,
        "function": "entry",
        "line": 15,
        "column": 0,
        "callee": "run_cmd",
    }
    res_ok = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": json.dumps(valid_event) + "\n"},
    )
    assert res_ok.status_code == 200
    body_ok = res_ok.json()
    assert body_ok["validation_status"] == "valid"
    assert body_ok["stale"] is False
    assert body_ok["incompatible"] is False
    assert body_ok["total_events"] == 1

    # Stale SHA-256
    stale_event = {**valid_event, "file_sha256": "0" * 64}
    res_stale = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": json.dumps(stale_event) + "\n"},
    )
    assert res_stale.status_code == 200
    assert res_stale.json()["stale"] is True
    assert res_stale.json()["validation_status"] == "stale"

    # Incompatible repository_id
    other_repo = {**valid_event, "repository_id": "different-repo"}
    res_incompat = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": json.dumps(other_repo) + "\n"},
    )
    assert res_incompat.status_code == 200
    assert res_incompat.json()["incompatible"] is True
    assert res_incompat.json()["validation_status"] == "incompatible"

    # Out-of-range line location
    bad_loc = {**valid_event, "line": 9999}
    res_loc = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": json.dumps(bad_loc) + "\n"},
    )
    assert res_loc.status_code == 200
    assert res_loc.json()["invalid_locations"] == 1

    # Path traversal and unsafe path rejection
    for bad_path in ("../outside.jsonl", "C:\\Windows\\win.ini", "\\\\server\\share\\x.jsonl"):
        res_bad = client.post(
            "/api/intelligence/trace",
            headers=headers,
            json={"trace_path": bad_path},
        )
        assert res_bad.status_code == 400

    # Missing trace file inside repo
    res_missing = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"trace_path": "does_not_exist.jsonl"},
    )
    assert res_missing.status_code == 404

    # Malformed JSONL handled gracefully without crashing
    res_malformed = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": "{not json\n" + json.dumps(valid_event) + "\n"},
    )
    assert res_malformed.status_code == 200
    assert res_malformed.json()["malformed_lines"] == 1
    assert res_malformed.json()["total_events"] == 1

    # Oversized inline trace rejected with 413
    oversized = "a" * (10 * 1024 * 1024 + 16)
    res_big = client.post(
        "/api/intelligence/trace",
        headers=headers,
        json={"content": oversized},
    )
    assert res_big.status_code == 413


def test_return_expression_sinks_and_no_duplicates() -> None:
    from neuroverse.intelligence.interprocedural import analyze_interprocedural
    from neuroverse.intelligence.taint import analyze_python_taint

    src = """import html
import os

def ret_html():
    raw = request.args.get("q")
    cleaned = html.escape(raw)
    return render_template_string(cleaned)

def expr_sql(cursor):
    q = input()
    cursor.execute(q)

def ret_sql(cursor, untrusted_query):
    return cursor.execute(untrusted_query)

def safe_ret(x):
    return str(x)
"""
    findings = analyze_python_taint("mod.py", src)
    # Exactly 1 finding for ret_html (advisory-only low confidence) and 1 for expr_sql
    ret_html_hits = [f for f in findings if f.scope == "ret_html"]
    expr_sql_hits = [f for f in findings if f.scope == "expr_sql"]
    safe_hits = [f for f in findings if f.scope == "safe_ret"]
    assert len(ret_html_hits) == 1
    assert ret_html_hits[0].confidence == "low"
    assert any("html.escape" in n for n in ret_html_hits[0].advisory_notes)
    assert len(expr_sql_hits) == 1
    assert expr_sql_hits[0].sink_context == "sql"
    assert safe_hits == []

    # Interprocedural summary records sink inside return expression
    ip = analyze_interprocedural(
        {
            "db.py": (
                "def execute_query(cursor, untrusted_query):\n"
                "    return cursor.execute(untrusted_query)\n"
            ),
            "app.py": (
                "from db import execute_query\n"
                "def entry(cursor):\n"
                "    raw = input()\n"
                "    execute_query(cursor, raw)\n"
            ),
        }
    )
    assert any(
        f.caller_id == "app.py:entry"
        and f.callee_id == "db.py:execute_query"
        and f.sink_context == "sql"
        for f in ip.taint_findings
    )
