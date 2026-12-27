"""Separate JS/TS accuracy matrices, mixed-repo API audit, and scan snapshot drift tests."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.registry import default_registry
from neuroverse.config import ScanConfig
from neuroverse.project import Project
from neuroverse.scanner.pipeline import scan_repository
from neuroverse.server.app import create_app


def _cm(
    universe: dict[tuple[str, str, str, str], bool],
    predicted: set[tuple[str, str, str, str]],
) -> tuple[int, int, int, int, float, float, float]:
    tp = sum(1 for k, exp in universe.items() if exp and k in predicted)
    fp = sum(1 for k, exp in universe.items() if not exp and k in predicted)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in predicted)
    fn = sum(1 for k, exp in universe.items() if exp and k not in predicted)
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return tp, fp, tn, fn, prec, rec, f1


def test_separate_js_dataflow_matrix_via_project_api(tmp_path: Path) -> None:
    repo = tmp_path / "js_df_repo"
    repo.mkdir()
    (repo / "mod.js").write_text(
        """function chain(input, unused) {
  let v = input;
  v = transform(v);
  const other = 123;
  return v;
}
function condFn(a, flag) {
  let r = a;
  if (flag) {
    r = nextVal(a);
  }
  return r;
}
""",
        encoding="utf-8",
    )
    proj = Project(repo)
    flows = proj.analyze_jsts_dataflow()
    predicted = {
        (f.scope, s.kind, s.source, s.target)
        for f in flows
        if f.language == "javascript"
        for s in f.steps
    }
    universe = {
        ("chain", "param", "<param:input>", "input#1"): True,
        ("chain", "assign", "input#1", "v#1"): True,
        ("chain", "reassign", "transform(v)", "v#2"): True,
        ("chain", "return", "v#2", "<return:chain>"): True,
        ("condFn", "reassign", "nextVal(a)", "r#2"): True,
        # Negatives: obsolete version, unrelated return, wrong source
        ("chain", "return", "v#1", "<return:chain>"): False,
        ("chain", "return", "other#1", "<return:chain>"): False,
        ("chain", "assign", "unused#1", "v#1"): False,
        ("condFn", "return", "flag#1", "<return:condFn>"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(universe, predicted)
    assert (tp, fp, tn, fn) == (5, 0, 4, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0


def test_separate_ts_dataflow_matrix_via_project_api(tmp_path: Path) -> None:
    repo = tmp_path / "ts_df_repo"
    repo.mkdir()
    (repo / "mod.ts").write_text(
        """export async function load(id: string, extra: number): Promise<string> {
  const res = await fetchItem(id);
  let out: string = res;
  out = format(out);
  const dead = "nope";
  return out;
}
""",
        encoding="utf-8",
    )
    proj = Project(repo)
    flows = proj.analyze_jsts_dataflow()
    predicted = {
        (f.scope, s.kind, s.source, s.target)
        for f in flows
        if f.language == "typescript"
        for s in f.steps
    }
    universe = {
        ("load", "param", "<param:id>", "id#1"): True,
        ("load", "assign", "res#1", "out#1"): True,
        ("load", "reassign", "format(out)", "out#2"): True,
        ("load", "return", "out#2", "<return:load>"): True,
        # Negatives
        ("load", "return", "out#1", "<return:load>"): False,
        ("load", "return", "dead#1", "<return:load>"): False,
        ("load", "assign", "extra#1", "out#1"): False,
    }
    tp, fp, tn, fn, prec, rec, f1 = _cm(universe, predicted)
    assert (tp, fp, tn, fn) == (4, 0, 3, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0


def test_separate_js_and_ts_taint_matrices_via_project_api(tmp_path: Path) -> None:
    repo = tmp_path / "mixed_taint"
    repo.mkdir()
    (repo / "a.js").write_text(
        """function jsBadSql() { const q = req.query.q; return db.query(q); }
function jsAdvisoryHtml() { const x = req.body.h; res.send(escapeHtml(x)); }
function jsReassigned() { let v = req.query.v; v = "safe"; res.send(v); }
function jsClean() { const m = "ok"; res.send(m); }
function jsUnknown() { const u = req.params.u; customLog(u); }
""",
        encoding="utf-8",
    )
    (repo / "b.ts").write_text(
        """export function tsBadShell(req: any) { const c: string = req.body.c; execSync(c); }
