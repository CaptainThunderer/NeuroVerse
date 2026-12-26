"""Change-impact analysis: 'If I change X, what else in the repository is affected?'"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from neuroverse.models.graph import EdgeKind, GraphEdge, GraphNode, ResolutionStatus
from neuroverse.models.intelligence import ComplexityMetric, HotspotEntry, ImpactReport
from neuroverse.models.result import ScanResult

_RELEVANT_EDGES = frozenset(
    {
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
)


@dataclass(slots=True)
class _ImpactGraphIndex:
    node_map: dict[str, GraphNode]
    path_lookup: dict[str, GraphNode]
    label_lookup: dict[str, GraphNode]
    reverse_adj: dict[str, list[str]]
    forward_adj: dict[str, list[str]]
    forward_routes: dict[str, list[str]]
    incident_edges: dict[str, list[GraphEdge]]
    complexity_by_target: dict[str, list[ComplexityMetric]]
    complexity_by_path: dict[str, list[ComplexityMetric]]
    hotspot_by_path: dict[str, HotspotEntry]


# Bounded per-process index cache keyed by ScanResult graph identity & structural size.
_INDEX_CACHE: dict[tuple[int, int, int, int], _ImpactGraphIndex] = {}


def _get_index(result: ScanResult) -> _ImpactGraphIndex:
    sa = result.static_analysis
    key = (
        id(result.graph),
        len(result.graph.nodes),
        len(result.graph.edges),
        len(sa.complexity_metrics),
    )
    cached = _INDEX_CACHE.get(key)
    if cached is not None:
        return cached

    node_map: dict[str, GraphNode] = {}
    path_lookup: dict[str, GraphNode] = {}
    label_lookup: dict[str, GraphNode] = {}
    for n in result.graph.nodes:
        node_map[n.id] = n
        if n.path and n.path not in path_lookup:
            path_lookup[n.path] = n
        if n.label and n.label not in label_lookup:
            label_lookup[n.label] = n

    reverse_adj_set: dict[str, set[str]] = {}
    forward_adj_set: dict[str, set[str]] = {}
    forward_routes_set: dict[str, set[str]] = {}
    incident_edges: dict[str, list[GraphEdge]] = {}

    for edge in result.graph.edges:
        if edge.kind not in _RELEVANT_EDGES:
            continue
        reverse_adj_set.setdefault(edge.target, set()).add(edge.source)
        forward_adj_set.setdefault(edge.source, set()).add(edge.target)
        incident_edges.setdefault(edge.source, []).append(edge)
        if edge.target != edge.source:
            incident_edges.setdefault(edge.target, []).append(edge)
        if edge.kind is EdgeKind.DEFINES_ROUTE:
            forward_routes_set.setdefault(edge.source, set()).add(edge.target)

    complexity_by_target: dict[str, list[ComplexityMetric]] = {}
    complexity_by_path: dict[str, list[ComplexityMetric]] = {}
    for cm in sa.complexity_metrics:
        complexity_by_target.setdefault(cm.target_id, []).append(cm)
        complexity_by_path.setdefault(cm.path, []).append(cm)

    hotspot_by_path: dict[str, HotspotEntry] = {}
    for h in sa.hotspots:
        if h.path not in hotspot_by_path:
            hotspot_by_path[h.path] = h

    idx = _ImpactGraphIndex(
        node_map=node_map,
        path_lookup=path_lookup,
        label_lookup=label_lookup,
        reverse_adj={k: sorted(v) for k, v in reverse_adj_set.items()},
        forward_adj={k: sorted(v) for k, v in forward_adj_set.items()},
        forward_routes={k: sorted(v) for k, v in forward_routes_set.items()},
        incident_edges=incident_edges,
        complexity_by_target=complexity_by_target,
        complexity_by_path=complexity_by_path,
        hotspot_by_path=hotspot_by_path,
    )
    if len(_INDEX_CACHE) >= 32:
        _INDEX_CACHE.clear()
    _INDEX_CACHE[key] = idx
    return idx


def _resolve_target_node(idx: _ImpactGraphIndex, target: str) -> tuple[str, str]:
    node_map = idx.node_map
    if target in node_map:
        return target, node_map[target].kind.value
    for prefix in ("module:", "file:", "dir:", "route:"):
        cand = f"{prefix}{target}"
        if cand in node_map:
            return cand, node_map[cand].kind.value
    by_path = idx.path_lookup.get(target)
    if by_path is not None:
        return by_path.id, by_path.kind.value
    by_label = idx.label_lookup.get(target)
    if by_label is not None:
        return by_label.id, by_label.kind.value
    return target, "unknown"


def _normalize_pkg_token(name: str) -> str:
    return name.strip().lower().replace("_", "-")


def _bridge_framework_seeds(idx: _ImpactGraphIndex, fw_node: GraphNode) -> list[str]:
    """Bridge a framework node to matching package dependencies or framework routes."""
    slug = fw_node.id.split(":", 2)[-1].lower()
    label_norm = _normalize_pkg_token(fw_node.label)
    slug_norm = _normalize_pkg_token(slug)
    candidates = {slug, fw_node.label.lower(), slug_norm, label_norm}

    seeds: list[str] = []
    for nid, node in idx.node_map.items():
        if node.kind.value in ("dependency", "external_package"):
            pkg_name = nid.split(":", 2)[-1].lower()
            pkg_norm = _normalize_pkg_token(pkg_name)
            if (pkg_name in candidates or pkg_norm in candidates) and (
                nid in idx.reverse_adj or nid in idx.incident_edges
            ):
                seeds.append(nid)
        elif node.kind.value == "route":
            route_fw = str(node.attributes.get("framework", "")).lower()
            if route_fw and (
                _normalize_pkg_token(route_fw) in candidates or route_fw in candidates
            ):
                seeds.append(nid)
    return sorted(set(seeds))


def analyze_impact(result: ScanResult, target: str, *, max_depth: int = 10) -> ImpactReport:
    """Compute bounded direct, dependency, caller/callee, inheritance, and transitive impact."""
    depth_limit = max(1, min(20, int(max_depth)))
    idx = _get_index(result)
    node_map = idx.node_map
    start_id, target_kind = _resolve_target_node(idx, target)

    # Bridge file:<p> <-> module:<p> so selecting either captures both, and bridge framework
    # nodes to their underlying package/route nodes when evidence-backed links exist.
    seed_ids = [start_id]
    if start_id.startswith("file:"):
        mod_peer = "module:" + start_id[5:]
        if mod_peer in node_map:
            seed_ids.append(mod_peer)
    elif start_id.startswith("module:"):
        file_peer = "file:" + start_id[7:]
        if file_peer in node_map:
            seed_ids.append(file_peer)
    elif target_kind == "framework" and start_id in node_map:
        seed_ids.extend(_bridge_framework_seeds(idx, node_map[start_id]))
    seed_set = set(seed_ids)

    direct: set[str] = set()
    visited: set[str] = set(seed_ids)
    depth_map: dict[str, int] = {s: 0 for s in seed_ids}
    queue: deque[tuple[str, int]] = deque((s, 0) for s in seed_ids)

    while queue:
        curr, depth = queue.popleft()
        if depth >= depth_limit:
            continue
        for caller in idx.reverse_adj.get(curr, ()):
            if depth == 0 and caller not in seed_set:
                direct.add(caller)
            if caller not in visited:
                visited.add(caller)
                depth_map[caller] = depth + 1
                queue.append((caller, depth + 1))

    direct_dependencies: set[str] = set()
    for s in seed_ids:
        for dep in idx.forward_adj.get(s, ()):
            if dep not in seed_set:
                direct_dependencies.add(dep)

    callers: set[str] = set()
    callees: set[str] = set()
    inheritance: set[str] = set()

    for s in seed_ids:
        for edge in idx.incident_edges.get(s, ()):
            if edge.target in seed_set and edge.kind in (EdgeKind.CALLS, EdgeKind.CALLS_API):
                callers.add(edge.source)
            if edge.source in seed_set and edge.kind in (EdgeKind.CALLS, EdgeKind.CALLS_API):
                callees.add(edge.target)
            if edge.kind is EdgeKind.INHERITS:
                other = edge.target if edge.source in seed_set else edge.source
                inheritance.add(other)

    seen_edges: set[str] = set()
    confirmed_count = 0
    heuristic_count = 0
    evidence_summary: list[str] = []
    for nid in visited:
        for edge in idx.incident_edges.get(nid, ()):
            if edge.id in seen_edges:
                continue
            seen_edges.add(edge.id)
            if edge.resolution_status is ResolutionStatus.CONFIRMED:
                confirmed_count += 1
            else:
                heuristic_count += 1
            if len(evidence_summary) < 25 and edge.evidence:
                ev = edge.evidence[0]
                loc = f"{ev.path}:{ev.line}" if ev.path and ev.line else (ev.path or edge.source)
                evidence_summary.append(
                    f"[{edge.resolution_status.value}] {edge.kind.value} "
                    f"{edge.source} -> {edge.target} ({loc}: {ev.detail})"
                )

    affected_all = visited - seed_set
    transitive = sorted(affected_all - direct)
    affected_functions = sorted(
        nid
        for nid in affected_all
        if nid in node_map and node_map[nid].kind.value in ("function", "method")
    )
    affected_classes = sorted(
        nid for nid in affected_all if nid in node_map and node_map[nid].kind.value == "class"
    )

    affected_routes: set[str] = set()
    for nid in visited:
        if nid.startswith("route:"):
            affected_routes.add(nid)
        affected_routes.update(idx.forward_routes.get(nid, ()))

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

    target_node = node_map.get(start_id)
    target_path = target_node.path if target_node else None
    all_paths_touched = set(affected_paths)
    if target_path:
        all_paths_touched.add(target_path)

    circular_involvement: list[list[str]] = [
        cyc.cycle
        for cyc in result.architecture.circular_dependencies
        if any(p in all_paths_touched for p in cyc.cycle)
    ]

    related_complexity: list[ComplexityMetric] = []
    seen_cm: set[str] = set()
    for s in seed_ids:
        for cm in idx.complexity_by_target.get(s, ()):
            if cm.id not in seen_cm:
                seen_cm.add(cm.id)
                related_complexity.append(cm)
    if target_path:
        for cm in idx.complexity_by_path.get(target_path, ()):
            if len(related_complexity) >= 10:
                break
            if cm.id not in seen_cm:
                seen_cm.add(cm.id)
                related_complexity.append(cm)

    target_hotspot = idx.hotspot_by_path.get(target_path) if target_path else None

    if len(direct) == 0 and len(transitive) == 0:
        if target_kind == "framework":
            summary = (
                f"Static estimate (not a runtime guarantee): no source modules in this scan "
                f"directly import a `{target_node.label if target_node else target}` package or "
                f"define routes tagged with it. Framework detection may come from configuration or "
                f"manifest metadata."
            )
        else:
            summary = (
                f"Static estimate (not a runtime guarantee): no incoming static imports, calls, "
                f"or inheritance edges depend on `{target}`."
            )
    else:
        summary = (
            f"Static estimate (not a runtime guarantee): changing `{target}` may touch "
            f"{len(direct)} direct and {len(transitive)} transitive dependents across "
            f"{len(affected_paths)} file(s), {len(affected_routes)} route(s), "
            f"and {len(affected_tests)} test suite(s)."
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
        affected_functions=affected_functions,
        affected_classes=affected_classes,
        affected_routes=sorted(affected_routes),
        affected_features=affected_features,
        affected_tests=affected_tests,
        affected_node_ids=sorted(affected_all | affected_routes),
        dependency_depths={k: depth_map[k] for k in sorted(affected_all) if k in depth_map},
        evidence_summary=evidence_summary,
        circular_dependencies=circular_involvement,
        complexity_metrics=related_complexity[:10],
        hotspot=target_hotspot,
        confirmed_count=confirmed_count,
        heuristic_count=heuristic_count,
        summary=summary,
    )
