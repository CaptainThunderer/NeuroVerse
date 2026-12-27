"""Separated ground-truth confusion matrices and Unicode/CRLF column tests for Milestone 4."""

from __future__ import annotations

import json
from pathlib import Path

from neuroverse.intelligence.dataflow import analyze_python_dataflow
from neuroverse.intelligence.runtime_trace import import_runtime_trace
from neuroverse.intelligence.taint import (
    _match_sink,
    _match_source,
    analyze_python_taint,
)


def _metrics(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return round(prec, 4), round(rec, 4), round(f1, 4)


def test_separated_python_dataflow_and_taint_metrics() -> None:
    # 1. Intraprocedural data-flow relationships (deduplicated (kind, source, target) edges)
    df_src = (
        "def compute(x):\n"
        "    a = x\n"
        "    b = a\n"
        "    b = wrap(b)\n"
        "    z = 99\n"
        "    if b:\n"
        "        return b\n"
        "    return a\n"
    )
    flows = analyze_python_dataflow("df.py", df_src)
    actual_df = {(s.kind, s.source, s.target) for s in flows[0].steps}
    # Explicit finite candidate universe: 6 positive + 5 negative relationships
    candidate_universe: dict[tuple[str, str, str], bool] = {
        ("param", "<param:x>", "x#1"): True,
        ("assign", "x#1", "a#1"): True,
        ("assign", "a#1", "b#1"): True,
        ("reassign", "wrap(...)", "b#2"): True,
        ("return", "b#2", "<return:compute>"): True,
        ("return", "a#1", "<return:compute>"): True,
        # Negative candidates (must NOT be emitted)
        ("return", "b#1", "<return:compute>"): False,  # obsolete pre-reassignment def
        ("assign", "x#1", "z#1"): False,  # unrelated variable
        ("return", "z#1", "<return:compute>"): False,  # dead local never returned
        ("assign", "z#1", "a#1"): False,  # reverse/unrelated flow
        ("reassign", "x#1", "b#2"): False,  # wrong RHS for reassignment
    }
    df_tp = sum(1 for k, exp in candidate_universe.items() if exp and k in actual_df)
    df_fn = sum(1 for k, exp in candidate_universe.items() if exp and k not in actual_df)
    df_fp = sum(1 for k, exp in candidate_universe.items() if not exp and k in actual_df)
    df_tn = sum(1 for k, exp in candidate_universe.items() if not exp and k not in actual_df)
    df_p, df_r, df_f1 = _metrics(df_tp, df_fp, df_fn)
    assert (df_tp, df_fp, df_tn, df_fn) == (6, 0, 5, 0)
    assert (df_p, df_r, df_f1) == (1.0, 1.0, 1.0)

    # 2. Taint source detection (positive & negative expressions)
    src_cases = [
        ("request.args.get('q')", True),
        ("request.json", True),
        ("input()", True),
        ("os.getenv('K')", True),
        ("user_id + 1", False),
        ("'constant'", False),
        ("math.sqrt(x)", False),
    ]
    s_tp = sum(1 for expr, exp in src_cases if exp and _match_source(expr) is not None)
    s_fn = sum(1 for expr, exp in src_cases if exp and _match_source(expr) is None)
    s_fp = sum(1 for expr, exp in src_cases if not exp and _match_source(expr) is not None)
    s_tn = sum(1 for expr, exp in src_cases if not exp and _match_source(expr) is None)
    assert (s_tp, s_fp, s_tn, s_fn) == (4, 0, 3, 0)

    # 3. Taint sink detection (positive & negative callees)
    sink_cases = [
        ("cursor.execute", True),
        ("os.system", True),
        ("render_template_string", True),
        ("open", True),
        ("print", False),
        ("len", False),
        ("json.dumps", False),
    ]
    k_tp = sum(1 for fn, exp in sink_cases if exp and _match_sink(fn) is not None)
    k_fn = sum(1 for fn, exp in sink_cases if exp and _match_sink(fn) is None)
    k_fp = sum(1 for fn, exp in sink_cases if not exp and _match_sink(fn) is not None)
    k_tn = sum(1 for fn, exp in sink_cases if not exp and _match_sink(fn) is None)
    assert (k_tp, k_fp, k_tn, k_fn) == (4, 0, 3, 0)

    # 4. Source-to-sink path & advisory sanitizer classification
    t_src = (
        "import html, os, shlex\n"
        "def p_sql(c):\n"
        "    q = request.args.get('q')\n"
        "    c.execute(q)\n"
        "def p_html_adv():\n"
        "    x = input()\n"
        "    e = html.escape(x)\n"
        "    render_template_string(e)\n"
        "def p_shell_adv():\n"
        "    y = os.getenv('C')\n"
        "    s = shlex.quote(y)\n"
        "    os.system(s)\n"
        "def p_path_adv():\n"
        "    f = request.args.get('f')\n"
        "    b = os.path.basename(f)\n"
        "    open(b)\n"
        "def n_clean(a):\n"
        "    return a + 1\n"
    )
    findings = analyze_python_taint("m.py", t_src)
    actual_paths = {(f.scope, f.sink_context) for f in findings}
    expected_paths = {
        ("p_sql", "sql"),
        ("p_html_adv", "html"),
        ("p_shell_adv", "shell"),
        ("p_path_adv", "path"),
    }
    assert actual_paths == expected_paths
    advisory = [f for f in findings if f.advisory_notes]
    assert len(advisory) == 3
    assert all(f.confidence == "low" for f in advisory)


def test_runtime_trace_unicode_and_crlf_column_convention(tmp_path: Path) -> None:
    # Line has 6 Unicode chars ('é' is 2 UTF-8 bytes, 1 char) with CRLF ending
    (tmp_path / "uni.py").write_bytes("é = 1\r\n".encode())
    tf = tmp_path / "uni.jsonl"
    rows = [
        # Valid EOL position: column == len("é = 1") == 5
        {
            "trace_id": "t",
            "event_id": "ok_eol",
            "event_type": "call",
            "file_path": "uni.py",
            "line": 1,
            "column": 5,
        },
        # Invalid: column == 6 (> 5 chars, even though UTF-8 byte length is 6)
        {
            "trace_id": "t",
            "event_id": "bad_col",
            "event_type": "call",
            "file_path": "uni.py",
            "line": 1,
            "column": 6,
        },
    ]
    tf.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    rep = import_runtime_trace(tf, repo_root=tmp_path)
    assert rep.invalid_locations == 1
    assert rep.validation_status == "partial"

    # Explicit conversion from 0-based Unicode char offset to UTF-8 byte offset (ast.col_offset)
    sample = "é = 1"
    char_col = 2  # points to '=' in Unicode chars
    byte_col = len(sample[:char_col].encode("utf-8"))
    assert byte_col == 3  # 'é' is 2 bytes + ' ' is 1 byte


def test_end_to_end_project_analyze_taint_confusion_matrix(tmp_path: Path) -> None:
    from neuroverse import Project

    (tmp_path / "svc.py").write_text(
        "import html, os, shlex\n"
        "def sql_bad(cur):\n"
        "    q = request.args.get('q')\n"
        "    cur.execute(q)\n"
        "def shell_adv():\n"
        "    c = os.getenv('CMD')\n"
        "    s = shlex.quote(c)\n"
        "    os.system(s)\n"
        "def html_adv():\n"
        "    n = input()\n"
        "    e = html.escape(n)\n"
        "    render_template_string(e)\n"
        "def clean_add(a, b):\n"
        "    return a + b\n"
        "def clean_const(cur):\n"
        "    cur.execute('SELECT 1')\n",
        encoding="utf-8",
    )
    findings = Project(tmp_path).analyze_taint()
    actual = {(f.scope, f.sink_context) for f in findings}  # type: ignore[attr-defined]
    expected = {("sql_bad", "sql"), ("shell_adv", "shell"), ("html_adv", "html")}
    negatives = {("clean_add", "sql"), ("clean_const", "sql")}
    tp = len(actual & expected)
    fn = len(expected - actual)
    fp = len(actual & negatives)
    tn = len(negatives - actual)
    assert (tp, fp, tn, fn) == (3, 0, 2, 0)
