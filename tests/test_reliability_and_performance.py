"""Reliability, performance, caching, report, and multi-repo switching tests."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse import Neuroverse
from neuroverse.intelligence.impact import analyze_impact
from neuroverse.reports import generate_json_report, generate_markdown_report
from neuroverse.server.app import create_app


def test_report_endpoint_markdown_json_empty_and_auth(tmp_path: Path) -> None:
    empty_repo = tmp_path / "empty_repo"
    empty_repo.mkdir()

    token = "rel-token-1"
    app = create_app(session_token=token, initial_repo=str(empty_repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    # Authentication required on report, impact, and intelligence endpoints
    assert client.post("/api/report").status_code == 401
    assert client.get("/api/report").status_code == 401
    assert client.post("/api/impact", json={"target": "repo"}).status_code == 401
    assert client.get("/api/intelligence/static-analysis").status_code == 401

    # Missing scan returns clear 404 before any scan or snapshot exists
    r_missing = client.post("/api/report", headers=headers)
    assert r_missing.status_code == 404

    # Scan empty repository and verify Markdown + JSON report generation
    assert (
        client.post("/api/scan", json={"path": str(empty_repo)}, headers=headers).status_code == 200
    )

    r_md = client.post("/api/report", headers=headers)
    assert r_md.status_code == 200
    assert "# NEUROVERSE Diagnostic Report" in r_md.text
    assert "| Files scanned | 0 |" in r_md.text

    r_get_md = client.get("/api/report", headers=headers)
    assert r_get_md.status_code == 200
    assert r_get_md.text == r_md.text

    r_json = client.post("/api/report", json={"format": "json"}, headers=headers)
    assert r_json.status_code == 200
    body = r_json.json()
    assert body["repository"]["name"] == "empty_repo"
    assert "static_analysis" in body
    assert "# NEUROVERSE Diagnostic Report" in body["markdown"]


def test_report_restores_persisted_snapshot_after_state_reset(tmp_path: Path) -> None:
    repo = tmp_path / "app"
    repo.mkdir()
    (repo / "main.py").write_text("def hello(x: int) -> int:\n    return x + 1\n", encoding="utf-8")

    token = "snap-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    assert client.post("/api/scan", json={"path": str(repo)}, headers=headers).status_code == 200
    # Simulate restarting server memory while database snapshot remains persisted
    app.state.nv.latest_result = None

    r_rep = client.post("/api/report", json={"repo_path": str(repo)}, headers=headers)
    assert r_rep.status_code == 200
    assert "# NEUROVERSE Diagnostic Report — app" in r_rep.text


def test_report_includes_m14_sections_directly_on_empty_and_rich_scans(tmp_path: Path) -> None:
    rich = tmp_path / "rich"
    rich.mkdir()
    (rich / "svc.py").write_text(
        "import math\n\n"
        "def compute(a: int, b: int) -> int:\n"
        "    if a > 0 and b > 0:\n"
        "        return a + b\n"
        "    return 0\n",
        encoding="utf-8",
    )
    res = Neuroverse(rich).scan()
    md = generate_markdown_report(res)
    payload = generate_json_report(res)
    assert "## Top Code Hotspots" in md or "## Unused Code Candidates" in md
    assert payload["static_analysis"]["dead_code"]


def test_impact_caching_rescan_invalidation_and_performance(tmp_path: Path) -> None:
    repo = tmp_path / "perf_repo"
    repo.mkdir()
    (repo / "mod_a.py").write_text("def base() -> int:\n    return 1\n", encoding="utf-8")
    (repo / "mod_b.py").write_text(
        "from mod_a import base\n\ndef caller_one() -> int:\n    return base()\n",
        encoding="utf-8",
    )

    token = "perf-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    assert client.post("/api/scan", json={"path": str(repo)}, headers=headers).status_code == 200
    imp1 = client.post("/api/impact", json={"target": "func:mod_a.py:base"}, headers=headers)
    assert imp1.status_code == 200
    assert "func:mod_b.py:caller_one" in imp1.json()["callers"]
    assert len(app.state.nv.impact_cache) == 1

    # Add a new caller and rescan -> cache MUST invalidate cleanly
    (repo / "mod_c.py").write_text(
        "from mod_a import base\n\ndef caller_two() -> int:\n    return base()\n",
        encoding="utf-8",
    )
    assert client.post("/api/scan", json={"path": str(repo)}, headers=headers).status_code == 200
    assert app.state.nv.scan_version == 2
    assert len(app.state.nv.impact_cache) == 0

    imp2 = client.post("/api/impact", json={"target": "func:mod_a.py:base"}, headers=headers)
    assert imp2.status_code == 200
    assert "func:mod_c.py:caller_two" in imp2.json()["callers"]


def test_impact_indexed_speed_on_large_graph(tmp_path: Path) -> None:
    pkg = tmp_path / "scale"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for i in range(120):
        imp = f"from scale.n_{i - 1} import step_{i - 1}\n" if i > 0 else ""
        body = f"    return step_{i - 1}(v)\n" if i > 0 else "    return v\n"
        (pkg / f"n_{i}.py").write_text(
            f"{imp}def step_{i}(v: int) -> int:\n{body}", encoding="utf-8"
        )

    res = Neuroverse(tmp_path).scan()
    # Warm index once, then measure repeat impact queries across distinct targets
    analyze_impact(res, "func:scale/n_0.py:step_0")
    t0 = time.perf_counter()
    for idx in range(0, 60, 5):
        rep = analyze_impact(res, f"func:scale/n_{idx}.py:step_{idx}")
        assert rep.target == f"func:scale/n_{idx}.py:step_{idx}"
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert elapsed_ms < 500.0


def test_repository_switching_resets_intelligence_cleanly(tmp_path: Path) -> None:
    repo_a = tmp_path / "repo_a"
    repo_b = tmp_path / "repo_b"
    repo_a.mkdir()
    repo_b.mkdir()
    (repo_a / "alpha.py").write_text(
        "import sys\n\ndef fn_alpha() -> int:\n    return 1\n", encoding="utf-8"
    )
    (repo_b / "beta.py").write_text("def fn_beta() -> int:\n    return 2\n", encoding="utf-8")

    token = "switch-token"
    app = create_app(session_token=token, initial_repo=str(repo_a))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    assert client.post("/api/scan", json={"path": str(repo_a)}, headers=headers).status_code == 200
    assert client.get("/api/intelligence/dead-code", headers=headers).json()["total"] >= 1

    # Switch to clean repo_b -> zero stale alpha findings
    assert client.post("/api/scan", json={"path": str(repo_b)}, headers=headers).status_code == 200
    sa_b = client.get("/api/intelligence/static-analysis", headers=headers).json()
    assert not any("alpha.py" in str(item) for item in sa_b["dead_code"])
    assert client.get("/api/intelligence/cycles", headers=headers).json() == {
        "cycles": [],
        "sccs": [],
    }
    assert client.get("/api/intelligence/boundaries", headers=headers).json()["total"] == 0
    rep_b = client.post("/api/report", headers=headers)
    assert rep_b.status_code == 200
    assert "repo_b" in rep_b.text
    assert "repo_a" not in rep_b.text
