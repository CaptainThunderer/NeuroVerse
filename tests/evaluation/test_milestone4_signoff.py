"""Milestone 4 final sign-off tests (trace repository/content identity + taint confusion matrix)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from neuroverse import Project
from neuroverse.intelligence.runtime_trace import import_runtime_trace
from neuroverse.intelligence.taint import analyze_python_taint


def test_trace_rejects_wrong_repo_changed_content_and_missing_file(tmp_path: Path) -> None:
    app_file = tmp_path / "app.py"
    app_file.write_text("def run():\n    return 1\n", encoding="utf-8")
    wrong_sha = hashlib.sha256(b"different content").hexdigest()

    # 1. Wrong repository_id -> incompatible
    t_repo = tmp_path / "wrong_repo.jsonl"
    t_repo.write_text(
        json.dumps(
            {
                "trace_id": "t1",
                "event_id": "e1",
                "event_type": "call",
                "repository_id": "other-repo",
                "file_path": "app.py",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    r_repo = import_runtime_trace(t_repo, expected_repository="my-repo", repo_root=tmp_path)
    assert r_repo.incompatible is True
    assert r_repo.validation_status == "incompatible"

    # 2. Matching revision string BUT changed file content -> stale
    t_sha = tmp_path / "changed_content.jsonl"
    t_sha.write_text(
        json.dumps(
            {
                "trace_id": "t2",
                "event_id": "e1",
                "event_type": "call",
                "source_revision": "abc123",
                "file_path": "app.py",
                "file_sha256": wrong_sha,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    r_sha = import_runtime_trace(t_sha, expected_revision="abc123", repo_root=tmp_path)
    assert r_sha.stale is True
    assert r_sha.validation_status == "stale"

    # 3. Missing file -> partial + listed in missing_files
    t_miss = tmp_path / "missing_file.jsonl"
    t_miss.write_text(
        json.dumps(
            {
                "trace_id": "t3",
                "event_id": "e1",
                "event_type": "call",
                "file_path": "gone.py",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    r_miss = Project(tmp_path).import_runtime_trace(t_miss)
    assert getattr(r_miss, "missing_files") == ("gone.py",)  # noqa: B009
    assert getattr(r_miss, "validation_status") == "partial"  # noqa: B009


def test_taint_ground_truth_confusion_matrix() -> None:
    src = (
        "import html, os\n"
        "def tp_sql(c):\n"
        "    x = input()\n"
        "    c.execute(x)\n"
        "def tp_shell():\n"
        "    y = os.getenv('CMD')\n"
        "    os.system(y)\n"
        "def adv_html_escaped():\n"
        "    z = request.args.get('n')\n"
        "    e = html.escape(z)\n"
        "    render_template_string(e)\n"
        "def tn_pure(a):\n"
        "    return a * 2\n"
    )
    actual = {(f.scope, f.sink_context) for f in analyze_python_taint("eval.py", src)}
    expected = {("tp_sql", "sql"), ("tp_shell", "shell"), ("adv_html_escaped", "html")}
    tp = len(actual & expected)
    fp = len(actual - expected)
    fn = len(expected - actual)
    assert tp == 3
    assert fp == 0
    assert fn == 0


def test_trace_validates_line_and_column_bounds_and_empty_file(tmp_path: Path) -> None:
    (tmp_path / "ok.py").write_text("a = 1\n", encoding="utf-8")
    (tmp_path / "empty.py").write_text("", encoding="utf-8")
    tf = tmp_path / "locs.jsonl"
    rows = [
        {
            "trace_id": "t",
            "event_id": "ok",
            "event_type": "call",
            "file_path": "ok.py",
            "line": 1,
            "column": 5,
        },
        {
            "trace_id": "t",
            "event_id": "eof",
            "event_type": "call",
            "file_path": "ok.py",
            "line": 99,
        },
        {
            "trace_id": "t",
            "event_id": "col",
            "event_type": "call",
            "file_path": "ok.py",
            "line": 1,
            "column": 99,
        },
        {
            "trace_id": "t",
            "event_id": "emp",
            "event_type": "call",
            "file_path": "empty.py",
            "line": 1,
        },
    ]
    tf.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    rep = import_runtime_trace(tf, repo_root=tmp_path)
    assert rep.invalid_locations == 3
    assert rep.validation_status == "partial"