export function tsAdvisoryPath(req: any) {
  const f: string = req.params.f;
  return fs.readFileSync(path.basename(f));
}
export function tsReassigned(req: any) { let q: string = req.query.q; q = "ok"; return db.query(q); }
export function tsClean() { const s: string = "hi"; return res.send(s); }
""",
        encoding="utf-8",
    )
    proj = Project(repo)
    findings = proj.analyze_jsts_taint()

    js_pred = {f.scope for f in findings if f.language == "javascript"}
    ts_pred = {f.scope for f in findings if f.language == "typescript"}
    assert js_pred == {"jsBadSql", "jsAdvisoryHtml"}
    assert ts_pred == {"tsBadShell", "tsAdvisoryPath"}

    for f in findings:
        if f.scope in ("jsAdvisoryHtml", "tsAdvisoryPath"):
            assert f.confidence == "low"
            assert len(f.advisory_notes) >= 1


def test_mixed_py_js_ts_api_integration(tmp_path: Path) -> None:
    repo = tmp_path / "polyglot_m8"
    repo.mkdir()
    (repo / "py_app.py").write_text(
        "def py_fn():\n    x = request.args.get('q')\n    render_template_string(x)\n",
        encoding="utf-8",
    )
    (repo / "js_app.js").write_text(
        "function js_fn() { const y = req.query.y; db.query(y); }\n",
        encoding="utf-8",
    )
    (repo / "ts_app.ts").write_text(
        "export function ts_fn(req: any) { const z: string = req.body.z; execSync(z); }\n",
        encoding="utf-8",
    )
    token = "m8-audit-token"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}
    assert client.post("/api/scan", headers=headers, json={"path": str(repo)}).status_code == 200

    df = client.get("/api/intelligence/dataflow", headers=headers).json()
    assert df["python_files_analyzed"] == 1
    assert df["jsts_files_analyzed"] == 2
    assert set(df["supported_languages"]) == {"python", "javascript", "typescript", "tsx"}

    tn = client.get("/api/intelligence/taint", headers=headers).json()
    assert tn["python_files_analyzed"] == 1
    assert tn["jsts_files_analyzed"] == 2
    assert tn["total"] == 3
    paths = {f["path"] for f in tn["findings"]}
    assert paths == {"py_app.py", "js_app.js", "ts_app.ts"}


def test_normal_scan_detects_added_deleted_and_same_size_edit(tmp_path: Path) -> None:
    def _run_with_mutator(name: str, mutator) -> list[str]:  # type: ignore[no-untyped-def]
        repo = tmp_path / name
        repo.mkdir()
        (repo / "a.py").write_text("x = 1\n", encoding="utf-8")

        class _MutatorAnalyzer(Analyzer):
            name = "mutator_test"

            def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
                mutator(context.root)
                return AnalyzerResult()

        reg = default_registry()
        reg.register(_MutatorAnalyzer())
        res = scan_repository(repo, ScanConfig(incremental_cache=True), registry=reg)
        return [w.code for w in res.warnings]

    # Added file mid-scan
    w_add = _run_with_mutator(
        "add_case", lambda r: (r / "created_mid_scan.py").write_text("z = 9\n", encoding="utf-8")
    )
    assert "snapshot-inconsistent" in w_add

    # Deleted file mid-scan
    w_del = _run_with_mutator("del_case", lambda r: (r / "a.py").unlink())
    assert "snapshot-inconsistent" in w_del

    # Same-size / same-mtime modification mid-scan
    def _same_size(r: Path) -> None:
        p = r / "a.py"
        st = p.stat()
        p.write_text("x = 9\n", encoding="utf-8")
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))

    w_mod = _run_with_mutator("mod_case", _same_size)
    assert "snapshot-inconsistent" in w_mod


def test_normal_scan_detects_rename_and_skips_cache_publication(tmp_path: Path) -> None:
    from neuroverse.storage.cache import ScanCache

    repo = tmp_path / "rename_case"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")

    class _RenameAnalyzer(Analyzer):
        name = "rename_mutator_test"

        def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
            (context.root / "a.py").rename(context.root / "b.py")
            return AnalyzerResult()

    reg = default_registry()
    reg.register(_RenameAnalyzer())
    res = scan_repository(repo, ScanConfig(incremental_cache=True), registry=reg)

    snap_warnings = [w for w in res.warnings if w.code == "snapshot-inconsistent"]
    assert len(snap_warnings) == 1
    msg = snap_warnings[0].message
    assert "deleted=['a.py']" in msg
    assert "added=['b.py']" in msg
    assert "cache publication skipped" in msg

    cache_db = repo / ".neuroverse" / "scan_cache.db"
    if cache_db.exists():
        cache = ScanCache(cache_db)
        assert cache.load_fingerprints(str(repo.resolve())) == {}
        assert cache.load_modules(str(repo.resolve())) == {}
