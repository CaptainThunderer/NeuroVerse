"""Ground-truth evaluation & API integration tests for JS/TS interprocedural (M9)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural
from neuroverse.project import Project
from neuroverse.server.app import create_app
from neuroverse.storage.cache import ANALYZER_CACHE_VERSION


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


def test_js_interproc_call_resolution_and_taint_matrix() -> None:
    files = {
        "sink.js": (
            "export function runSql(q) {\n"
            "  return db.query(q);\n"
            "}\n"
            "export function echo(x) {\n"
            "  return x;\n"
            "}\n"
            "export function uncalledHelper(z) {\n"
            "  return db.query(z);\n"
            "}\n"
        ),
        "decoy.js": ("export function runSql(q) {\n  return safeLog(q);\n}\n"),
        "app.js": (
            "import { runSql as execSql, echo } from './sink.js';\n"
            "export function badEntry() {\n"
            "  const raw = req.query.q;\n"
            "  execSql(raw);\n"
            "}\n"
            "export function cleanEntry() {\n"
            "  const safe = 'SELECT 1';\n"
            "  execSql(safe);\n"
            "}\n"
            "export function retEntry() {\n"
            "  const raw = req.body.name;\n"
            "  const out = echo(raw);\n"
            "  execSql(out);\n"
            "}\n"
            "export function dynEntry(name) {\n"
            "  return import(name);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True
    assert rep.truncated is False

    # Call-target resolution ground truth
    resolved_pairs = {
        (c.caller_id, c.target_id)
        for c in rep.call_resolutions
        if c.status == "resolved" and c.target_id is not None
    }
    call_universe = {
        ("app.js:badEntry", "sink.js:runSql"): True,
        ("app.js:cleanEntry", "sink.js:runSql"): True,
        ("app.js:retEntry", "sink.js:echo"): True,
        ("app.js:retEntry", "sink.js:runSql"): True,
        # Negatives: decoy module, uncalled helper
        ("app.js:badEntry", "decoy.js:runSql"): False,
        ("app.js:retEntry", "decoy.js:runSql"): False,
        ("app.js:badEntry", "sink.js:uncalledHelper"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(call_universe, resolved_pairs)
    assert (tp, fp, tn, fn) == (4, 0, 3, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    # Dynamic import() marked unsupported
    dyn_calls = [c for c in rep.call_resolutions if c.caller_id == "app.js:dynEntry"]
    assert any(c.status == "unsupported" and c.callee_expr == "import" for c in dyn_calls)

    # Call-site isolation: badEntry and retEntry tainted; cleanEntry NOT tainted
    taint_pairs = {(f.caller_id, f.callee_id) for f in rep.taint_findings}
    taint_universe = {
        ("app.js:badEntry", "sink.js:runSql"): True,
        ("app.js:retEntry", "sink.js:runSql"): True,
        ("app.js:cleanEntry", "sink.js:runSql"): False,
        ("app.js:badEntry", "decoy.js:runSql"): False,
    }
    ttp, tfp, ttn, tfn, tprec, trec, tf1 = _cm(taint_universe, taint_pairs)
    assert (ttp, tfp, ttn, tfn) == (2, 0, 2, 0)
    assert tprec == 1.0 and trec == 1.0 and tf1 == 1.0


def test_ts_interproc_default_namespace_and_advisory_sanitizer() -> None:
    files = {
        "html.ts": (
            "export default function renderUser(val: string) {\n"
            "  const clean = DOMPurify.sanitize(val);\n"
            "  res.send(clean);\n"
            "}\n"
        ),
        "shell.ts": ("export function runShell(cmd: string): void {\n  execSync(cmd);\n}\n"),
        "controller.ts": (
            "import renderUser from './html';\n"
            "import * as sh from './shell';\n"
            "export function handleHtml(req: any) {\n"
            "  const body: string = req.body.content;\n"
            "  renderUser(body);\n"
            "}\n"
            "export function handleShell(req: any) {\n"
            "  const cmd: string = req.query.cmd;\n"
            "  sh.runShell(cmd);\n"
            "}\n"
            "export function handleClean() {\n"
            "  const ok: string = 'hello';\n"
            "  sh.runShell(ok);\n"
            "}\n"
        ),
    }
    rep = analyze_jsts_interprocedural(files)
    assert rep.fixed_point_converged is True

    taint_pairs = {(f.caller_id, f.callee_id) for f in rep.taint_findings}
    assert ("controller.ts:handleHtml", "html.ts:renderUser") in taint_pairs
    assert ("controller.ts:handleShell", "shell.ts:runShell") in taint_pairs
    assert ("controller.ts:handleClean", "shell.ts:runShell") not in taint_pairs

    # Advisory-only sanitizer preserves finding with low confidence & note
    html_hits = [f for f in rep.taint_findings if f.caller_id == "controller.ts:handleHtml"]
    assert len(html_hits) == 1
    assert html_hits[0].language == "typescript"
    assert html_hits[0].confidence == "low"
    assert any("DOMPurify.sanitize" in n for n in html_hits[0].advisory_notes)


def test_recursion_and_cyclic_imports_converge_deterministically() -> None:
    files = {
        "a.js": (
            "import { pingB } from './b.js';\n"
            "export function pingA(n) {\n"
            "  return n > 0 ? pingB(n - 1) : 0;\n"
            "}\n"
            "export function selfRec(n) {\n"
            "  return selfRec(n - 1);\n"
            "}\n"
        ),
        "b.js": (
            "import { pingA } from './a.js';\n"
            "export function pingB(n) {\n"
            "  return n > 0 ? pingA(n - 1) : 0;\n"
            "}\n"
        ),
    }
    rep1 = analyze_jsts_interprocedural(files)
    rep2 = analyze_jsts_interprocedural(files)
    assert rep1 == rep2  # deterministic across repeated runs
    assert rep1.fixed_point_converged is True
    assert "a.js:selfRec" in rep1.recursive_functions
    assert "a.js:pingA" in rep1.recursive_functions
    assert "b.js:pingB" in rep1.recursive_functions


def test_project_api_and_interproc_endpoint_mixed_languages(tmp_path: Path) -> None:
    repo = tmp_path / "m9_mixed"
    repo.mkdir()
    (repo / "py_mod.py").write_text(
        "def py_sink(cmd):\n    os.system(cmd)\ndef py_entry():\n    x = input()\n    py_sink(x)\n",
        encoding="utf-8",
    )
    (repo / "js_sink.js").write_text(
        "export function jsSink(q) {\n  db.query(q);\n}\n",
        encoding="utf-8",
    )
    (repo / "js_app.js").write_text(
        "import { jsSink } from './js_sink.js';\n"
        "export function jsEntry() {\n"
        "  const raw = req.query.q;\n"
        "  jsSink(raw);\n"
        "}\n",
        encoding="utf-8",
    )
    (repo / "ts_sink.ts").write_text(
        "export function tsSink(c: string) {\n  execSync(c);\n}\n",
        encoding="utf-8",
    )
    (repo / "ts_app.ts").write_text(
        "import { tsSink } from './ts_sink';\n"
        "export function tsEntry(req: any) {\n"
        "  const c: string = req.body.c;\n"
        "  tsSink(c);\n"
        "}\n",
        encoding="utf-8",
    )

    proj = Project(repo)
    js_ip = proj.analyze_jsts_interprocedural_taint()
    assert len(js_ip) == 2

    token = "m9-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    assert client.get("/api/intelligence/interproc").status_code == 401

    headers = {"X-Neuroverse-Token": token}
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200
    res = client.get("/api/intelligence/interproc", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["python_files_analyzed"] == 1
    assert body["jsts_files_analyzed"] == 4
    assert set(body["supported_languages"]) == {"python", "javascript", "typescript", "tsx"}
    langs = {f["language"] for f in body["taint_findings"]}
    assert langs == {"python", "javascript", "typescript"}
    assert body["fixed_point_converged"] is True


def test_cache_version_bumped_for_m9() -> None:
    assert ANALYZER_CACHE_VERSION == "2.2-jsts-interproc-v1"
