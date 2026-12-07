import shutil

from helpers import EXAMPLES, scan


def test_flask_react_example(tmp_path):
    r = scan(EXAMPLES / "flask_react_app")
    assert {f.name for f in r.frameworks} == {"Flask", "React", "Vite", "Vitest", "pytest"}
    assert "ignored_output/report.txt" not in {f.path for f in r.files}
    assert {m.path for m in r.modules} >= {"backend/app.py", "backend/routes.py"}
    ids = {e.id for e in r.graph.edges}
    assert "imports:module:backend/routes.py->module:backend/services/users.py" in ids
    assert "imports_package:module:backend/services/users.py->ext:python:yaml" in ids
    assert "declares:file:frontend/package.json->dep:npm:react" in ids
    assert r.warnings == []

    # Hermetic .gitignore & ignored_entries verification on a temporary copy
    copy_dir = tmp_path / "flask_react_app"
    shutil.copytree(EXAMPLES / "flask_react_app", copy_dir, ignore=shutil.ignore_patterns("ignored_output"))
    (copy_dir / "ignored_output").mkdir(parents=True, exist_ok=True)
    (copy_dir / "ignored_output" / "report.txt").write_text("ignored\n", encoding="utf-8")
    (copy_dir / "debug.log").write_text("log line\n", encoding="utf-8")

    r_copy = scan(copy_dir)
    copy_paths = {f.path for f in r_copy.files}
    assert "ignored_output/report.txt" not in copy_paths
    assert "debug.log" not in copy_paths
    assert r_copy.stats.ignored_entries >= 2

    r_no_gi = scan(copy_dir, respect_gitignore=False)
    no_gi_paths = {f.path for f in r_no_gi.files}
    assert "ignored_output/report.txt" in no_gi_paths
    assert "debug.log" in no_gi_paths


def test_src_layout_example():
    r = scan(EXAMPLES / "src_layout_package")
    assert {m.path: m.is_entry_point for m in r.modules}["src/acme/__main__.py"]
    scopes = {(d.name, d.scope.value) for d in r.dependencies}
    assert {("httpx", "runtime"), ("typer", "optional"), ("pytest", "dev"), ("hatchling", "build")} <= scopes
    thing = next(m for m in r.modules if m.path == "src/acme/sub/thing.py")
    assert [i.resolution.value for i in thing.imports] == ["internal", "unresolved"]
    ids = {e.id for e in r.graph.edges}
    assert "imports:module:src/acme/core.py->module:src/acme/sub/thing.py" in ids
    assert "imports:module:tests/test_core.py->module:src/acme/core.py" in ids


def test_problem_repo_example_reports_issues_without_failing():
    r = scan(EXAMPLES / "problem_repo")
    codes = {(w.code, w.path) for w in r.warnings}
    assert ("python-parse-error", "app/broken.py") in codes
    assert ("unsupported-manifest", "setup.py") in codes
    assert ("unparsed-requirement", "requirements.txt") in codes
    assert "notarealtoken" not in r.model_dump_json()
    assert r.stats.python_parse_failures == 1
