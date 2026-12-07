import json

from typer.testing import CliRunner

from helpers import EXAMPLES, make_repo, tree_state
from neuroverse import SCHEMA_VERSION, __version__
from neuroverse.cli import app

runner = CliRunner()
FLASK = str(EXAMPLES / "flask_react_app")
PROBLEM = str(EXAMPLES / "problem_repo")


def test_help_lists_all_implemented_commands():
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for command in (
        "scan",
        "graph",
        "routes",
        "health",
        "validate",
        "schema",
        "version",
        "diagnose",
        "test",
        "report",
        "watch",
        "launch",
    ):
        assert command in result.output


def test_no_arguments_shows_help():
    result = runner.invoke(app, [])
    assert "Usage" in result.output


def test_version_command():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert f"{__version__} (schema {SCHEMA_VERSION})" in result.output


def test_scan_prints_summary():
    result = runner.invoke(app, ["scan", FLASK])
    assert result.exit_code == 0, result.output
    assert "flask_react_app" in result.output
    assert "Flask" in result.output and "React" in result.output
    assert "unknown" in result.output


def test_scan_json_is_pure_valid_json_on_stdout():
    result = runner.invoke(app, ["scan", FLASK, "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["schema_version"] == SCHEMA_VERSION
    assert data["repository"]["name"] == "flask_react_app"
    assert data["health"]["status"] == "unknown"


def test_scan_writes_output_files_and_they_validate(tmp_path):
    scan_file, graph_file = tmp_path / "out" / "scan.json", tmp_path / "graph.json"
    result = runner.invoke(
        app, ["scan", FLASK, "-o", str(scan_file), "--graph-output", str(graph_file)]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(scan_file.read_text())["files"]
    assert "files" not in json.loads(graph_file.read_text())
    for target in (scan_file, graph_file):
        checked = runner.invoke(app, ["validate", str(target)])
        assert checked.exit_code == 0 and "OK" in checked.output


def test_graph_command_stdout_and_file(tmp_path):
    result = runner.invoke(app, ["graph", FLASK])
    assert result.exit_code == 0
    doc = json.loads(result.stdout)
    assert doc["graph"]["nodes"] and doc["graph"]["edges"]
    assert all(e["evidence"] for e in doc["graph"]["edges"])
    out = tmp_path / "g.json"
    assert runner.invoke(app, ["graph", FLASK, "-o", str(out)]).exit_code == 0
    assert json.loads(out.read_text())["graph"] == doc["graph"]


def test_health_command_is_honest_about_unknown():
    result = runner.invoke(app, ["health", FLASK])
    assert result.exit_code == 0
    assert "unknown" in result.output and "not_tested" in result.output
    as_json = json.loads(runner.invoke(app, ["health", FLASK, "--json"]).stdout)
    assert as_json["status"] == "unknown" and as_json["score"] is None
    assert "healthy" not in {d["status"] for d in as_json["dimensions"]}


def test_exclude_and_no_gitignore_options(tmp_path):
    make_repo(
        tmp_path,
        {
            ".gitignore": "ignored_output/\n*.log\n",
            "app.py": "x = 1\n",
            "ignored_output/report.txt": "ignored\n",
            "frontend/app.js": "export const x = 1;\n",
            ".env": "SECRET=notarealtoken\n",
        },
    )
    default_scan = json.loads(runner.invoke(app, ["scan", str(tmp_path), "--json"]).stdout)
    assert not any(f["path"] == "ignored_output/report.txt" for f in default_scan["files"])
    assert default_scan["stats"]["ignored_entries"] >= 1

    excluded = json.loads(
        runner.invoke(app, ["scan", str(tmp_path), "--json", "-x", "frontend/"]).stdout
    )
    assert not any(f["path"].startswith("frontend/") for f in excluded["files"])

    with_ignored = json.loads(
        runner.invoke(app, ["scan", str(tmp_path), "--json", "--no-gitignore"]).stdout
    )
    assert any(f["path"] == "ignored_output/report.txt" for f in with_ignored["files"])
    # Mandatory sensitive-file protection stays active even with --no-gitignore.
    env_entry = next(f for f in with_ignored["files"] if f["path"] == ".env")
    assert env_entry["sensitive"] is True
    assert env_entry["skipped_reason"] == "sensitive-file"


def test_disable_analyzer_option():
    data = json.loads(
        runner.invoke(app, ["scan", FLASK, "--json", "--disable-analyzer", "manifests"]).stdout
    )
    assert data["dependencies"] == []


def test_problem_repo_scan_succeeds_and_shows_warnings():
    result = runner.invoke(app, ["scan", PROBLEM])
    assert result.exit_code == 0
    assert "python-parse-error" in result.output
    assert "notarealtoken" not in result.output


def test_missing_path_fails_cleanly(tmp_path):
    result = runner.invoke(app, ["scan", str(tmp_path / "nope")])
    assert result.exit_code == 1
    assert "does not exist" in result.output and "Traceback" not in result.output


def test_unknown_analyzer_fails_cleanly():
    result = runner.invoke(app, ["scan", FLASK, "--disable-analyzer", "bogus"])
    assert result.exit_code == 1 and "Unknown analyzer" in result.output


def test_validate_rejects_corrupt_and_wrong_version(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{nope")
    assert runner.invoke(app, ["validate", str(bad)]).exit_code == 1
    good = json.loads(runner.invoke(app, ["graph", FLASK]).stdout)
    good["schema_version"] = "99.0"
    bad.write_text(json.dumps(good))
    result = runner.invoke(app, ["validate", str(bad)])
    assert result.exit_code == 1 and "major version" in result.output
    good["schema_version"] = SCHEMA_VERSION
    good["graph"]["edges"][0]["target"] = "does-not-exist"
    bad.write_text(json.dumps(good))
    result = runner.invoke(app, ["validate", str(bad)])
    assert result.exit_code == 1 and "unknown target" in result.output


def test_schema_command():
    ok = runner.invoke(app, ["schema", "graph-document"])
    assert ok.exit_code == 0 and isinstance(json.loads(ok.stdout), dict)
    assert runner.invoke(app, ["schema", "nope"]).exit_code == 1


def test_cli_never_modifies_the_scanned_repository(tmp_path):
    make_repo(tmp_path, {"a.py": "import os\n", "requirements.txt": "flask\n", ".env": "X=1"})
    before = tree_state(tmp_path)
    for args in (["scan", str(tmp_path)], ["graph", str(tmp_path)], ["health", str(tmp_path)]):
        assert runner.invoke(app, args).exit_code == 0
    assert tree_state(tmp_path) == before


def test_output_inside_repo_prints_a_note(tmp_path):
    make_repo(tmp_path / "repo", {"a.py": ""})
    out = tmp_path / "repo" / "scan.json"
    result = runner.invoke(app, ["scan", str(tmp_path / "repo"), "-o", str(out)])
    assert result.exit_code == 0 and "inside the scanned repository" in result.output


API = str(EXAMPLES / "api_fullstack")


def test_routes_command_tables():
    result = runner.invoke(app, ["routes", API])
    assert result.exit_code == 0, result.output
    for expected in ("Backend routes (11)", "Frontend API calls (10)", "method_mismatch",
                     "confirmed", "heuristic", "unmatched-api-call"):  # fmt: skip
        assert expected in result.output


def test_routes_command_json_is_pure_and_complete():
    result = runner.invoke(app, ["routes", API, "--json"])
    assert result.exit_code == 0
    data = json.loads(result.stdout)
    assert len(data["api"]["routes"]) == 11 and data["api"]["matches"]
    assert all(f["evidence"] for f in data["findings"])


def test_scan_summary_mentions_routes_and_findings():
    result = runner.invoke(app, ["scan", API])
    assert "Routes / API calls" in result.output and "Findings" in result.output


def test_graph_export_contains_route_nodes():
    doc = json.loads(runner.invoke(app, ["graph", API]).stdout)
    assert {n["kind"] for n in doc["graph"]["nodes"]} >= {"route", "module", "file"}
    assert {e["kind"] for e in doc["graph"]["edges"]} >= {"defines_route", "calls_api"}
