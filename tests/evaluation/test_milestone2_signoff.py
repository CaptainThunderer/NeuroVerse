"""End-to-end sign-off tests for lockfile LOCKS graph edges and GraphQL/Proto matchers."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project
from neuroverse.analyzers.api_specs import (
    match_graphql_to_symbols,
    match_proto_to_symbols,
    parse_graphql_sdl,
    parse_proto_services,
)
from neuroverse.models.common import EvidenceKind, Provenance
from neuroverse.models.graph import EdgeKind, NodeKind


def test_real_scan_graph_separates_declares_and_locks_edges(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text("flask>=3.0\n", encoding="utf-8")
    (tmp_path / "poetry.lock").write_text(
        '[[package]]\nname = "flask"\nversion = "3.0.3"\n\n'
        '[[package]]\nname = "click"\nversion = "8.1.7"\n',
        encoding="utf-8",
    )
    res = Project(tmp_path).scan()
    edges = res.graph.edges
    declares = [e for e in edges if e.kind is EdgeKind.DECLARES]
    locks = [e for e in edges if e.kind is EdgeKind.LOCKS]

    assert [(e.source, e.target) for e in declares] == [
        ("file:requirements.txt", "dep:python:flask")
    ]
    assert {(e.source, e.target) for e in locks} == {
        ("file:poetry.lock", "dep:python:flask"),
        ("file:poetry.lock", "dep:python:click"),
    }
    for le in locks:
        ev = le.evidence[0]
        assert ev.analyzer == "lockfiles"
        assert ev.kind is EvidenceKind.MANIFEST
        assert ev.extraction_method == "lockfile"
        assert ev.provenance is Provenance.STATIC

    nodes = {n.id: n for n in res.graph.nodes if n.kind is NodeKind.DEPENDENCY}
    assert nodes["dep:python:click"].attributes["relationship"] == "transitive"
    assert nodes["dep:python:click"].attributes["declared"] is False


def test_graphql_and_proto_conservative_matching() -> None:
    gql = "type Query {\n  user: User\n  dup: String\n  missing: Int\n}\n"
    gops = parse_graphql_sdl(gql, "schema.graphql")
    gsyms = [
        ("user", None, "resolvers.py", 10),
        ("dup", None, "a.py", 1),
        ("dup", None, "b.py", 2),
    ]
    gmatches = {m.path: m.status for m in match_graphql_to_symbols(gops, gsyms)}
    assert gmatches == {
        "user": "resolved_structural",
        "dup": "ambiguous",
        "missing": "unresolved",
    }

    proto = "service UserService {\n  rpc GetUser(Req) returns (Resp);\n  rpc DeleteUser(Req) returns (Resp);\n}\n"
    pops = parse_proto_services(proto, "users.proto")
    psyms = [
        ("GetUser", "UserService", "svc.py", 5),
        ("DeleteUser", "WrongService", "other.py", 8),
    ]
    pmatches = {m.path: m.status for m in match_proto_to_symbols(pops, psyms)}
    assert pmatches == {
        "UserService.GetUser": "resolved_structural",
        "UserService.DeleteUser": "unresolved",
    }
