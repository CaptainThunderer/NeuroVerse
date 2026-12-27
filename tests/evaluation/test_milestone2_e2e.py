"""End-to-end integration tests for NEUROVERSE 2.2.0 Milestone 2."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from neuroverse import Project
from neuroverse.models.common import EvidenceKind, Provenance
from neuroverse.models.dependencies import DependencyEcosystem
from neuroverse.models.graph import EdgeKind, NodeKind


def test_extended_manifests_integrated_into_real_scan_and_graph(tmp_path: Path) -> None:
    fixtures = {
        "go.mod": "module example.com/svc\n\nrequire (\n\tgithub.com/gin-gonic/gin v1.9.1\n)\n",
        "Cargo.toml": '[dependencies]\nserde = "1.0"\n',
        "pom.xml": (
            "<project><dependencies><dependency><groupId>org.slf4j</groupId>"
            "<artifactId>slf4j-api</artifactId><version>2.0.0</version></dependency></dependencies></project>"
        ),
        "composer.json": '{"require":{"monolog/monolog":"^3.0"}}',
        "Gemfile": "gem 'rack', '~> 3.0'\n",
        "App.csproj": '<Project><ItemGroup><PackageReference Include="Serilog" Version="3.1.0" /></ItemGroup></Project>',
        "Package.swift": '.package(url: "https://github.com/apple/swift-log.git", from: "1.5.0")',
    }
    for rel, content in fixtures.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    res = Project(tmp_path).scan()
    deps_by_name = {d.name: d.ecosystem for d in res.dependencies}
    assert deps_by_name["github.com/gin-gonic/gin"] is DependencyEcosystem.GO
    assert deps_by_name["serde"] is DependencyEcosystem.RUST
    assert deps_by_name["org.slf4j:slf4j-api"] is DependencyEcosystem.JVM
    assert deps_by_name["monolog/monolog"] is DependencyEcosystem.PHP
    assert deps_by_name["rack"] is DependencyEcosystem.RUBY
    assert deps_by_name["Serilog"] is DependencyEcosystem.DOTNET
    assert deps_by_name["swift-log"] is DependencyEcosystem.SWIFT

    dep_nodes = {n.label for n in res.graph.nodes if n.kind is NodeKind.DEPENDENCY}
    for expected in (
        "github.com/gin-gonic/gin",
        "serde",
        "org.slf4j:slf4j-api",
        "monolog/monolog",
        "rack",
        "Serilog",
        "swift-log",
    ):
        assert expected in dep_nodes

    declares_edges = [e for e in res.graph.edges if e.kind is EdgeKind.DECLARES]
    assert len(declares_edges) == 7
    assert all(e.evidence[0].kind is EvidenceKind.MANIFEST for e in declares_edges)


def test_structural_import_edge_carries_honest_evidence(tmp_path: Path) -> None:
    (tmp_path / "helper.go").write_text("package main\nfunc Helper() {}\n", encoding="utf-8")
    (tmp_path / "main.go").write_text(
        'package main\nimport "fmt"\nfunc main() { Helper() }\n',
        encoding="utf-8",
    )
    (tmp_path / "a.rb").write_text("require_relative 'b'\n", encoding="utf-8")
    (tmp_path / "b.rb").write_text("def hi; 1; end\n", encoding="utf-8")

    res = Project(tmp_path).scan()
    rb_imp = next(
        e for e in res.graph.edges if e.kind is EdgeKind.IMPORTS and e.source == "file:a.rb"
    )
    ev = rb_imp.evidence[0]
    assert ev.analyzer == "polyglot-structural"
    assert ev.kind is EvidenceKind.PATTERN
    assert ev.extraction_method == "structural"
    assert ev.provenance is Provenance.STATIC


def test_project_public_api_specs_coverage_and_git_diff_impact(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    (tmp_path / "openapi.json").write_text(
        json.dumps({"openapi": "3.0.3", "paths": {"/ping": {"get": {}}}}),
        encoding="utf-8",
    )
    (tmp_path / "schema.graphql").write_text("type Query { ping: String }\n", encoding="utf-8")
    (tmp_path / "svc.proto").write_text(
        "service Ping { rpc Call(A) returns (B); }\n", encoding="utf-8"
    )
    cov = tmp_path / "cov.json"
    cov.write_text(
        json.dumps({"files": {"app.py": {"executed_lines": [1, 2], "missing_lines": []}}}),
        encoding="utf-8",
    )

    proj = Project(tmp_path)
    specs = proj.api_specs()
    assert len(specs) == 3

    snap = proj.import_coverage(cov)
    assert snap.covered_lines["app.py"] == {1, 2}  # type: ignore[attr-defined]

    # Initialize a temporary git repo to test read-only diff_impact end-to-end
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "app.py").write_text("def greet():\n    return 'hello'\n", encoding="utf-8")

    reports = proj.diff_impact()
    assert len(reports) == 1
    assert reports[0].target == "module:app.py"
