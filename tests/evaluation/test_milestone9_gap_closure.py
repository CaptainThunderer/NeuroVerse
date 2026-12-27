"""Milestone 9 gap-closure: real cross-module JS & TS interprocedural edges & matrices."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.project import Project
from neuroverse.server.app import create_app


def _cm(
    universe: dict[tuple[str, str, str], bool],
    predicted: set[tuple[str, str, str]],
) -> tuple[int, int, int, int, float, float, float]:
    tp = sum(1 for k, exp in universe.items() if exp and k in predicted)
    fp = sum(1 for k, exp in universe.items() if not exp and k in predicted)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in predicted)
    fn = sum(1 for k, exp in universe.items() if exp and k not in predicted)
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return tp, fp, tn, fn, prec, rec, f1


def test_js_full_cross_module_chain_and_edges(tmp_path: Path) -> None:
    repo = tmp_path / "js_full_chain"
    repo.mkdir()
    (repo / "helper.js").write_text(
        "export function wrap(input) {\n"
        "  const tmp = input;\n"
        "  return tmp;\n"
        "}\n"
        "export function execQuery(q) {\n"
        "  return db.query(q);\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "app.js").write_text(
        "import { wrap, execQuery } from './helper.js';\n"
        "export function badHandler(flag) {\n"
        "  const raw = req.query.id;\n"
        "  const out = wrap(raw);\n"
        "  if (flag) {\n"
        "    return execQuery(out);\n"
        "  }\n"
        "}\n"
        "export function cleanHandler() {\n"
        "  const safe = 'constant';\n"
        "  const out = wrap(safe);\n"
        "  return execQuery(out);\n"
        "}\n",
        encoding="utf-8",
    )

    proj = Project(repo)
    rep = proj.analyze_jsts_interprocedural_dataflow()
    assert rep.fixed_point_converged is True

    # Mandatory explicit edge assertions (arg_to_param + return_to_caller)
    edge_keys = {(e.kind, e.caller_id, e.callee_id) for e in rep.dataflow_edges}
    universe = {
        ("arg_to_param", "app.js:badHandler", "helper.js:wrap"): True,
        ("return_to_caller", "app.js:badHandler", "helper.js:wrap"): True,
        ("arg_to_param", "app.js:badHandler", "helper.js:execQuery"): True,
        ("arg_to_param", "app.js:cleanHandler", "helper.js:wrap"): True,
        ("return_to_caller", "app.js:cleanHandler", "helper.js:wrap"): True,
        ("arg_to_param", "app.js:cleanHandler", "helper.js:execQuery"): True,
        # Negatives: reversed caller/callee
        ("arg_to_param", "helper.js:wrap", "app.js:badHandler"): False,
        ("return_to_caller", "app.js:badHandler", "helper.js:execQuery"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(universe, edge_keys)
    assert (tp, fp, tn, fn) == (6, 0, 2, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    # Parameter-to-return summary verified for helper.js:wrap
    wrap_sum = next(s for s in rep.summaries if s.function_id == "helper.js:wrap")
    assert wrap_sum.param_to_return == (0,)

    # Taint reaches execQuery ONLY from badHandler (call-site isolation!)
    taint_pairs = {(f.caller_id, f.callee_id) for f in rep.taint_findings}
    assert ("app.js:badHandler", "helper.js:execQuery") in taint_pairs
    assert ("app.js:cleanHandler", "helper.js:execQuery") not in taint_pairs


def test_ts_full_cross_module_chain_and_edges(tmp_path: Path) -> None:
    repo = tmp_path / "ts_full_chain"
    repo.mkdir()
    (repo / "helper.ts").write_text(
        "export function passThrough(val: string): string {\n"
        "  return val;\n"
        "}\n"
        "export function runCmd(cmd: string): void {\n"
        "  execSync(cmd);\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "handler.ts").write_text(
        "import { passThrough, runCmd } from './helper';\n"
        "export function badTs(req: any) {\n"
        "  const raw: string = req.body.cmd;\n"
        "  const forwarded: string = passThrough(raw);\n"
        "  runCmd(forwarded);\n"
        "}\n"
        "export function cleanTs() {\n"
        "  const safe: string = 'ls';\n"
        "  const forwarded: string = passThrough(safe);\n"
        "  runCmd(forwarded);\n"
        "}\n",
        encoding="utf-8",
    )

    proj = Project(repo)
    rep = proj.analyze_jsts_interprocedural_dataflow()
    assert rep.fixed_point_converged is True

    edge_keys = {(e.kind, e.caller_id, e.callee_id) for e in rep.dataflow_edges}
    universe = {
        ("arg_to_param", "handler.ts:badTs", "helper.ts:passThrough"): True,
        ("return_to_caller", "handler.ts:badTs", "helper.ts:passThrough"): True,
        ("arg_to_param", "handler.ts:badTs", "helper.ts:runCmd"): True,
        ("arg_to_param", "handler.ts:cleanTs", "helper.ts:passThrough"): True,
        ("return_to_caller", "handler.ts:cleanTs", "helper.ts:passThrough"): True,
        ("arg_to_param", "handler.ts:cleanTs", "helper.ts:runCmd"): True,
        # Negatives
        ("arg_to_param", "helper.ts:passThrough", "handler.ts:badTs"): False,
        ("return_to_caller", "handler.ts:badTs", "helper.ts:runCmd"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(universe, edge_keys)
    assert (tp, fp, tn, fn) == (6, 0, 2, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    # Verify via FastAPI endpoint serialization
    token = "m9-gap-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200
    body = client.get("/api/intelligence/interproc", headers=headers).json()
    assert body["totals"]["dataflow_edges"] == 6
    assert all(e["language"] == "typescript" for e in body["dataflow_edges"])
    taint_callers = {f["caller_id"] for f in body["taint_findings"]}
    assert taint_callers == {"handler.ts:badTs"}


def test_truncation_forces_fixed_point_converged_false(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import neuroverse.intelligence.js_interprocedural as mod

    monkeypatch.setattr(mod, "MAX_JS_SUMMARIES", 2)
    files = {
        "a.js": (
            "export function f1(x) { return x; }\n"
            "export function f2(x) { return f1(x); }\n"
            "export function f3(x) { return f2(x); }\n"
        )
    }
    rep1 = mod.analyze_jsts_interprocedural(files)
    rep2 = mod.analyze_jsts_interprocedural(files)
    assert rep1 == rep2
    assert rep1.truncated is True
    assert rep1.fixed_point_converged is False
    assert len(rep1.summaries) == 2
