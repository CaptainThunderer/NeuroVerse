"""Milestone 5 final integration & accuracy audit tests (kwargs, call-site isolation, matrices)."""

from __future__ import annotations

from neuroverse.intelligence.interprocedural import analyze_interprocedural


def test_keyword_args_and_call_site_isolation_and_convergence() -> None:
    files = {
        "mod.py": (
            "def ident(v):\n"
            "    return v\n\n"
            "def run_sql(cur, q):\n"
            "    cur.execute(q)\n\n"
            "def caller_bad(cur):\n"
            "    raw = input()\n"
            "    t = ident(raw)\n"
            "    run_sql(q=t, cur=cur)\n\n"
            "def caller_clean(cur):\n"
            "    safe = ident('SELECT 1')\n"
            "    run_sql(q=safe, cur=cur)\n\n"
            "def direct_rec(x):\n"
            "    return direct_rec(x)\n"
        )
    }
    rep = analyze_interprocedural(files)
    assert rep.fixed_point_converged is True
    assert rep.truncated is False
    assert "mod.py:direct_rec" in rep.recursive_functions

    # Only caller_bad must emit a taint finding; caller_clean must NOT be polluted
    taint_callers = {(f.caller_id, f.callee_id, f.sink_context) for f in rep.taint_findings}
    assert taint_callers == {("mod.py:caller_bad", "mod.py:run_sql", "sql")}


def test_interprocedural_call_resolution_confusion_matrix() -> None:
    files = {
        "real.py": "def helper(x):\n    return x\n",
        "decoy.py": "def helper(x):\n    return x\n",
        "main.py": (
            "from real import helper as h\n"
            "import ext\n\n"
            "def entry():\n"
            "    a = h(1)\n"
            "    b = ext.call(a)\n"
            "    return b\n"
        ),
    }
    rep = analyze_interprocedural(files)
    resolved_pairs = {
        (c.caller_id, c.target_id)
        for c in rep.call_resolutions
        if c.status == "resolved" and c.target_id is not None
    }
    # Explicit finite candidate universe: 1 positive + 3 negative
    universe = {
        ("main.py:entry", "real.py:helper"): True,
        ("main.py:entry", "decoy.py:helper"): False,  # same-named decoy
        ("main.py:entry", "ext:call"): False,  # unresolved external
        ("real.py:helper", "decoy.py:helper"): False,  # unrelated
    }
    tp = sum(1 for k, exp in universe.items() if exp and k in resolved_pairs)
    fn = sum(1 for k, exp in universe.items() if exp and k not in resolved_pairs)
    fp = sum(1 for k, exp in universe.items() if not exp and k in resolved_pairs)
    tn = sum(1 for k, exp in universe.items() if not exp and k not in resolved_pairs)
    assert (tp, fp, tn, fn) == (1, 0, 3, 0)
