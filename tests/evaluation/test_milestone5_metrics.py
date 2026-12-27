"""Milestone 5 final evaluation: 6 end-to-end confusion matrices, limits, and determinism."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from neuroverse import Project
from neuroverse.intelligence import interprocedural


def _score(
    universe: dict[object, bool], predicted: set[object]
) -> tuple[int, int, int, int, float, float, float]:
    tp = sum(1 for k, exp in universe.items() if exp and k in predicted)
    fn = sum(1 for k, exp in universe.items() if exp and k not in predicted)
    fp = sum(1 for k, exp in universe.items() if not exp and k in predicted)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in predicted)
    prec = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    rec = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    f1 = round(2 * prec * rec / (prec + rec), 4) if (prec + rec) else 0.0
    return tp, fp, tn, fn, prec, rec, f1


def test_six_end_to_end_interprocedural_confusion_matrices(tmp_path: Path) -> None:
    (tmp_path / "helpers.py").write_text(
        "def identity(v):\n    return v\n\ndef uncalled(z):\n    return z\n",
        encoding="utf-8",
    )
    (tmp_path / "decoy.py").write_text("def identity(v):\n    return 'decoy'\n", encoding="utf-8")
    (tmp_path / "sinks.py").write_text(
        "def exec_sql(cur, query):\n    cur.execute(query)\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "from helpers import identity as id_fn\n"
        "from sinks import exec_sql\n"
        "import ext_pkg\n\n"
        "def bad_caller(cur):\n"
        "    raw = input()\n"
        "    val = id_fn(raw)\n"
        "    ext_pkg.audit(val)\n"
        "    exec_sql(query=val, cur=cur)\n\n"
        "def clean_caller(cur):\n"
        "    const = id_fn('SELECT 1')\n"
        "    exec_sql(query=const, cur=cur)\n",
        encoding="utf-8",
    )

    proj = Project(tmp_path)
    rep = proj.analyze_interprocedural_dataflow()
    rep2 = proj.analyze_interprocedural_dataflow()
    assert rep == rep2  # Deterministic across repeated runs
    assert rep.fixed_point_converged is True  # type: ignore[attr-defined]
    assert rep.truncated is False  # type: ignore[attr-defined]

    # 1. Call-target resolution
    calls_pred = {
        (c.caller_id, c.target_id)
        for c in rep.call_resolutions  # type: ignore[attr-defined]
        if c.status == "resolved" and c.target_id is not None
    }
    calls_u: dict[object, bool] = {
        ("app.py:bad_caller", "helpers.py:identity"): True,
        ("app.py:bad_caller", "sinks.py:exec_sql"): True,
        ("app.py:bad_caller", "decoy.py:identity"): False,
        ("app.py:bad_caller", "ext_pkg:audit"): False,
        ("app.py:bad_caller", "helpers.py:uncalled"): False,
    }
    assert _score(calls_u, calls_pred)[:4] == (2, 0, 3, 0)

    # 2. Argument-to-parameter mapping
    arg_pred = {
        (e.caller_id, e.callee_id, e.source, e.target)
        for e in rep.dataflow_edges  # type: ignore[attr-defined]
        if e.kind == "arg_to_param"
    }
    arg_u: dict[object, bool] = {
        ("app.py:bad_caller", "helpers.py:identity", "raw", "helpers.py:identity:v"): True,
        ("app.py:bad_caller", "sinks.py:exec_sql", "val", "sinks.py:exec_sql:query"): True,
        ("app.py:bad_caller", "sinks.py:exec_sql", "cur", "sinks.py:exec_sql:cur"): True,
        ("app.py:bad_caller", "sinks.py:exec_sql", "val", "sinks.py:exec_sql:cur"): False,
        ("app.py:clean_caller", "sinks.py:exec_sql", "raw", "sinks.py:exec_sql:query"): False,
    }
    assert _score(arg_u, arg_pred)[:4] == (3, 0, 2, 0)

    # 3. Parameter-to-return propagation
    p2r_pred = {
        (s.function_id, s.param_to_return)
        for s in rep.summaries  # type: ignore[attr-defined]
        if s.param_to_return
    }
    p2r_u: dict[object, bool] = {
        ("helpers.py:identity", (0,)): True,
        ("helpers.py:uncalled", (0,)): True,
        ("sinks.py:exec_sql", (0,)): False,
        ("decoy.py:identity", (0,)): False,
    }
    assert _score(p2r_u, p2r_pred)[:4] == (2, 0, 2, 0)

    # 4. Return-to-caller propagation
    r2c_pred = {
        (e.caller_id, e.callee_id, e.target)
        for e in rep.dataflow_edges  # type: ignore[attr-defined]
        if e.kind == "return_to_caller"
    }
    r2c_u: dict[object, bool] = {
        ("app.py:bad_caller", "helpers.py:identity", "val"): True,
        ("app.py:clean_caller", "helpers.py:identity", "const"): True,
        ("app.py:bad_caller", "decoy.py:identity", "val"): False,
        ("app.py:bad_caller", "sinks.py:exec_sql", "val"): False,
    }
    assert _score(r2c_u, r2c_pred)[:4] == (2, 0, 2, 0)

    # 5. Complete interprocedural taint source-to-sink paths (via Project API)
    taint_pred = {
        (f.caller_id, f.callee_id, f.sink_context)
        for f in proj.analyze_interprocedural_taint()  # type: ignore[attr-defined]
    }
    taint_u: dict[object, bool] = {
        ("app.py:bad_caller", "sinks.py:exec_sql", "sql"): True,
        ("app.py:clean_caller", "sinks.py:exec_sql", "sql"): False,
        ("app.py:bad_caller", "helpers.py:identity", "sql"): False,
    }
    assert _score(taint_u, taint_pred)[:4] == (1, 0, 2, 0)


def test_fixed_point_non_convergence_and_finding_truncation() -> None:
    chain_files = {
        "c.py": (
            "def f1():\n    return input()\n"
            "def f2():\n    return f1()\n"
            "def f3():\n    return f2()\n"
            "def f4():\n    return f3()\n"
        )
    }
    with patch.object(interprocedural, "MAX_FIXED_POINT_ROUNDS", 1):
        rep = interprocedural.analyze_interprocedural(chain_files)
        assert rep.fixed_point_converged is False

    many_files = {
        "m.py": (
            "def s(cur, q):\n    cur.execute(q)\n"
            "def c1(cur):\n    x = input()\n    s(cur, x)\n"
            "def c2(cur):\n    y = input()\n    s(cur, y)\n"
        )
    }
    with patch.object(interprocedural, "MAX_INTERPROC_FINDINGS", 1):
        rep2 = interprocedural.analyze_interprocedural(many_files)
        assert rep2.truncated is True
        assert len(rep2.taint_findings) == 1
