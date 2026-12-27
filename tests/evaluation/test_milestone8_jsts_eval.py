"""Cross-language accuracy evaluation & snapshot hardening tests (NEUROVERSE 2.2.0 M8)."""

from __future__ import annotations

from pathlib import Path

from neuroverse.intelligence.js_dataflow import analyze_jsts_dataflow, analyze_jsts_taint
from neuroverse.storage.cache import ANALYZER_CACHE_VERSION
from neuroverse.storage.snapshot import capture_snapshot, verify_snapshot


def _metrics(tp: int, fp: int, tn: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return prec, rec, f1


def test_js_dataflow_ground_truth_and_reassignment() -> None:
    js = """function process(input) {
  let value = input;
  value = sanitize(value);
  return value;
}

const fetchItem = async (id) => {
  const data = await load(id);
  const unrelated = 42;
  return data;
};
"""
    fns = analyze_jsts_dataflow("app.js", js)
    by_scope = {f.scope: f for f in fns}
    assert "process" in by_scope
    assert "fetchItem" in by_scope

    proc_steps = [(s.kind, s.source, s.target) for s in by_scope["process"].steps]
    # Parameter -> assign value#1 -> reassign value#2 -> return value#2 (not stale value#1)
    assert ("param", "<param:input>", "input#1") in proc_steps
    assert ("assign", "input#1", "value#1") in proc_steps
    assert ("reassign", "sanitize(value)", "value#2") in proc_steps
    assert ("return", "value#2", "<return:process>") in proc_steps
    assert ("return", "value#1", "<return:process>") not in proc_steps

    # Async arrow function unwraps await and does not link unrelated variable to return
    fetch_steps = [(s.kind, s.source, s.target) for s in by_scope["fetchItem"].steps]
    assert ("return", "data#1", "<return:fetchItem>") in fetch_steps
    assert ("return", "unrelated#1", "<return:fetchItem>") not in fetch_steps


def test_ts_dataflow_and_conditional_context() -> None:
    ts = """export function compute(x: number, flag: boolean): number {
  let out: number = x;
  if (flag) {
    out = x + 1;
  }
  return out;
}
"""
    fns = analyze_jsts_dataflow("math.ts", ts)
    assert len(fns) == 1
    assert fns[0].language == "typescript"
    assert fns[0].parameters == ("x", "flag")
    cond_steps = [s for s in fns[0].steps if s.conditional]
    assert len(cond_steps) == 1
    assert cond_steps[0].kind == "reassign"
    assert cond_steps[0].target == "out#2"


def test_jsts_taint_confusion_matrix_and_advisory_sanitizers() -> None:
    js = """function badSql() {
  const q = req.query.q;
  return db.query(q);
}

function badShell() {
  const cmd = req.body.cmd;
  child_process.exec(cmd);
}

function advisoryHtml() {
  const raw = req.query.name;
  const safe = DOMPurify.sanitize(raw);
  res.send(safe);
}

function reassignedClean() {
  let v = req.query.x;
  v = "constant_safe";
  res.send(v);
}

function cleanFn() {
  const msg = "hello";
  res.send(msg);
}

function unknownCallClean() {
  const a = req.query.a;
  customHelper(a);
}
"""
    findings = analyze_jsts_taint("routes.js", js)
    predicted_scopes = {f.scope for f in findings}

    # Explicit finite candidate universe
    universe = {
        "badSql": True,
        "badShell": True,
        "advisoryHtml": True,  # advisory-only sanitizer MUST keep finding visible at low conf
        "reassignedClean": False,
        "cleanFn": False,
        "unknownCallClean": False,
    }
    tp = sum(1 for k, exp in universe.items() if exp and k in predicted_scopes)
    fp = sum(1 for k, exp in universe.items() if not exp and k in predicted_scopes)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in predicted_scopes)
    fn = sum(1 for k, exp in universe.items() if exp and k not in predicted_scopes)
    prec, rec, f1 = _metrics(tp, fp, tn, fn)
    assert (tp, fp, tn, fn) == (3, 0, 3, 0)
    assert prec == 1.0 and rec == 1.0 and f1 == 1.0

    # Advisory sanitizer MUST retain low confidence & note
    adv = [f for f in findings if f.scope == "advisoryHtml"]
    assert len(adv) == 1
    assert adv[0].confidence == "low"
    assert any("DOMPurify.sanitize" in n for n in adv[0].advisory_notes)


def test_ts_taint_positive_and_negative() -> None:
    ts = """export function readUserFile(req: any) {
  const name: string = req.params.file;
  const base = path.basename(name);
  return fs.readFileSync(base);
}

export function safeConstant(): string {
  const p: string = "/static/info.txt";
  return fs.readFileSync(p);
}
"""
    findings = analyze_jsts_taint("files.ts", ts)
    assert len(findings) == 1
    assert findings[0].language == "typescript"
    assert findings[0].scope == "readUserFile"
    assert findings[0].confidence == "low"
    assert any("path.basename" in n for n in findings[0].advisory_notes)


def test_snapshot_detects_added_deleted_renamed_and_content_drift(tmp_path: Path) -> None:
    repo = tmp_path / "snap_repo"
    repo.mkdir()
    a = repo / "a.py"
    a.write_text("x = 1\n", encoding="utf-8")

    import hashlib

    sha_a = hashlib.sha256(a.read_bytes()).hexdigest()
    before = capture_snapshot(repo, ["a.py"], sha256_by_path={"a.py": sha_a})

    # Clean check with matching inventory
    ok = verify_snapshot(repo, before, verify_content=True, current_paths={"a.py"})
    assert ok.consistent is True
    assert ok.added_paths == ()

    # Newly created file detected
    (repo / "new.py").write_text("y = 2\n", encoding="utf-8")
    added = verify_snapshot(repo, before, verify_content=True, current_paths={"a.py", "new.py"})
    assert added.consistent is False
    assert added.added_paths == ("new.py",)

    # Same-size / same-mtime modification detected via SHA-256 content check
    st_before = a.stat()
    a.write_text("x = 9\n", encoding="utf-8")
    import os

    os.utime(a, ns=(st_before.st_atime_ns, st_before.st_mtime_ns))
    mod = verify_snapshot(repo, before, verify_content=True, current_paths={"a.py"})
    assert mod.consistent is False
    assert mod.modified_paths == ("a.py",)

    # Rename appears as delete + add
    a.unlink()
    (repo / "b.py").write_text("x = 9\n", encoding="utf-8")
    ren = verify_snapshot(repo, before, verify_content=True, current_paths={"b.py"})
    assert ren.consistent is False
    assert ren.deleted_paths == ("a.py",)
    assert ren.added_paths == ("b.py",)


def test_cache_version_bumped_for_jsts() -> None:
    assert ANALYZER_CACHE_VERSION == "2.2-jsts-interproc-v1"
