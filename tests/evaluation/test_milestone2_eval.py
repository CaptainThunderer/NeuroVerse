"""Ground-truth evaluation tests for NEUROVERSE 2.2.0 Milestone 2 (2A–2E)."""

from __future__ import annotations

import json
from pathlib import Path

from neuroverse import Project
from neuroverse.analyzers.api_specs import (
    parse_graphql_sdl,
    parse_openapi_json,
    parse_proto_services,
)
from neuroverse.analyzers.manifests_extended import (
    parse_cargo_toml,
    parse_composer_json,
    parse_csproj,
    parse_gemfile,
    parse_go_mod,
    parse_package_swift,
    parse_pom_xml,
)
from neuroverse.intelligence.coverage_import import import_coverage_py_json, import_lcov
from neuroverse.intelligence.diff_impact import (
    SymbolChangeKind,
    compare_symbols,
    diff_symbol_sets,
)
from neuroverse.models.code import ImportResolution, SymbolInfo, SymbolKind
from neuroverse.models.common import (
    AnalysisCompleteness,
    Confidence,
    Evidence,
    EvidenceKind,
    Provenance,
)
from neuroverse.models.graph import ResolutionStatus


def test_evidence_model_backward_compatibility_and_provenance() -> None:
    # Old Schema 1.1 payload without new optional fields still validates cleanly
    legacy = Evidence(
        analyzer="python-imports",
        kind=EvidenceKind.AST,
        path="src/app.py",
        line=3,
        detail="import os",
        confidence=Confidence.HIGH,
    )
    assert legacy.provenance is Provenance.STATIC
    assert legacy.column is None
    assert legacy.extraction_method is None

    # Rich 2.2 evidence preserves provenance, column, condition, and limitation
    rich = Evidence(
        analyzer="polyglot-structural",
        kind=EvidenceKind.PATTERN,
        path="main.go",
        line=12,
        column=4,
        detail="call fmt.Println",
        confidence=Confidence.MEDIUM,
        extraction_method="structural",
        adapter_version="2.2.0",
        provenance=Provenance.STATIC,
        conditional_context='GOOS == "linux"',
        limitation="body-scoped regex extraction",
    )
    assert rich.provenance is Provenance.STATIC
    assert rich.conditional_context == 'GOOS == "linux"'
    assert AnalysisCompleteness.BOUNDED.value == "bounded"
    assert ResolutionStatus.RESOLVED_STRUCTURAL.value == "resolved_structural"
    assert ResolutionStatus.RUNTIME_OBSERVED.value == "runtime_observed"
    assert ResolutionStatus.UNSUPPORTED.value == "unsupported"


def test_stdlib_recognition_across_newer_structural_languages(tmp_path: Path) -> None:
    fixtures = {
        "main.go": 'package main\nimport (\n  "fmt"\n  "github.com/gin-gonic/gin"\n)\nfunc main() {}\n',
        "lib.rs": "use std::fmt;\nuse serde::Serialize;\npub fn run() {}\n",
        "App.cs": "using System;\nusing Newtonsoft.Json;\nnamespace Demo { public class A {} }\n",
        "app.rb": "require 'json'\nrequire 'rack'\nclass A; end\n",
        "App.kt": "package d\nimport kotlin.collections.List\nimport io.ktor.server.Engine\nclass A {}\n",
        "App.swift": "import Foundation\nimport Alamofire\nstruct A {}\n",
        "App.scala": "package d\nimport scala.util.Try\nimport akka.actor.Actor\nobject A {}\n",
    }
    for rel, content in fixtures.items():
        (tmp_path / rel).write_text(content, encoding="utf-8")

    res = Project(tmp_path).scan()
    by_path = {m.path: {i.module: i.resolution for i in m.imports} for m in res.modules}

    assert by_path["main.go"]["fmt"] is ImportResolution.STDLIB
    assert by_path["main.go"]["github.com/gin-gonic/gin"] is ImportResolution.EXTERNAL
    assert by_path["lib.rs"]["std::fmt"] is ImportResolution.STDLIB
    assert by_path["lib.rs"]["serde::Serialize"] is ImportResolution.EXTERNAL
    assert by_path["App.cs"]["System"] is ImportResolution.STDLIB
    assert by_path["App.cs"]["Newtonsoft.Json"] is ImportResolution.EXTERNAL
    assert by_path["app.rb"]["json"] is ImportResolution.STDLIB
    assert by_path["app.rb"]["rack"] is ImportResolution.EXTERNAL
    assert by_path["App.kt"]["kotlin.collections.List"] is ImportResolution.STDLIB
    assert by_path["App.kt"]["io.ktor.server.Engine"] is ImportResolution.EXTERNAL
    assert by_path["App.swift"]["Foundation"] is ImportResolution.STDLIB
    assert by_path["App.swift"]["Alamofire"] is ImportResolution.EXTERNAL
    assert by_path["App.scala"]["scala.util.Try"] is ImportResolution.STDLIB
    assert by_path["App.scala"]["akka.actor.Actor"] is ImportResolution.EXTERNAL


