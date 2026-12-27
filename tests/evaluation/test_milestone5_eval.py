"""Ground-truth evaluation & integration tests for Milestone 5 (interprocedural flow & taint)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from neuroverse import Project
from neuroverse.cli.app import app
from neuroverse.intelligence.interprocedural import analyze_interprocedural

runner = CliRunner()


def test_cross_function_source_transform_sink_and_recursion() -> None:
    files = {
        "app.py": (
            "def source():\n"
            "    return input()\n\n"
            "def transform(value):\n"
            "    return value.strip()\n\n"
            "def sink(cur, q):\n"
            "    cur.execute(q)\n\n"
            "def process(cur):\n"
            "    raw = source()\n"
            "    clean = transform(raw)\n"
            "    sink(cur, clean)\n\n"
            "def rec_a(x):\n"
            "    return rec_b(x)\n\n"
            "def rec_b(x):\n"
            "    return rec_a(x)\n"
        )
    }
    rep = analyze_interprocedural(files)
    sums = {s.function_id: s for s in rep.summaries}

    assert sums["app.py:source"].return_sources == ("stdin",)
    assert sums["app.py:transform"].param_to_return == (0,)
    assert sums["app.py:sink"].param_to_sinks[0][:2] == (1, "sql")
    assert set(rep.recursive_functions) == {"app.py:rec_a", "app.py:rec_b"}
    assert len(rep.taint_findings) == 1
    assert rep.taint_findings[0].source_rule == "stdin"
    assert rep.taint_findings[0].sink_context == "sql"
    assert rep.taint_findings[0].chain == ("app.py:process", "app.py:sink")


def test_cross_module_alias_collision_and_unresolved_external() -> None:
    files = {
        "sources.py": "def read_val():\n    return input()\n",
        "decoy.py": "def read_val():\n    return 'safe'\n",
        "sinks.py": "def run_sql(cur, q):\n    cur.execute(q)\n",
        "main.py": (
            "from sources import read_val as rv\n"
            "from sinks import run_sql\n"
            "import external_lib\n\n"
            "def handler(cur):\n"
            "    v = rv()\n"
            "    external_lib.log(v)\n"
            "    run_sql(cur, v)\n"
        ),
    }
    rep = analyze_interprocedural(files)
    calls = {(c.caller_id, c.callee_expr): (c.status, c.target_id) for c in rep.call_resolutions}
    assert calls[("main.py:handler", "rv")] == ("resolved", "sources.py:read_val")
    assert calls[("main.py:handler", "run_sql")] == ("resolved", "sinks.py:run_sql")
    assert calls[("main.py:handler", "external_lib.log")][0] == "unresolved"
    assert len(rep.taint_findings) == 1
    assert rep.taint_findings[0].callee_id == "sinks.py:run_sql"


def test_advisory_sanitizer_in_helper_retains_low_confidence_finding() -> None:
    files = {
        "mod.py": (
            "import html\n"
            "def escape_it(v):\n"
            "    return html.escape(v)\n\n"
            "def render(x):\n"
            "    render_template_string(x)\n\n"
            "def view():\n"
            "    raw = input()\n"
            "    esc = escape_it(raw)\n"
            "    render(esc)\n"
        )
    }
    rep = analyze_interprocedural(files)
    assert len(rep.taint_findings) == 1
    assert rep.taint_findings[0].sink_context == "html"
    assert rep.taint_findings[0].confidence == "low"
    assert any("JS/CSS/URL" in n for n in rep.taint_findings[0].advisory_notes)


def test_project_api_and_cli_interproc(tmp_path: Path) -> None:
    (tmp_path / "src_mod.py").write_text("def get_v():\n    return input()\n", encoding="utf-8")
    (tmp_path / "use_mod.py").write_text(
        "from src_mod import get_v\n\ndef run(cur):\n    x = get_v()\n    cur.execute(x)\n",
        encoding="utf-8",
    )
    proj = Project(tmp_path)
    df = proj.analyze_interprocedural_dataflow()
    assert len(df.summaries) == 2  # type: ignore[attr-defined]
    r_cli = runner.invoke(app, ["interproc", str(tmp_path), "--json"])
    assert r_cli.exit_code == 0, r_cli.output
    data = json.loads(r_cli.output)
    assert len(data["summaries"]) == 2
