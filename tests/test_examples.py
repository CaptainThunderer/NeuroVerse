from helpers import EXAMPLES, scan


def test_flask_react_example():
    r = scan(EXAMPLES / "flask_react_app")
    assert {f.name for f in r.frameworks} == {"Flask", "React", "Vite", "Vitest", "pytest"}
    assert "ignored_output/report.txt" not in {f.path for f in r.files}
    assert r.stats.ignored_entries >= 1
    assert {m.path for m in r.modules} >= {"backend/app.py", "backend/routes.py"}
    ids = {e.id for e in r.graph.edges}
    assert "imports:module:backend/routes.py->module:backend/services/users.py" in ids
    assert "imports_package:module:backend/services/users.py->ext:python:yaml" in ids
    assert "declares:file:frontend/package.json->dep:npm:react" in ids
    assert r.warnings == []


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