def test_extended_manifest_parsers_and_malformed_safety() -> None:
    go = parse_go_mod(
        "module example.com/app\n\nrequire (\n\tgithub.com/pkg/errors v0.9.1\n)\n", "go.mod"
    )
    assert [(d.name, d.version_spec) for d in go.declarations] == [
        ("github.com/pkg/errors", "v0.9.1")
    ]

    cargo = parse_cargo_toml(
        '[dependencies]\nserde = "1.0"\n[dev-dependencies]\ninsta = { version = "1.3" }\n',
        "Cargo.toml",
    )
    assert {d.name for d in cargo.declarations} == {"serde", "insta"}
    assert parse_cargo_toml("[invalid toml", "Cargo.toml").warnings

    pom = parse_pom_xml(
        "<project><dependencies><dependency><groupId>org.slf4j</groupId>"
        "<artifactId>slf4j-api</artifactId><version>2.0.0</version></dependency></dependencies></project>",
        "pom.xml",
    )
    assert [(d.name, d.version_spec) for d in pom.declarations] == [
        ("org.slf4j:slf4j-api", "2.0.0")
    ]
    assert parse_pom_xml("<broken", "pom.xml").warnings

    comp = parse_composer_json(
        '{"require":{"php":">=8.2"},"require-dev":{"phpunit/phpunit":"^10"},"autoload":{"psr-4":{"App\\\\":"src/"}}}',
        "composer.json",
    )
    assert {d.name for d in comp.declarations} == {"php", "phpunit/phpunit"}
    assert comp.psr4_mappings == {"App\\": "src/"}
    assert parse_composer_json("{bad", "composer.json").warnings

    gem = parse_gemfile("gem 'rails', '~> 7.1'\n# gem 'commented'\n", "Gemfile")
    assert [(d.name, d.version_spec) for d in gem.declarations] == [("rails", "~> 7.1")]

    cs = parse_csproj(
        '<Project><ItemGroup><PackageReference Include="Serilog" Version="3.1.0" /></ItemGroup></Project>',
        "App.csproj",
    )
    assert [(d.name, d.version_spec) for d in cs.declarations] == [("Serilog", "3.1.0")]
    assert parse_csproj("<unclosed", "App.csproj").warnings

    sw = parse_package_swift(
        '.package(url: "https://github.com/apple/swift-log.git", from: "1.5.0")', "Package.swift"
    )
    assert [(d.name, d.version_spec) for d in sw.declarations] == [("swift-log", "1.5.0")]


def test_interface_aware_symbol_diffing() -> None:
    s1 = SymbolInfo(name="charge", kind=SymbolKind.FUNCTION, line=1, parameters=["amount"])
    s2 = SymbolInfo(
        name="charge", kind=SymbolKind.FUNCTION, line=1, parameters=["amount", "currency"]
    )
    assert compare_symbols(s1, s2).kind is SymbolChangeKind.REQUIRED_PARAM_ADDED

    s3 = SymbolInfo(name="charge", kind=SymbolKind.FUNCTION, line=1, parameters=["amount"])
    assert compare_symbols(s1, s3).kind is SymbolChangeKind.INTERNAL_IMPLEMENTATION

    changes = diff_symbol_sets({"old_fn": s1, "kept": s1}, {"kept": s3, "new_fn": s2})
    by_name = {c.name: c.kind for c in changes}
    assert by_name == {
        "old_fn": SymbolChangeKind.REMOVED,
        "kept": SymbolChangeKind.INTERNAL_IMPLEMENTATION,
        "new_fn": SymbolChangeKind.ADDED,
    }


def test_coverage_importers(tmp_path: Path) -> None:
    cov_json = tmp_path / "coverage.json"
    cov_json.write_text(
        json.dumps({"files": {"src/app.py": {"executed_lines": [1, 2], "missing_lines": [5]}}}),
        encoding="utf-8",
    )
    snap = import_coverage_py_json(cov_json)
    assert snap.covered_lines["src/app.py"] == {1, 2}
    assert snap.uncovered_lines["src/app.py"] == {5}
    assert "do not prove permanent unreachability" in snap.note

    lcov = tmp_path / "lcov.info"
    lcov.write_text("SF:src/a.js\nDA:1,3\nDA:2,0\nend_of_record\n", encoding="utf-8")
    lsnap = import_lcov(lcov)
    assert lsnap.covered_lines["src/a.js"] == {1}
    assert lsnap.uncovered_lines["src/a.js"] == {2}


def test_offline_api_spec_parsers() -> None:
    openapi = json.dumps({"openapi": "3.0.3", "paths": {"/users": {"get": {}, "post": {}}}})
    ops = parse_openapi_json(openapi, "openapi.json")
    assert {(o.kind, o.name) for o in ops} == {("GET", "/users"), ("POST", "/users")}

    gql = "type Query {\n  user(id: ID!): User\n}\ntype Mutation {\n  createUser(name: String!): User\n}\n"
    gops = parse_graphql_sdl(gql, "schema.graphql")
    assert {(o.kind, o.name) for o in gops} == {("Query", "user"), ("Mutation", "createUser")}

    proto = "service UserService {\n  rpc GetUser(Req) returns (Resp);\n}\n"
    pops = parse_proto_services(proto, "user.proto")
    assert [(o.kind, o.name) for o in pops] == [("rpc", "UserService.GetUser")]
