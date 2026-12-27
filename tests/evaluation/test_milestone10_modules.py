"""Milestone 10 ground-truth evaluation: barrels, star ambiguity, CJS, literal import()."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural
from neuroverse.intelligence.js_modules import resolve_relative_module
from neuroverse.project import Project
from neuroverse.server.app import create_app
from neuroverse.storage.cache import ANALYZER_CACHE_VERSION


def test_js_three_level_barrel_chain_and_reexports() -> None:
    files = {
        "helpers/query.js": (
            "export function runQuery(q) {\n  return db.query(q);\n}\n"
            "export default function defaultSink(cmd) {\n  execSync(cmd);\n}\n"
        ),
        "services/index.js": (
            "export { runQuery as safeQuery } from '../helpers/query.js';\n"
            "export { default as runDefault } from '../helpers/query.js';\n"
        ),
        "index.js": "export * from './services/index.js';\n",
        "app.js": (
            "import { safeQuery, runDefault } from './index.js';\n"
            "export function handleSql() {\n"
            "  const raw = req.query.q;\n"
            "  return safeQuery(raw);\n"
            "}\n"
            "export function handleCmd() {\n"
            "  const cmd = req.body.c;\n"
            "  runDefault(cmd);\n"
            "}\n"
            "export function handleClean() {\n"
            "  const ok = 'SELECT 1';\n"
            "  return safeQuery(ok);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True
    assert rep.truncated is False

    # Edges resolve all the way through 3 barrels back to original declaration IDs
    edges = {(e.kind, e.caller_id, e.callee_id) for e in rep.dataflow_edges}
    assert ("arg_to_param", "app.js:handleSql", "helpers/query.js:runQuery") in edges
    assert ("arg_to_param", "app.js:handleCmd", "helpers/query.js:defaultSink") in edges
    assert ("arg_to_param", "app.js:handleClean", "helpers/query.js:runQuery") in edges

    # Taint reaches sinks ONLY from tainted callers (call-site isolation preserved)
    taint = {(f.caller_id, f.callee_id) for f in rep.taint_findings}
    assert ("app.js:handleSql", "helpers/query.js:runQuery") in taint
    assert ("app.js:handleCmd", "helpers/query.js:defaultSink") in taint
    assert ("app.js:handleClean", "helpers/query.js:runQuery") not in taint


def test_ts_star_reexport_ambiguity_and_cycle_termination() -> None:
    files = {
        "a.ts": "export function collide(x: string): void { execSync(x); }\n",
        "b.ts": "export function collide(x: string): void { db.query(x); }\n",
        "barrel.ts": "export * from './a';\nexport * from './b';\n",
        "cyc1.ts": "export * from './cyc2';\n",
        "cyc2.ts": "export * from './cyc1';\n",
        "app.ts": (
            "import { collide } from './barrel';\n"
            "import { missing } from './cyc1';\n"
            "export function run(req: any) {\n"
            "  const v: string = req.body.v;\n"
            "  collide(v);\n"
            "  missing(v);\n"
            "}\n"
        ),
    }
    rep1 = analyze_jsts_interprocedural(files)
    rep2 = analyze_jsts_interprocedural(files)
    assert rep1 == rep2  # deterministic
    assert rep1.fixed_point_converged is True

    # Ambiguous star export MUST NOT be resolved arbitrarily
    ambig = [c for c in rep1.call_resolutions if c.callee_expr == "collide"]
    assert len(ambig) == 1
    assert ambig[0].status == "ambiguous"
    assert ambig[0].target_id is None
    assert set(ambig[0].candidates) == {"a.ts:collide", "b.ts:collide"}
    assert rep1.taint_findings == ()

    # Cyclic missing export terminates cleanly as unresolved
    cyc = [c for c in rep1.call_resolutions if c.callee_expr == "missing"]
    assert len(cyc) == 1
    assert cyc[0].status == "unresolved"


def test_commonjs_require_exports_and_reassignment() -> None:
    files = {
        "cjs_obj.js": (
            "function runQuery(q) { return db.query(q); }\n"
            "function oldFn(x) { return db.query(x); }\n"
            "exports.oldFn = oldFn;\n"
            "module.exports = { runQuery };\n"
        ),
        "cjs_direct.js": (
            "function execDirect(c) { execSync(c); }\nmodule.exports = execDirect;\n"
        ),
        "app.js": (
            "const { runQuery: execQ, oldFn } = require('./cjs_obj');\n"
            "const helper = require('./cjs_obj');\n"
            "const direct = require('./cjs_direct');\n"
            "function handler() {\n"
            "  const q = req.query.q;\n"
            "  execQ(q);\n"
            "  helper.runQuery(q);\n"
            "  direct(q);\n"
            "  oldFn(q);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True

    resolved = {(c.callee_expr, c.status, c.target_id) for c in rep.call_resolutions}
    assert ("execQ", "resolved", "cjs_obj.js:runQuery") in resolved
    assert ("helper.runQuery", "resolved", "cjs_obj.js:runQuery") in resolved
    assert ("direct", "resolved", "cjs_direct.js:execDirect") in resolved
    # `module.exports = { runQuery }` supersedes prior `exports.oldFn`
    assert ("oldFn", "unresolved", None) in resolved

    taint_targets = {f.callee_id for f in rep.taint_findings}
    assert taint_targets == {"cjs_obj.js:runQuery", "cjs_direct.js:execDirect"}


def test_literal_dynamic_import_vs_computed_import() -> None:
    files = {
        "svc.ts": "export function run(cmd: string): void { execSync(cmd); }\n",
        "app.ts": (
            "export async function good(req: any, name: string) {\n"
            "  const mod = await import('./svc');\n"
            "  const c: string = req.body.c;\n"
            "  mod.run(c);\n"
            "  await import(name);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True

    edges = {(e.kind, e.caller_id, e.callee_id) for e in rep.dataflow_edges}
    assert ("arg_to_param", "app.ts:good", "svc.ts:run") in edges
    taint = {(f.caller_id, f.callee_id) for f in rep.taint_findings}
    assert ("app.ts:good", "svc.ts:run") in taint

    # Computed import(name) remains unsupported
    dyn_calls = [c for c in rep.call_resolutions if c.callee_expr == "import"]
    statuses = {c.status for c in dyn_calls}
    assert "unsupported" in statuses


def test_path_traversal_blocked_and_project_api_integration(tmp_path: Path) -> None:
    # Relative traversal outside repository root is strictly blocked
    assert resolve_relative_module("src/app.js", "../../etc/passwd", {"src/app.js"}) is None

    repo = tmp_path / "m10_api"
    repo.mkdir()
    (repo / "core").mkdir()
    (repo / "core" / "sink.js").write_text(
        "export function sink(q) { return db.query(q); }\n", encoding="utf-8"
    )
    (repo / "index.js").write_text("export * from './core/sink.js';\n", encoding="utf-8")
    (repo / "entry.js").write_text(
        "import { sink } from './index.js';\n"
        "export function run() { const q = req.query.q; return sink(q); }\n",
        encoding="utf-8",
    )
    proj = Project(repo)
    assert len(proj.analyze_jsts_interprocedural_taint()) == 1

    token = "m10-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200
    body = client.get("/api/intelligence/interproc", headers=headers).json()
    assert body["totals"]["dataflow_edges"] == 1
    assert body["totals"]["taint_findings"] == 1
    assert body["dataflow_edges"][0]["callee_id"] == "core/sink.js:sink"


def test_cache_version_bumped_for_m10() -> None:
    assert ANALYZER_CACHE_VERSION == "2.2-jsts-modules-v1"
