"""Comprehensive tests for M14 Advanced Static Analysis & Code Intelligence."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse import Neuroverse, ScanConfig
from neuroverse.models.findings import Severity
from neuroverse.models.intelligence import (
    BoundaryRule,
    BoundaryViolationKind,
    DeadCodeConfidence,
    DeadCodeKind,
)
from neuroverse.server.app import create_app


def test_m14_multilevel_call_chains_and_unresolved_calls(tmp_path: Path) -> None:
    (tmp_path / "repo.py").write_text(
        "def query_db(sql: str) -> str:\n    return dynamic_driver.run(sql)\n",
        encoding="utf-8",
    )
    (tmp_path / "service.py").write_text(
        "from repo import query_db\n\n"
        "def build_user_report(user_id: int) -> str:\n"
        "    return format_row(query_db(str(user_id)))\n\n"
        "def format_row(raw: str) -> str:\n"
        "    return raw.strip()\n",
        encoding="utf-8",
    )
    (tmp_path / "api.py").write_text(
        "from fastapi import FastAPI\n"
        "from service import build_user_report\n\n"
        "app = FastAPI()\n\n"
        "@app.get('/report')\n"
        "def get_report(uid: int = 1) -> str:\n"
        "    return build_user_report(uid)\n",
        encoding="utf-8",
    )

    proj = Neuroverse(tmp_path)
    chain = proj.call_chain("func:api.py:get_report", direction="callees", max_depth=4)
    node_ids = {n.id for n in chain.nodes}
    assert "func:api.py:get_report" in node_ids
    assert "func:service.py:build_user_report" in node_ids
    assert "func:repo.py:query_db" in node_ids
    assert chain.confirmed_edge_count >= 2
    assert any(
        len(p.steps) >= 3 and "func:repo.py:query_db" in p.steps for p in chain.downstream_paths
    )
    assert any(u.target_label == "dynamic_driver.run" for u in chain.unresolved_calls)

    # Trace upstream callers from query_db
    up = proj.call_chain("func:repo.py:query_db", direction="callers", max_depth=4)
    up_ids = {n.id for n in up.nodes}
    assert "func:service.py:build_user_report" in up_ids
    assert "func:api.py:get_report" in up_ids


def test_m14_recursive_and_cyclic_call_chains_terminate(tmp_path: Path) -> None:
    (tmp_path / "rec.py").write_text(
        "def factorial(n: int) -> int:\n"
        "    if n <= 1:\n"
        "        return 1\n"
        "    return n * factorial(n - 1)\n\n"
        "def ping(n: int) -> int:\n"
        "    return pong(n - 1) if n > 0 else 0\n\n"
        "def pong(n: int) -> int:\n"
        "    return ping(n - 1) if n > 0 else 1\n",
        encoding="utf-8",
    )

    proj = Neuroverse(tmp_path)
    fact_chain = proj.call_chain("func:rec.py:factorial", direction="both", max_depth=6)
    assert any(
        c == ["func:rec.py:factorial", "func:rec.py:factorial"] for c in fact_chain.recursive_cycles
    )

    ping_chain = proj.call_chain("func:rec.py:ping", direction="callees", max_depth=6)
    assert len(ping_chain.recursive_cycles) >= 1
    assert any(n.is_recursive for n in ping_chain.nodes)


def test_m14_dead_code_and_framework_entrypoint_protection(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "import os\n"
        "import json\n"
        "from fastapi import FastAPI\n"
        "from pydantic import BaseModel\n\n"
        "app = FastAPI()\n\n"
        "class UserSchema(BaseModel):\n"
        "    name: str\n"
        "    def display_label(self) -> str:\n"
        "        return self.name\n\n"
        "@app.get('/ping')\n"
        "def ping_route() -> str:\n"
        "    return json.dumps({'ok': True})\n\n"
        "def _never_called_helper(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "test_app.py").write_text(
        "import pytest\n\n"
        "@pytest.fixture\n"
        "def sample_data():\n"
        "    return {'x': 1}\n\n"
        "def test_ok(sample_data):\n"
        "    assert sample_data['x'] == 1\n",
        encoding="utf-8",
    )

    res = Neuroverse(tmp_path).scan()
    dead = res.static_analysis.dead_code

    # Unused import `os` is confirmed; used `json` & `FastAPI` are NOT flagged
    unused_imports = [d for d in dead if d.kind is DeadCodeKind.UNUSED_IMPORT]
    assert any(
        d.symbol_name == "os" and d.confidence is DeadCodeConfidence.CONFIRMED
        for d in unused_imports
    )
    assert not any(d.symbol_name in ("json", "FastAPI") for d in unused_imports)

    # Framework route handlers, Pydantic subclasses/methods, and pytest fixtures are protected
    flagged_symbols = {d.symbol_name for d in dead}
    assert "ping_route" not in flagged_symbols
    assert "UserSchema" not in flagged_symbols
    assert "UserSchema.display_label" not in flagged_symbols
    assert "sample_data" not in flagged_symbols
    assert "test_ok" not in flagged_symbols

    # Unused helper IS detected with evidence and not confirmed-deleted
    helper_finding = next(d for d in dead if d.symbol_name == "_never_called_helper")
    assert helper_finding.confidence in (DeadCodeConfidence.LIKELY, DeadCodeConfidence.UNCERTAIN)
    assert helper_finding.path == "app.py"
    assert helper_finding.line >= 15
    assert helper_finding.evidence


def test_m14_circular_dependencies_and_sccs(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("from b import fb\ndef fa(): return fb()\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("from c import fc\ndef fb(): return fc()\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("from a import fa\ndef fc(): return fa()\n", encoding="utf-8")
    (tmp_path / "leaf.py").write_text(
        "from a import fa\ndef run(): return fa()\n", encoding="utf-8"
    )

    res = Neuroverse(tmp_path).scan()
    cycles = res.architecture.circular_dependencies
    assert len(cycles) >= 1
    c0 = cycles[0]
    assert set(c0.cycle[:-1]) == {"a.py", "b.py", "c.py"}
    assert c0.all_confirmed is True
    assert len(c0.edges) == 3
    assert all(e.line == 1 and e.resolution_status == "confirmed" for e in c0.edges)

    sccs = res.static_analysis.sccs
    assert len(sccs) == 1
    assert sccs[0].modules == ["a.py", "b.py", "c.py"]
    assert sccs[0].edge_count == 3
    assert "leaf.py" not in sccs[0].modules


def test_m14_complexity_analysis_python_and_js(tmp_path: Path) -> None:
    (tmp_path / "complex.py").write_text(
        "def branched(a: int, b: int, c: int) -> int:\n"
        "    if a > 0 and b > 0:\n"
        "        for i in range(c):\n"
        "            if i % 2 == 0:\n"
        "                return i\n"
        "    elif a < 0:\n"
        "        return -1\n"
        "    return 0\n\n"
        "class Widget:\n"
        "    def render(self) -> str:\n"
        "        return 'ok'\n",
        encoding="utf-8",
    )
    (tmp_path / "web.ts").write_text(
        "export function checkItems(items: number[]) {\n"
        "  let total = 0;\n"
        "  for (const x of items) {\n"
        "    if (x > 0 && x < 10) {\n"
        "      total += x;\n"
        "    }\n"
        "  }\n"
        "  return total;\n"
        "}\n",
        encoding="utf-8",
    )

    cfg = ScanConfig(cyclomatic_warning_threshold=3, parameter_warning_threshold=2)
    res = Neuroverse(tmp_path, config=cfg).scan()
    metrics = res.static_analysis.complexity_metrics

    py_fn = next(m for m in metrics if m.target_id == "func:complex.py:branched")
    assert py_fn.cyclomatic_complexity is not None and py_fn.cyclomatic_complexity >= 5
    assert py_fn.nesting_depth == 3
    assert py_fn.parameter_count == 3
    assert py_fn.line_count == 8
    assert py_fn.severity is Severity.WARNING
    assert any("cyclomatic" in e for e in py_fn.exceeded_thresholds)
    assert any("params" in e for e in py_fn.exceeded_thresholds)

    # Unsupported metrics on classes stay None, never zero
    py_cls = next(m for m in metrics if m.target_id == "class:complex.py:Widget")
    assert py_cls.method_count == 1
    assert py_cls.cyclomatic_complexity is None
    assert py_cls.nesting_depth is None

    ts_fn = next(m for m in metrics if m.target_id == "func:web.ts:checkItems")
    assert ts_fn.language == "typescript"
    assert ts_fn.cyclomatic_complexity is not None and ts_fn.cyclomatic_complexity >= 4
    assert ts_fn.nesting_depth is not None and ts_fn.nesting_depth >= 2


def test_m14_hotspots_and_boundary_analysis(tmp_path: Path) -> None:
    (tmp_path / "src" / "models").mkdir(parents=True)
    (tmp_path / "src" / "server").mkdir(parents=True)
    (tmp_path / "src" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "models" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "src" / "server" / "__init__.py").write_text("", encoding="utf-8")

    (tmp_path / "src" / "models" / "entity.py").write_text(
        "from src.server.routes import handler\n\n"
        "def make_entity(flag: bool) -> int:\n"
        "    if flag:\n"
        "        return handler()\n"
        "    return 0\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "server" / "routes.py").write_text(
        "from src.models import entity\n\n"
        "def handler() -> int:\n"
        "    if True:\n"
        "        return 42\n"
        "    return entity.make_entity(False)\n",
        encoding="utf-8",
    )

    cfg = ScanConfig(
        boundary_rules=[
            BoundaryRule(
                name="forbid-entity-to-routes",
                source_pattern="models",
                forbidden_target_pattern="server",
                description="Models must stay independent of server routes.",
            )
        ]
    )
    res = Neuroverse(tmp_path, config=cfg).scan()

    hotspots = res.static_analysis.hotspots
    assert len(hotspots) >= 2
    assert hotspots[0].rank == 1
    assert 0.0 < hotspots[0].score <= 100.0
    assert hotspots[0].explanations

    bnd = res.static_analysis.boundary_violations
    assert any(v.kind is BoundaryViolationKind.LAYERING_VIOLATION for v in bnd)
    assert any(v.kind is BoundaryViolationKind.CIRCULAR_SUBSYSTEM for v in bnd)
    for v in bnd:
        assert v.evidence and v.evidence[0].path


def test_m14_enriched_impact_and_api_endpoints_with_source_navigation(tmp_path: Path) -> None:
    (tmp_path / "core.py").write_text(
        "from ext import other\n\n"
        "def helper(x: int) -> int:\n"
        "    if x > 0:\n"
        "        return other(x)\n"
        "    return 0\n",
        encoding="utf-8",
    )
    (tmp_path / "ext.py").write_text(
        "from core import helper\n\n"
        "def other(v: int) -> int:\n"
        "    return v * 2\n\n"
        "def entry() -> int:\n"
        "    return helper(3)\n",
        encoding="utf-8",
    )

    token = "m14-api-token"
    app = create_app(session_token=token, initial_repo=str(tmp_path))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    r_scan = client.post("/api/scan", json={"path": str(tmp_path)}, headers=headers)
    assert r_scan.status_code == 200

    # Call chain endpoint
    r_cc = client.post(
        "/api/intelligence/call-chain",
        json={"target": "func:ext.py:entry", "direction": "callees", "max_depth": 4},
        headers=headers,
    )
    assert r_cc.status_code == 200
    cc = r_cc.json()
    assert cc["confirmed_edge_count"] >= 2
    assert any(n["id"] == "func:core.py:helper" for n in cc["nodes"])

    # Invalid direction rejected
    assert (
        client.post(
            "/api/intelligence/call-chain",
            json={"target": "func:ext.py:entry", "direction": "invalid"},
            headers=headers,
        ).status_code
        == 400
    )

    # Intelligence summary & filtered endpoints
    assert client.get("/api/intelligence/static-analysis", headers=headers).status_code == 200
    assert client.get("/api/intelligence/dead-code", headers=headers).status_code == 200
    cycles_resp = client.get("/api/intelligence/cycles", headers=headers).json()
    assert len(cycles_resp["cycles"]) >= 1
    assert len(cycles_resp["sccs"]) >= 1
    assert client.get("/api/intelligence/complexity", headers=headers).status_code == 200
    assert client.get("/api/intelligence/hotspots", headers=headers).json()["total"] >= 2
    assert client.get("/api/intelligence/boundaries", headers=headers).status_code == 200

    # Enriched M14.7 Impact report + caching verification
    r_imp1 = client.post("/api/impact", json={"target": "func:core.py:helper"}, headers=headers)
    r_imp2 = client.post("/api/impact", json={"target": "func:core.py:helper"}, headers=headers)
    assert r_imp1.status_code == 200 and r_imp2.json() == r_imp1.json()
    imp = r_imp1.json()
    assert imp["circular_dependencies"]
    assert imp["complexity_metrics"]
    assert imp["hotspot"] is not None

    # Navigate directly to line reported in complexity/call-chain via M13 source endpoint
    cm0 = imp["complexity_metrics"][0]
    r_src = client.get("/api/source", params={"path": cm0["path"]}, headers=headers)
    assert r_src.status_code == 200
    lines = r_src.json()["content"].splitlines()
    assert cm0["line"] <= len(lines)


def test_m14_large_repository_performance(tmp_path: Path) -> None:
    pkg = tmp_path / "big"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for i in range(120):
        imp = f"from big.m_{i - 1} import fn_{i - 1}\n" if i > 0 else ""
        body = f"    if x > 0:\n        return fn_{i - 1}(x - 1)\n" if i > 0 else "    return x\n"
        (pkg / f"m_{i}.py").write_text(
            f"{imp}def fn_{i}(x: int) -> int:\n{body}",
            encoding="utf-8",
        )

    t0 = time.perf_counter()
    proj = Neuroverse(tmp_path)
    res = proj.scan()
    chain = proj.call_chain("func:big/m_119.py:fn_119", direction="callees", max_depth=8)
    elapsed = time.perf_counter() - t0

    assert elapsed < 10.0
    assert len(res.static_analysis.complexity_metrics) >= 240
    assert len(res.static_analysis.hotspots) > 0
    assert len(chain.nodes) == 9  # depth 0..8
