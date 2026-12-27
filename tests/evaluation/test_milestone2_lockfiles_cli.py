"""End-to-end tests for lockfile parsing, OpenAPI route matching, and new 2.2 CLI commands."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from neuroverse import Project
from neuroverse.analyzers.lockfiles import (
    parse_cargo_lock,
    parse_composer_lock,
    parse_gemfile_lock,
    parse_go_sum,
    parse_package_lock_json,
    parse_package_resolved,
    parse_packages_lock_json,
    parse_python_toml_lock,
    to_dependency_decls,
)
from neuroverse.cli.app import app
from neuroverse.models.dependencies import DependencyEcosystem

runner = CliRunner()


def test_all_nine_lockfile_parsers_and_malformed_safety() -> None:
    go = parse_go_sum(
        "github.com/pkg/errors v0.9.1 h1:abc=\ngithub.com/pkg/errors v0.9.1/go.mod h1:def=\n",
        "go.sum",
    )
    assert [(p.name, p.version) for p in go.packages] == [("github.com/pkg/errors", "v0.9.1")]

    cargo = parse_cargo_lock('[[package]]\nname = "serde"\nversion = "1.0.200"\n', "Cargo.lock")
    assert [(p.name, p.version) for p in cargo.packages] == [("serde", "1.0.200")]
    assert parse_cargo_lock("[bad", "Cargo.lock").warnings

    comp = parse_composer_lock(
        json.dumps(
            {
                "packages": [{"name": "monolog/monolog", "version": "3.6.0"}],
                "packages-dev": [{"name": "phpunit/phpunit", "version": "10.5.0"}],
            }
        ),
        "composer.lock",
    )
    assert {p.name for p in comp.packages} == {"monolog/monolog", "phpunit/phpunit"}
    assert parse_composer_lock("{bad", "composer.lock").warnings

    gem = parse_gemfile_lock(
        "GEM\n  specs:\n    rack (3.0.10)\n    sinatra (4.0.0)\n", "Gemfile.lock"
    )
    assert [(p.name, p.version) for p in gem.packages] == [("rack", "3.0.10"), ("sinatra", "4.0.0")]

    nuget = parse_packages_lock_json(
        json.dumps({"dependencies": {"net8.0": {"Serilog": {"resolved": "3.1.1"}}}}),
        "packages.lock.json",
    )
    assert [(p.name, p.version) for p in nuget.packages] == [("Serilog", "3.1.1")]
    assert parse_packages_lock_json("{bad", "packages.lock.json").warnings

    swift = parse_package_resolved(
        json.dumps(
            {"version": 2, "pins": [{"identity": "swift-log", "state": {"version": "1.5.4"}}]}
        ),
        "Package.resolved",
    )
    assert [(p.name, p.version) for p in swift.packages] == [("swift-log", "1.5.4")]
    assert parse_package_resolved("{bad", "Package.resolved").warnings

    npm = parse_package_lock_json(
        json.dumps(
            {
                "lockfileVersion": 3,
                "packages": {
                    "": {"version": "1.0.0"},
                    "node_modules/lodash": {"version": "4.17.21"},
                    "node_modules/vitest": {"version": "1.6.0", "dev": True},
                },
            }
        ),
        "package-lock.json",
    )
    assert {p.name: p.version for p in npm.packages} == {"lodash": "4.17.21", "vitest": "1.6.0"}
    assert parse_package_lock_json("{bad", "package-lock.json").warnings

    poetry = parse_python_toml_lock(
        '[[package]]\nname = "pydantic"\nversion = "2.7.0"\n', "poetry.lock"
    )
    uv = parse_python_toml_lock('[[package]]\nname = "typer"\nversion = "0.12.0"\n', "uv.lock")
    assert [(p.name, p.version) for p in poetry.packages] == [("pydantic", "2.7.0")]
    assert [(p.name, p.version) for p in uv.packages] == [("typer", "0.12.0")]

    decls = to_dependency_decls(poetry.packages)
    assert decls[0].ecosystem is DependencyEcosystem.PYTHON
    assert decls[0].version_spec == "==2.7.0"


def test_project_lockfiles_and_openapi_route_matching_and_cli(tmp_path: Path) -> None:
    (tmp_path / "Cargo.lock").write_text(
        '[[package]]\nname = "tokio"\nversion = "1.38.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "go.sum").write_text(
        "github.com/gin-gonic/gin v1.9.1 h1:xyz=\n",
        encoding="utf-8",
    )
    (tmp_path / "api.py").write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        '@app.get("/api/users/{id}")\n'
        "def get_user(id: int):\n"
        "    return {}\n",
        encoding="utf-8",
    )
    (tmp_path / "openapi.json").write_text(
        json.dumps(
            {
                "openapi": "3.0.3",
                "paths": {
                    "/api/users/{user_id}": {"get": {}, "delete": {}},
                    "/api/missing": {"post": {}},
                },
            }
        ),
        encoding="utf-8",
    )
    cov = tmp_path / "coverage.json"
    cov.write_text(
        json.dumps({"files": {"api.py": {"executed_lines": [1, 2, 3], "missing_lines": [5]}}}),
        encoding="utf-8",
    )

    proj = Project(tmp_path)
    locks = proj.lockfiles()
    assert {p.name for p in locks} == {"tokio", "github.com/gin-gonic/gin"}  # type: ignore[attr-defined]

    matches = proj.match_api_specs()
    statuses = {(m.method, m.path): m.status for m in matches}  # type: ignore[attr-defined]
    assert statuses == {
        ("GET", "/api/users/{}"): "confirmed",
        ("DELETE", "/api/users/{}"): "method_mismatch",
        ("POST", "/api/missing"): "unresolved",
    }

    # CLI smoke tests
    r_specs = runner.invoke(app, ["api-specs", str(tmp_path), "--json"])
    assert r_specs.exit_code == 0, r_specs.output
    data = json.loads(r_specs.output)
    assert len(data["openapi_matches"]) == 3

    r_cov = runner.invoke(app, ["coverage", "--report", str(cov), "--json"])
    assert r_cov.exit_code == 0, r_cov.output
    cdata = json.loads(r_cov.output)
    assert cdata["total_covered_lines"] == 3
    assert cdata["total_uncovered_lines"] == 1
