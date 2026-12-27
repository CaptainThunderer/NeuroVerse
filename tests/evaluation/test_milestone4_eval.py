"""Ground-truth evaluation & integration tests for Milestone 4 (dataflow, taint, runtime traces)."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from neuroverse import Project
from neuroverse.cli.app import app
from neuroverse.intelligence.dataflow import MAX_FLOWS_PER_FUNCTION, analyze_python_dataflow
from neuroverse.intelligence.runtime_trace import import_runtime_trace
from neuroverse.intelligence.taint import analyze_python_taint

runner = CliRunner()


def test_python_dataflow_assignment_chain_reassignment_and_branch() -> None:
    src = (
        "def process(user_input):\n"
        "    raw = user_input\n"
        "    normalized = raw.strip()\n"
        "    result = normalized.lower()\n"
        "    if result:\n"
        "        result = sanitize(result)\n"
        "    return result\n"
    )
    flows = analyze_python_dataflow("proc.py", src)
    assert len(flows) == 1
    steps = flows[0].steps
    targets = {s.target for s in steps}
    assert {"user_input#1", "raw#1", "normalized#1", "result#1", "result#2"}.issubset(targets)
    reassign = next(s for s in steps if s.target == "result#2")
    assert reassign.kind == "reassign"
    assert reassign.conditional is True
    assert reassign.source == "sanitize(...)"
    ret = next(s for s in steps if s.kind == "return")
    assert ret.source == "result#2"


def test_python_dataflow_bounds_large_function() -> None:
    lines = ["def big(x):"] + [f"    v{i} = x" for i in range(MAX_FLOWS_PER_FUNCTION + 50)]
    flows = analyze_python_dataflow("big.py", "\n".join(lines))
    assert len(flows) == 1
    assert flows[0].truncated is True
    assert len(flows[0].steps) == MAX_FLOWS_PER_FUNCTION


def test_taint_context_sensitive_sanitizers_and_negatives() -> None:
    src = (
        "import html, os, shlex\n"
        "def unsafe_sql(cursor):\n"
        "    q = request.args.get('q')\n"
        "    cleaned = html.escape(q)\n"
        "    cursor.execute(cleaned)\n"
        "def safe_html():\n"
        "    name = request.args.get('name')\n"
        "    escaped = html.escape(name)\n"
        "    render_template_string(escaped)\n"
        "def safe_shell():\n"
        "    arg = os.getenv('ARG')\n"
        "    quoted = shlex.quote(arg)\n"
        "    os.system(quoted)\n"
        "def strip_retains_taint():\n"
        "    cmd = input()\n"
        "    stripped = cmd.strip()\n"
        "    os.system(stripped)\n"
        "def clean_fn(a):\n"
        "    x = a + 1\n"
        "    return x\n"
    )
    findings = analyze_python_taint("views.py", src)
    by_scope = {(f.scope, f.sink_context): f for f in findings}

    # html.escape does NOT clear SQL taint (context mismatch)
    assert ("unsafe_sql", "sql") in by_scope
    # html.escape is advisory-only for HTML (cannot verify text vs JS/CSS/URL context)
    assert ("safe_html", "html") in by_scope
    assert by_scope[("safe_html", "html")].confidence == "low"
    assert any("JS/CSS/URL" in n for n in by_scope[("safe_html", "html")].advisory_notes)
    # shlex.quote is POSIX-only -> MUST retain shell finding at low confidence with advisory note
    assert ("safe_shell", "shell") in by_scope
    assert by_scope[("safe_shell", "shell")].confidence == "low"
    assert any("POSIX" in n for n in by_scope[("safe_shell", "shell")].advisory_notes)
    # .strip() retains shell taint
    assert ("strip_retains_taint", "shell") in by_scope
    # clean_fn produces zero findings
    assert not any(f.scope == "clean_fn" for f in findings)


def test_basename_advisory_and_windows_trace_paths_and_dataflow_cli(tmp_path: Path) -> None:
    # os.path.basename must NOT unconditionally clear path taint
    src = (
        "import os\n"
        "def open_file():\n"
        "    name = request.args.get('f')\n"
        "    base = os.path.basename(name)\n"
        "    open(base)\n"
    )
    taints = analyze_python_taint("files.py", src)
    assert len(taints) == 1
    assert taints[0].sink_context == "path"
    assert taints[0].confidence == "low"
    assert any("containment" in n for n in taints[0].advisory_notes)

    # Windows UNC, drive-qualified, and backslash traversal paths must be rejected
    trace_file = tmp_path / "win_trace.jsonl"
    bad_paths = [
        r"\\server\share\a.py",
        "//server/share/a.py",
        r"C:\secret\a.py",
        r"..\escape.py",
    ]
    rows = [
        json.dumps({"trace_id": "t", "event_id": f"e{i}", "event_type": "call", "file_path": p})
        for i, p in enumerate(bad_paths)
    ]
    trace_file.write_text("\n".join(rows) + "\n", encoding="utf-8")
    rep = import_runtime_trace(trace_file)
    assert rep.rejected_events == 4
    assert len(rep.events) == 0
    assert rep.validation_status == "partial"

    # CLI: neuroverse dataflow --json
    (tmp_path / "demo.py").write_text("def add(a):\n    b = a\n    return b\n", encoding="utf-8")
    r_df = runner.invoke(app, ["dataflow", str(tmp_path), "--json"])
    assert r_df.exit_code == 0, r_df.output
    data = json.loads(r_df.output)
    assert len(data["flows"]) == 1
    assert data["flows"][0]["scope"] == "add"


def test_runtime_trace_validation_stale_and_traversal_rejection(tmp_path: Path) -> None:
    trace_file = tmp_path / "trace.jsonl"
    rows = [
        json.dumps(
            {
                "trace_id": "t1",
                "event_id": "e1",
                "event_type": "call",
                "source_revision": "old-sha",
                "file_path": "src/app.py",
                "function": "main",
                "line": 10,
                "callee": "run",
            }
        ),
        json.dumps(
            {
                "trace_id": "t1",
                "event_id": "e2",
                "event_type": "call",
                "file_path": "../secret.py",
            }
        ),
        json.dumps(
            {
                "trace_id": "t1",
                "event_id": "e3",
                "event_type": "custom_unknown",
                "file_path": "src/app.py",
            }
        ),
        json.dumps(
            {
                "schema_version": "9.9",
                "trace_id": "t1",
                "event_id": "e4",
                "event_type": "call",
            }
        ),
        "{not-valid-json",
    ]
    trace_file.write_text("\n".join(rows) + "\n", encoding="utf-8")

    rep = import_runtime_trace(trace_file, expected_revision="new-sha")
    assert len(rep.events) == 2
    assert rep.malformed_lines == 1
    assert rep.rejected_events == 2  # traversal + unsupported schema version
    assert rep.unknown_event_types == ("custom_unknown",)
    assert rep.stale is True

    # CLI integration tests
    r_trace = runner.invoke(
        app, ["trace", "--file", str(trace_file), "--expected-rev", "new-sha", "--json"]
    )
    assert r_trace.exit_code == 0, r_trace.output
    tdata = json.loads(r_trace.output)
    assert tdata["stale"] is True
    assert len(tdata["events"]) == 2


def test_project_api_and_cli_taint_integration(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text(
        "def run(cur):\n    q = input()\n    cur.execute(q)\n",
        encoding="utf-8",
    )
    proj = Project(tmp_path)
    flows = proj.analyze_dataflow()
    assert len(flows) == 1
    taints = proj.analyze_taint()
    assert len(taints) == 1

    r_cli = runner.invoke(app, ["taint", str(tmp_path), "--json"])
    assert r_cli.exit_code == 0, r_cli.output
    payload = json.loads(r_cli.output)
    assert len(payload["findings"]) == 1
    assert payload["findings"][0]["sink_context"] == "sql"
