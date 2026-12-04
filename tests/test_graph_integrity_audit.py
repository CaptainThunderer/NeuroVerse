"""Phase 8: Automated graph integrity, hierarchy, connectivity, and endpoint tests."""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path

from neuroverse import Neuroverse
from neuroverse.graph.builder import validate_graph
from neuroverse.models import EdgeKind, NodeKind


def _connected_components(node_ids: set[str], edges) -> list[set[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    for e in edges:
        adj[e.source].add(e.target)
        adj[e.target].add(e.source)
    visited: set[str] = set()
    comps: list[set[str]] = []
    for nid in node_ids:
        if nid in visited:
            continue
        comp: set[str] = set()
        q = deque([nid])
        visited.add(nid)
        while q:
            curr = q.popleft()
            comp.add(curr)
            for nb in adj[curr]:
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comps.append(comp)
    return comps


def test_full_containment_hierarchy_and_zero_orphans(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "sub").mkdir()
    (tmp_path / "pkg" / "sub" / "service.py").write_text(
        "class Worker:\n"
        "    def run(self) -> int:\n"
        "        return helper()\n\n"
        "def helper() -> int:\n"
        "    return 1\n",
        encoding="utf-8",
    )

    res = Neuroverse(tmp_path).scan()
    graph = res.graph
    assert validate_graph(graph) == []

    node_ids = {n.id for n in graph.nodes}
    contains = {(e.source, e.target) for e in graph.edges if e.kind is EdgeKind.CONTAINS}

    # Repository -> Directory -> Subdirectory -> Module -> Class -> Method & Module -> Function
    assert ("repo", "dir:pkg") in contains
    assert ("dir:pkg", "dir:pkg/sub") in contains
    assert ("dir:pkg/sub", "module:pkg/sub/service.py") in contains
    assert ("module:pkg/sub/service.py", "class:pkg/sub/service.py:Worker") in contains
    assert ("class:pkg/sub/service.py:Worker", "method:pkg/sub/service.py:Worker.run") in contains
    assert ("module:pkg/sub/service.py", "func:pkg/sub/service.py:helper") in contains
    assert ("repo", "file:README.md") in contains

    # Zero completely disconnected nodes (single connected component)
    comps = _connected_components(node_ids, graph.edges)
    assert len(comps) == 1

    # Every edge has valid endpoints and non-empty evidence
    for e in graph.edges:
        assert e.source in node_ids
        assert e.target in node_ids
        assert len(e.evidence) >= 1


def test_real_chronokeep_connectivity_if_present() -> None:
    ck = Path(r"D:\Coding\ChronoKeep")
    if not ck.is_dir():
        return
    res = Neuroverse(ck).scan()
    graph = res.graph
    assert validate_graph(graph) == []

    node_ids = {n.id for n in graph.nodes}
    comps = _connected_components(node_ids, graph.edges)
    assert len(comps) == 1
    assert any(n.kind is NodeKind.ROUTE for n in graph.nodes)
    assert any(e.kind is EdgeKind.CALLS for e in graph.edges)
