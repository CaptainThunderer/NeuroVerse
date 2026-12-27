"""Milestone 10 gap-closure: namespace re-export member chaining, bounds, and matrices."""

from __future__ import annotations

from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural


def _cm(
    universe: dict[tuple[str, str], bool],
    predicted: set[tuple[str, str]],
) -> tuple[int, int, int, int, float, float, float]:
    tp = sum(1 for k, exp in universe.items() if exp and k in predicted)
    fp = sum(1 for k, exp in universe.items() if not exp and k in predicted)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in predicted)
    fn = sum(1 for k, exp in universe.items() if exp and k not in predicted)
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return tp, fp, tn, fn, prec, rec, f1


def test_js_namespace_reexport_member_chaining() -> None:
    files = {
        "helpers/query.js": "export function runQuery(value) {\n  return db.query(value);\n}\n",
        "helpers/index.js": "export * as utilities from './query.js';\n",
        "app.js": (
            "import { utilities, utilities as u } from './helpers/index.js';\n"
            "export function handler() {\n"
            "  const raw = req.query.v;\n"
            "  return utilities.runQuery(raw);\n"
            "}\n"
            "export function aliasedHandler() {\n"
            "  const raw = req.body.v;\n"
            "  return u.runQuery(raw);\n"
            "}\n"
            "export function cleanHandler() {\n"
            "  const ok = 'SELECT 1';\n"
            "  return utilities.runQuery(ok);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True
    assert rep.truncated is False

    resolved = {
        (c.callee_expr, c.target_id) for c in rep.call_resolutions if c.status == "resolved"
    }
    assert ("utilities.runQuery", "helpers/query.js:runQuery") in resolved
    assert ("u.runQuery", "helpers/query.js:runQuery") in resolved

    taint_callers = {f.caller_id for f in rep.taint_findings}
    assert taint_callers == {"app.js:handler", "app.js:aliasedHandler"}


def test_ts_namespace_reexport_member_chaining_matrix() -> None:
    files = {
        "helpers/exec.ts": "export function runCmd(cmd: string): void { execSync(cmd); }\n",
        "helpers/index.ts": "export * as shellUtils from './exec';\n",
        "decoy.ts": "export function runCmd(cmd: string): void { safeLog(cmd); }\n",
        "app.ts": (
            "import { shellUtils } from './helpers/index';\n"
            "export function bad(req: any) {\n"
            "  const c: string = req.body.c;\n"
            "  shellUtils.runCmd(c);\n"
            "}\n"
            "export function clean() {\n"
            "  const ok: string = 'echo hi';\n"
            "  shellUtils.runCmd(ok);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True

    predicted = {
        (c.caller_id, c.target_id)
        for c in rep.call_resolutions
        if c.status == "resolved" and c.target_id is not None
    }
    universe = {
        ("app.ts:bad", "helpers/exec.ts:runCmd"): True,
        ("app.ts:clean", "helpers/exec.ts:runCmd"): True,
        ("app.ts:bad", "decoy.ts:runCmd"): False,
        ("app.ts:clean", "decoy.ts:runCmd"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(universe, predicted)
    assert (tp, fp, tn, fn) == (2, 0, 2, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    taint_callers = {f.caller_id for f in rep.taint_findings}
    assert taint_callers == {"app.ts:bad"}


def test_barrel_depth_limit_and_module_node_limit(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import neuroverse.intelligence.js_interprocedural as ip_mod

    def _make_chain(depth: int) -> dict[str, str]:
        files = {"leaf.js": "export function sink(q) { return db.query(q); }\n"}
        prev = "./leaf.js"
        for i in range(depth):
            cur = f"b{i}.js"
            files[cur] = f"export * from '{prev}';\n"
            prev = f"./{cur}"
        files["app.js"] = (
            f"import {{ sink }} from '{prev}';\n"
            "export function run() { const q = req.query.q; return sink(q); }\n"
        )
        return files

    # Within MAX_REEXPORT_DEPTH = 12 (11 intermediate barrels) -> resolved & converged
    ok_rep = ip_mod.analyze_jsts_interprocedural(_make_chain(11))
    assert ok_rep.truncated is False
    assert ok_rep.fixed_point_converged is True
    assert len(ok_rep.taint_findings) == 1

    # Exceeding MAX_REEXPORT_DEPTH = 12 (14 intermediate barrels) -> truncated & not converged
    deep_rep = ip_mod.analyze_jsts_interprocedural(_make_chain(14))
    assert deep_rep.truncated is True
    assert deep_rep.fixed_point_converged is False

    # Exceeding MAX_MODULE_NODES -> truncated & not converged
    monkeypatch.setattr(ip_mod, "MAX_MODULE_NODES", 2)
    node_rep = ip_mod.analyze_jsts_interprocedural(_make_chain(3))
    assert node_rep.truncated is True
    assert node_rep.fixed_point_converged is False


def test_resolution_chain_evidence_survives_fastapi_serialization(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from fastapi.testclient import TestClient

    from neuroverse.server.app import create_app

    repo = tmp_path / "chain_api"
    (repo / "helpers").mkdir(parents=True)
    (repo / "services").mkdir(parents=True)
    (repo / "helpers" / "query.ts").write_text(
        "export function runQuery(v: string): string { return db.query(v); }\n",
        encoding="utf-8",
    )
    (repo / "services" / "index.ts").write_text(
        "export { runQuery as safeQuery } from '../helpers/query';\n",
        encoding="utf-8",
    )
    (repo / "index.ts").write_text("export * from './services/index';\n", encoding="utf-8")
    (repo / "a.ts").write_text("export function dup(x: string): void {}\n", encoding="utf-8")
    (repo / "b.ts").write_text("export function dup(x: string): void {}\n", encoding="utf-8")
    (repo / "amb.ts").write_text("export * from './a';\nexport * from './b';\n", encoding="utf-8")
    (repo / "app.ts").write_text(
        "import { safeQuery } from './index';\n"
        "import { dup } from './amb';\n"
        "export async function run(req: any, dyn: string) {\n"
        "  const q: string = req.query.q;\n"
        "  safeQuery(q);\n"
        "  dup(q);\n"
        "  await import(dyn);\n"
        "}\n",
        encoding="utf-8",
    )

    token = "m10-evidence-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    assert client.get("/api/intelligence/interproc").status_code == 401
    headers = {"X-Neuroverse-Token": token}
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200
    body = client.get("/api/intelligence/interproc", headers=headers).json()

    by_expr = {c["callee_expr"]: c for c in body["call_resolutions"]}
    sq = by_expr["safeQuery"]
    assert sq["status"] == "resolved"
    assert sq["target_id"] == "helpers/query.ts:runQuery"
    assert sq["resolution_strategy"] == "star-reexport"
    assert sq["resolution_chain"] == [
        "index.ts:safeQuery",
        "services/index.ts:safeQuery",
        "helpers/query.ts:runQuery",
    ]

    dup = by_expr["dup"]
    assert dup["status"] == "ambiguous"
    assert set(dup["candidates"]) == {"a.ts:dup", "b.ts:dup"}
    assert dup["reason"]

    imp = by_expr["import"]
    assert imp["status"] == "unsupported"
    assert imp["resolution_strategy"] == "computed-dynamic-import"
    assert imp["reason"]
