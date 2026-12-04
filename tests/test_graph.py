from helpers import make_repo, scan
from neuroverse.errors import GraphIntegrityError
from neuroverse.graph import build_graph, validate_graph
from neuroverse.models import (
    ArchitectureGraph,
    Confidence,
    EdgeKind,
    Evidence,
    EvidenceKind,
    GraphEdge,
    GraphNode,
    HealthStatus,
    NodeKind,
)


def ev() -> Evidence:
    return Evidence(analyzer="t", kind=EvidenceKind.FILESYSTEM, detail="d")


def edge(i, src, dst) -> GraphEdge:
    return GraphEdge(
        id=i, kind=EdgeKind.IMPORTS, source=src, target=dst,
        confidence=Confidence.HIGH, evidence=[ev()],
    )  # fmt: skip


def node(i) -> GraphNode:
    return GraphNode(id=i, kind=NodeKind.FILE, label=i)


SMALL = {
    "requirements.txt": "flask\nrequests\n",
    "pkg/__init__.py": "",
    "pkg/a.py": "import os\nimport flask\nimport yaml\nimport requests\nfrom . import b\nfrom .b import X\n",
    "pkg/b.py": "X = 1\n",
    "README.md": "# hi\n",
}


def test_small_repo_has_exact_expected_graph(tmp_path):
    graph = scan(make_repo(tmp_path, SMALL)).graph
    assert {n.id for n in graph.nodes} == {
        "repo", "dir:pkg", "file:README.md", "file:requirements.txt",
        "module:pkg/__init__.py", "module:pkg/a.py", "module:pkg/b.py",
        "dep:python:flask", "dep:python:requests", "ext:python:yaml",
        "framework:python:flask",
    }  # fmt: skip
    assert {e.id for e in graph.edges} == {
        "contains:repo->dir:pkg",
        "contains:repo->file:README.md",
        "contains:repo->file:requirements.txt",
        "contains:dir:pkg->module:pkg/__init__.py",
        "contains:dir:pkg->module:pkg/a.py",
        "contains:dir:pkg->module:pkg/b.py",
        "declares:file:requirements.txt->dep:python:flask",
        "declares:file:requirements.txt->dep:python:requests",
        "imports:module:pkg/a.py->module:pkg/b.py",
        "imports_package:module:pkg/a.py->dep:python:flask",
        "imports_package:module:pkg/a.py->dep:python:requests",
        "imports_package:module:pkg/a.py->ext:python:yaml",
        "uses:repo->framework:python:flask",
    }  # fmt: skip


def test_every_edge_has_evidence_and_all_health_is_unknown(tmp_path):
    graph = scan(make_repo(tmp_path, SMALL)).graph
    assert graph.edges
    for e in graph.edges:
        assert e.evidence, e.id
        assert all(item.analyzer for item in e.evidence)
    assert all(n.health is HealthStatus.UNKNOWN for n in graph.nodes)


def test_multiple_import_lines_merge_into_one_edge_with_all_evidence(tmp_path):
    graph = scan(make_repo(tmp_path, SMALL)).graph
    merged = next(e for e in graph.edges if e.id == "imports:module:pkg/a.py->module:pkg/b.py")
    assert sorted(item.line for item in merged.evidence) == [5, 6]


def test_import_evidence_points_at_the_real_line(tmp_path):
    graph = scan(make_repo(tmp_path, SMALL)).graph
    e = next(e for e in graph.edges if e.id.endswith("->ext:python:yaml"))
    assert (e.evidence[0].path, e.evidence[0].line) == ("pkg/a.py", 3)
    assert e.evidence[0].kind is EvidenceKind.AST


def test_known_alias_mapping_gets_medium_confidence(tmp_path):
    make_repo(tmp_path, {"requirements.txt": "PyYAML\n", "a.py": "import yaml\n"})
    graph = scan(tmp_path).graph
    e = next(e for e in graph.edges if e.kind is EdgeKind.IMPORTS_PACKAGE)
    assert e.target == "dep:python:pyyaml"
    assert e.confidence is Confidence.MEDIUM


def test_undeclared_import_is_external_package_not_a_dependency(tmp_path):
    graph = scan(make_repo(tmp_path, {"a.py": "import numpy\n"})).graph
    ext = next(n for n in graph.nodes if n.id == "ext:python:numpy")
    assert ext.kind is NodeKind.EXTERNAL_PACKAGE and ext.attributes["declared"] is False


def test_stdlib_and_unresolved_imports_create_no_edges(tmp_path):
    make_repo(tmp_path, {"pkg/__init__.py": "", "pkg/a.py": "import os\nfrom .ghost import x\n"})
    kinds = {e.kind for e in scan(tmp_path).graph.edges}
    assert kinds == {EdgeKind.CONTAINS}


def test_containment_forms_a_tree_rooted_at_repo(tmp_path):
    graph = scan(make_repo(tmp_path, {"a/b/c.py": "", "a/d.txt": "", "e.md": ""})).graph
    parents: dict[str, list[str]] = {}
    for e in graph.edges:
        if e.kind is EdgeKind.CONTAINS:
            parents.setdefault(e.target, []).append(e.source)
    assert all(len(p) == 1 for p in parents.values())
    assert parents["dir:a"] == ["repo"] and parents["dir:a/b"] == ["dir:a"]
    assert parents["module:a/b/c.py"] == ["dir:a/b"]
    assert "repo" not in parents


def test_graph_output_is_sorted_for_determinism(tmp_path):
    graph = scan(make_repo(tmp_path, SMALL)).graph
    assert [n.id for n in graph.nodes] == sorted(n.id for n in graph.nodes)
    assert [e.id for e in graph.edges] == sorted(e.id for e in graph.edges)


def test_validate_graph_detects_problems():
    graph = ArchitectureGraph(
        nodes=[node("a"), node("a"), node("b")],
        edges=[edge("e1", "a", "missing"), edge("e1", "b", "b"), edge("e2", "ghost", "a")],
    )
    problems = " | ".join(validate_graph(graph))
    for expected in ("duplicate node id: a", "duplicate edge id: e1", "unknown target missing",
                     "unknown source ghost", "self-loop"):  # fmt: skip
        assert expected in problems


def test_valid_graph_has_no_problems():
    assert validate_graph(ArchitectureGraph(nodes=[node("a"), node("b")], edges=[edge("e", "a", "b")])) == []


def test_graph_integrity_error_carries_all_problems():
    err = GraphIntegrityError([f"problem {i}" for i in range(7)])
    assert err.problems[0] == "problem 0" and len(err.problems) == 7
    assert "problem 0" in str(err) and "+2 more" in str(err)


def test_build_graph_returns_a_valid_graph_for_empty_input():
    graph = build_graph("empty", [], [], [], [])
    assert [n.id for n in graph.nodes] == ["repo"] and graph.edges == []
    assert validate_graph(graph) == []
