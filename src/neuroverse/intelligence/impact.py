"""Change-impact analysis: 'If I change X, what else in the repository is affected?'"""

from __future__ import annotations

from collections import deque

from neuroverse.models.graph import EdgeKind, ResolutionStatus
from neuroverse.models.intelligence import ImpactReport
from neuroverse.models.result import ScanResult


def _resolve_target_node(result: ScanResult, target: str) -> tuple[str, str]:
    node_map = {n.id: n for n in result.graph.nodes}
    if target in node_map:
        return target, node_map[target].kind.value
    for prefix in ("module:", "file:", "dir:", "route:"):
        cand = f"{prefix}{target}"
        if cand in node_map:
            return cand, node_map[cand].kind.value
    for n in result.graph.nodes:
        if n.path == target or n.label == target:
            return n.id, n.kind.value
    return target, "unknown"


def analyze_impact(result: ScanResult, target: str) -> ImpactReport:
    """Compute direct, dependency, caller/callee, inheritance, and transitive impact."""
    start_id, target_kind = _resolve_target_node(result, target)
    node_map = {n.id: n for n in result.graph.nodes}

    reverse_adj: dict[str, set[str]] = {}
    forward_adj: dict[str, set[str]] = {}
    forward_routes: dict[str, set[str]] = {}
    relevant_edges = {
        EdgeKind.IMPORTS,
        EdgeKind.IMPORTS_PACKAGE,
        EdgeKind.DECLARES,
        EdgeKind.DEFINES_ROUTE,
        EdgeKind.CALLS_API,
        EdgeKind.CALLS,
        EdgeKind.INHERITS,
        EdgeKind.REFERENCES,
        EdgeKind.DEPENDS_ON,
    }
    for edge in result.graph.edges:
        if edge.kind not in relevant_edges:
            continue
        reverse_adj.setdefault(edge.target, set()).add(edge.source)
        forward_adj.setdefault(edge.source, set()).add(edge.target)
        if edge.kind is EdgeKind.DEFINES_ROUTE:
            forward_routes.setdefault(edge.source, set()).add(edge.target)

    # Bridge file:<p> <-> module:<p> so selecting either captures both.
    seed_ids = [start_id]
    if start_id.startswith("file:"):
        mod_peer = "module:" + start_id[5:]
        if mod_peer in node_map:
            seed_ids.append(mod_peer)
    elif start_id.startswith("module:"):
        file_peer = "file:" + start_id[7:]
        if file_peer in node_map:
            seed_ids.append(file_peer)
    seed_set = set(seed_ids)

    direct: set[str] = set()
    visited: set[str] = set(seed_ids)
    queue: deque[tuple[str, int]] = deque((s, 0) for s in seed_ids)

    while queue:
        curr, depth = queue.popleft()
        for caller in reverse_adj.get(curr, ()):
            if depth == 0 and caller not in seed_set:
                direct.add(caller)
            if caller not in visited:
                visited.add(caller)
                queue.append((caller, depth + 1))

    direct_dependencies: set[str] = set()
    for s in seed_ids:
        for dep in forward_adj.get(s, ()):
            if dep not in seed_set:
                direct_dependencies.add(dep)

    callers: set[str] = set()
    callees: set[str] = set()
    inheritance: set[str] = set()
    confirmed_count = 0
    heuristic_count = 0

    for edge in result.graph.edges:
        if edge.kind not in relevant_edges:
            continue
        touches_seed = edge.source in seed_set or edge.target in seed_set
        if edge.target in seed_set and edge.kind in (EdgeKind.CALLS, EdgeKind.CALLS_API):
            callers.add(edge.source)
        if edge.source in seed_set and edge.kind in (EdgeKind.CALLS, EdgeKind.CALLS_API):
            callees.add(edge.target)
        if touches_seed and edge.kind is EdgeKind.INHERITS:
            other = edge.target if edge.source in seed_set else edge.source
            inheritance.add(other)
        if edge.source in visited or edge.target in visited:
            if edge.resolution_status is ResolutionStatus.CONFIRMED:
                confirmed_count += 1
            else:
                heuristic_count += 1

    affected_all = visited - seed_set
    transitive = sorted(affected_all - direct)

    affected_routes: set[str] = set()
    for nid in visited:
        if nid.startswith("route:"):
            affected_routes.add(nid)
        affected_routes.update(forward_routes.get(nid, ()))

    affected_paths = {
        node_map[nid].path for nid in visited if nid in node_map and node_map[nid].path
    }
    affected_tests = sorted(
        s.path
        for s in result.tests.discovered_suites
        if s.path in affected_paths or any(nid == s.node_id for nid in visited)
    )
    affected_features = sorted(
        feat.name
        for feat in result.architecture.features
        if any(p in affected_paths for p in feat.file_paths)
        or any(r in affected_routes for r in feat.route_ids)
    )

    summary = (
        f"Changing '{target}' directly affects {len(direct)} component(s) and "
        f"{len(transitive)} transitive component(s), touching {len(affected_routes)} route(s), "
        f"{len(affected_features)} feature(s), and {len(affected_tests)} test suite(s)."
    )

    return ImpactReport(
        target=start_id,
        target_kind=target_kind,
        direct_dependents=sorted(direct),
        direct_dependencies=sorted(direct_dependencies),
        transitive_dependents=transitive,
        callers=sorted(callers),
        callees=sorted(callees),
        inheritance=sorted(inheritance),
        affected_files=sorted(affected_paths),
        affected_routes=sorted(affected_routes),
        affected_features=affected_features,
        affected_tests=affected_tests,
        affected_node_ids=sorted(affected_all | affected_routes),
        confirmed_count=confirmed_count,
        heuristic_count=heuristic_count,
        summary=summary,
    )
