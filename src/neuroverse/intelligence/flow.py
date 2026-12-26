"""Deterministic Architecture Flow Intelligence & Component Path Finder."""

from __future__ import annotations

import re
from collections import deque

from neuroverse.models.graph import EdgeKind, GraphEdge, GraphNode, NodeKind
from neuroverse.models.intelligence import (
    ArchitectureFlow,
    ArchitectureFlowReport,
    ComponentPath,
    FlowStep,
    PathFinderReport,
    PathStep,
)
from neuroverse.models.result import ScanResult

_FLOW_EDGES = frozenset(
    {
        EdgeKind.CALLS_API,
        EdgeKind.DEFINES_ROUTE,
        EdgeKind.CALLS,
        EdgeKind.IMPORTS,
        EdgeKind.IMPORTS_PACKAGE,
        EdgeKind.INHERITS,
        EdgeKind.REFERENCES,
        EdgeKind.DEPENDS_ON,
    }
)

_DB_HINTS = ("sqlite", "sql", "postgres", "psycopg", "mongo", "redis", "prisma", "orm", "db")


def _classify_role(node: GraphNode, entry_ids: set[str]) -> str:
    if node.id in entry_ids:
        return "entry_point"
    if node.kind is NodeKind.API_CALL:
        return "frontend_call"
    if node.kind is NodeKind.ROUTE:
        return "route"
    if node.kind in (NodeKind.DEPENDENCY, NodeKind.EXTERNAL_PACKAGE):
        low = node.label.lower()
        if any(h in low for h in _DB_HINTS):
            return "data_access"
        return "external_api"
    path_low = (node.path or node.label).lower()
    if re.search(r"(^|/)(cli|main|__main__|app)(/|\.|$)", path_low):
        return "entry_point"
    if re.search(r"(^|/)(routes?|controllers?|handlers?|endpoints?|views?)(/|$)", path_low):
        return "handler"
    if re.search(r"(^|/)(storage|db|database|models?|repositories?|dao)(/|$)", path_low):
        return "data_access"
    if re.search(r"(^|/)(services?|intelligence|analyzers?|scanner|core|domain)(/|$)", path_low):
        return "service"
    if node.kind in (NodeKind.FUNCTION, NodeKind.METHOD):
        return "handler" if "route" in path_low or "handle" in node.label.lower() else "service"
    return "module"


def _peer_variants(node_id: str, node_map: dict[str, GraphNode]) -> list[str]:
    """Return node_id plus its file:<p> <-> module:<p> peer if present."""
    variants = [node_id]
    if node_id.startswith("file:"):
        mod = "module:" + node_id[5:]
        if mod in node_map:
            variants.append(mod)
    elif node_id.startswith("module:"):
        fil = "file:" + node_id[7:]
        if fil in node_map:
            variants.append(fil)
    return variants


def _edge_explanation(edge: GraphEdge, node_map: dict[str, GraphNode]) -> str:
    if edge.evidence and edge.evidence[0].detail:
        return edge.evidence[0].detail
    src = node_map.get(edge.source)
    tgt = node_map.get(edge.target)
    src_lbl = src.label if src else edge.source
    tgt_lbl = tgt.label if tgt else edge.target
    return f"{src_lbl} {edge.kind.value} {tgt_lbl}"


def _build_flow_from_chain(
    flow_id: str,
    title: str,
    start_node: GraphNode,
    chain: list[tuple[GraphEdge, GraphNode, bool]],
    entry_ids: set[str],
    node_map: dict[str, GraphNode],
) -> ArchitectureFlow:
    steps: list[FlowStep] = [
        FlowStep(
            node_id=start_node.id,
            label=start_node.label,
            kind=start_node.kind.value,
            role=_classify_role(start_node, entry_ids),
            path=start_node.path,
            line=start_node.line,
            edge_kind=None,
            resolution_status="confirmed",
            source_location=f"{start_node.path}:{start_node.line}"
            if start_node.path and start_node.line
            else start_node.path,
            explanation=f"Flow origin ({start_node.kind.value})",
        )
    ]

    files: set[str] = {start_node.path} if start_node.path else set()
    routes: set[str] = {start_node.id} if start_node.kind is NodeKind.ROUTE else set()
    deps: set[str] = set()
    confirmed = 0
    heuristic = 0
    unresolved = 0
    missing: list[str] = []

    for edge, node, _is_rev in chain:
        st = edge.resolution_status.value
        if st == "confirmed":
            confirmed += 1
        elif st == "heuristic":
            heuristic += 1
        else:
            unresolved += 1
            missing.append(f"Unresolved {edge.kind.value} transition at {node.label}")

        if node.path:
            files.add(node.path)
        if node.kind is NodeKind.ROUTE:
            routes.add(node.id)
        if node.kind in (NodeKind.DEPENDENCY, NodeKind.EXTERNAL_PACKAGE):
            deps.add(node.id)

        steps.append(
            FlowStep(
                node_id=node.id,
                label=node.label,
                kind=node.kind.value,
                role=_classify_role(node, entry_ids),
                path=node.path,
                line=node.line,
                edge_kind=edge.kind.value,
                resolution_status=st,
                source_location=edge.source_location,
                explanation=_edge_explanation(edge, node_map),
            )
        )

    if len(steps) < 3:
        missing.append("No deeper static downstream call or dependency transition resolved")
    completeness = "partial" if missing or unresolved > 0 else "complete"

    return ArchitectureFlow(
        id=flow_id,
        title=title,
        entry_node=start_node.id,
        steps=steps,
        related_files=sorted(files),
        related_routes=sorted(routes),
        related_dependencies=sorted(deps),
        completeness=completeness,
        confirmed_count=confirmed,
        heuristic_count=heuristic,
        unresolved_count=unresolved,
        missing_transitions=missing,
    )


def discover_architecture_flows(
    result: ScanResult, *, max_flows: int = 25
) -> ArchitectureFlowReport:
    """Discover deterministic flows across frontend calls, routes, and entry points."""
    node_map = {n.id: n for n in result.graph.nodes}
    out_adj: dict[str, list[GraphEdge]] = {}
    in_adj: dict[str, list[GraphEdge]] = {}
    for e in result.graph.edges:
        if e.kind not in _FLOW_EDGES:
            continue
        out_adj.setdefault(e.source, []).append(e)
        in_adj.setdefault(e.target, []).append(e)

    for edges in out_adj.values():
        edges.sort(key=lambda x: (x.resolution_status.value, x.kind.value, x.target))
    for edges in in_adj.values():
        edges.sort(key=lambda x: (x.resolution_status.value, x.kind.value, x.source))

    entry_ids: set[str] = set(result.static_analysis.entry_point_callers)
    for m in result.modules:
        if m.is_entry_point:
            entry_ids.add(f"module:{m.path}")
            entry_ids.add(f"file:{m.path}")

    def trace_downstream(
        start_id: str,
        seed_chain: list[tuple[GraphEdge, GraphNode, bool]],
        *,
        max_steps: int = 4,
    ) -> list[tuple[GraphEdge, GraphNode, bool]]:
        chain = list(seed_chain)
        visited = {start_id} | {n.id for _, n, _ in chain}
        curr_id = chain[-1][1].id if chain else start_id

        for _ in range(max_steps):
            candidates: list[GraphEdge] = []
            for v in _peer_variants(curr_id, node_map):
                candidates.extend(out_adj.get(v, ()))
            # Prefer non-external-package calls/imports before external packages
            candidates.sort(
                key=lambda e: (
                    1
                    if node_map.get(e.target)
                    and node_map[e.target].kind in (NodeKind.DEPENDENCY, NodeKind.EXTERNAL_PACKAGE)
                    else 0,
                    0 if e.kind is EdgeKind.CALLS else 1 if e.kind is EdgeKind.IMPORTS else 2,
                    e.target,
                )
            )
            picked: GraphEdge | None = None
            for e in candidates:
                if e.target not in visited and e.target in node_map:
                    picked = e
                    break
            if picked is None:
                break
            nxt = node_map[picked.target]
            visited.add(nxt.id)
            chain.append((picked, nxt, False))
            curr_id = nxt.id
            if nxt.kind in (NodeKind.DEPENDENCY, NodeKind.EXTERNAL_PACKAGE):
                break
        return chain

    flows: list[ArchitectureFlow] = []
    seen_titles: set[str] = set()

    # 1. Frontend API calls -> Backend Route -> Defining Module -> Downstream
    for e in sorted(result.graph.edges, key=lambda x: (x.source, x.target)):
        if e.kind is not EdgeKind.CALLS_API:
            continue
        src = node_map.get(e.source)
        route = node_map.get(e.target)
        if src is None or route is None:
            continue
        chain: list[tuple[GraphEdge, GraphNode, bool]] = [(e, route, False)]
        # Walk backwards across DEFINES_ROUTE to find the backend module/handler defining this route
        route_makers = [ed for ed in in_adj.get(route.id, ()) if ed.kind is EdgeKind.DEFINES_ROUTE]
        if route_makers:
            rm = route_makers[0]
            handler_node = node_map.get(rm.source)
            if handler_node is not None:
                chain.append((rm, handler_node, True))
                chain = trace_downstream(src.id, chain, max_steps=3)
        title = f"{src.label} → {route.label}"
        if title not in seen_titles:
            seen_titles.add(title)
            flows.append(
                _build_flow_from_chain(
                    f"flow:api:{len(flows) + 1}",
                    title,
                    src,
                    chain,
                    entry_ids,
                    node_map,
                )
            )
        if len(flows) >= max_flows:
            break

    # 2. Backend Routes not already covered -> Handler -> Downstream
    covered_routes = {r for f in flows for r in f.related_routes}
    for n in sorted(result.graph.nodes, key=lambda x: x.id):
        if len(flows) >= max_flows:
            break
        if n.kind is not NodeKind.ROUTE or n.id in covered_routes:
            continue
        makers = [ed for ed in in_adj.get(n.id, ()) if ed.kind is EdgeKind.DEFINES_ROUTE]
        if not makers:
            continue
        handler_node = node_map.get(makers[0].source)
        if handler_node is None:
            continue
        chain = trace_downstream(n.id, [(makers[0], handler_node, True)], max_steps=3)
        title = f"Route {n.label}"
        if title not in seen_titles:
            seen_titles.add(title)
            flows.append(
                _build_flow_from_chain(
                    f"flow:route:{len(flows) + 1}",
                    title,
                    n,
                    chain,
                    entry_ids,
                    node_map,
                )
            )

    # 3. Application Entry Points -> Downstream Services / Data Access
    for eid in sorted(entry_ids):
        if len(flows) >= max_flows:
            break
        start_node = node_map.get(eid)
        if start_node is None:
            continue
        chain = trace_downstream(eid, [], max_steps=4)
        if not chain:
            continue
        title = f"Entry {start_node.label} → {chain[-1][1].label}"
        if title not in seen_titles:
            seen_titles.add(title)
            flows.append(
                _build_flow_from_chain(
                    f"flow:entry:{len(flows) + 1}",
                    title,
                    start_node,
                    chain,
                    entry_ids,
                    node_map,
                )
            )

    flows.sort(key=lambda f: (0 if f.completeness == "complete" else 1, -len(f.steps), f.id))
    flows = flows[:max_flows]
    complete_cnt = sum(1 for f in flows if f.completeness == "complete")
    summary = (
        f"Discovered {len(flows)} static architectural flow(s) ({complete_cnt} complete, "
        f"{len(flows) - complete_cnt} partial). Flows reflect static graph evidence, "
        "not guaranteed runtime order."
    )
    return ArchitectureFlowReport(flows=flows, total_flows=len(flows), summary=summary)


def find_component_paths(
    result: ScanResult,
    source_id: str,
    target_id: str,
    *,
    direction: str = "directed",
    max_depth: int = 6,
    max_paths: int = 5,
) -> PathFinderReport:
    """Find bounded simple paths between two validated components."""
    node_map = {n.id: n for n in result.graph.nodes}
    if source_id not in node_map:
        raise ValueError(f"Unknown source component ID: {source_id}")
    if target_id not in node_map:
        raise ValueError(f"Unknown target component ID: {target_id}")
    if direction not in ("directed", "reverse", "both"):
        raise ValueError(f"Invalid direction '{direction}'. Expected directed, reverse, or both.")

    depth_cap = max(1, min(8, int(max_depth)))
    paths_cap = max(1, min(10, int(max_paths)))

    if source_id == target_id:
        n = node_map[source_id]
        return PathFinderReport(
            source_id=source_id,
            target_id=target_id,
            direction=direction,
            max_depth=depth_cap,
            paths=[
                ComponentPath(
                    id="path:self",
                    node_ids=[source_id],
                    labels=[n.label],
                    steps=[],
                )
            ],
            found=True,
            explanation=f"Source and target both refer to {n.label}.",
        )

    out_adj: dict[str, list[GraphEdge]] = {}
    in_adj: dict[str, list[GraphEdge]] = {}
    for e in result.graph.edges:
        if e.kind not in _FLOW_EDGES:
            continue
        out_adj.setdefault(e.source, []).append(e)
        in_adj.setdefault(e.target, []).append(e)

    target_variants = set(_peer_variants(target_id, node_map))
    found_raw: list[list[tuple[str, GraphEdge, bool]]] = []

    # Bounded BFS over simple paths (deterministic ordering)
    queue: deque[tuple[str, list[tuple[str, GraphEdge, bool]]]] = deque()
    for s in _peer_variants(source_id, node_map):
        queue.append((s, []))

    visited_states = 0
    max_states = 4000

    while queue and len(found_raw) < paths_cap and visited_states < max_states:
        curr, trail = queue.popleft()
        visited_states += 1
        if len(trail) >= depth_cap:
            continue

        in_trail = {source_id} | {nid for nid, _, _ in trail}
        neighbors: list[tuple[str, GraphEdge, bool]] = []
        for variant in _peer_variants(curr, node_map):
            if direction in ("directed", "both"):
                for e in out_adj.get(variant, ()):
                    neighbors.append((e.target, e, False))
            if direction in ("reverse", "both"):
                for e in in_adj.get(variant, ()):
                    neighbors.append((e.source, e, True))

        neighbors.sort(
            key=lambda item: (item[1].resolution_status.value, item[0], item[1].kind.value)
        )
        for nxt, edge, is_rev in neighbors:
            if nxt in in_trail or nxt not in node_map:
                continue
            next_trail = [*trail, (nxt, edge, is_rev)]
            if nxt in target_variants:
                found_raw.append(next_trail)
                if len(found_raw) >= paths_cap:
                    break
            else:
                queue.append((nxt, next_trail))

    paths: list[ComponentPath] = []
    for idx, trail in enumerate(found_raw):
        node_ids = [source_id] + [nid for nid, _, _ in trail]
        labels = [node_map[nid].label for nid in node_ids]
        steps: list[PathStep] = []
        confirmed = 0
        heuristic = 0
        unresolved = 0
        prev_id = source_id
        for nid, edge, is_rev in trail:
            st = edge.resolution_status.value
            if st == "confirmed":
                confirmed += 1
            elif st == "heuristic":
                heuristic += 1
            else:
                unresolved += 1
            steps.append(
                PathStep(
                    source_id=prev_id,
                    source_label=node_map[prev_id].label,
                    target_id=nid,
                    target_label=node_map[nid].label,
                    edge_kind=edge.kind.value,
                    direction="reverse" if is_rev else "forward",
                    resolution_status=st,
                    source_location=edge.source_location,
                    explanation=_edge_explanation(edge, node_map),
                )
            )
            prev_id = nid
        paths.append(
            ComponentPath(
                id=f"path:{idx + 1}",
                node_ids=node_ids,
                labels=labels,
                steps=steps,
                confirmed_count=confirmed,
                heuristic_count=heuristic,
                unresolved_count=unresolved,
                is_partial=unresolved > 0,
            )
        )

    paths.sort(key=lambda p: (p.unresolved_count, p.heuristic_count, len(p.steps), p.id))
    src_lbl = node_map[source_id].label
    tgt_lbl = node_map[target_id].label
    if not paths:
        explanation = (
            f"No {direction} static relationship path found between {src_lbl} and {tgt_lbl} "
            f"within {depth_cap} hop(s). Dynamic runtime dispatch or unanalyzed edges "
            "may still exist."
        )
    else:
        explanation = (
            f"Found {len(paths)} static path(s) between {src_lbl} and {tgt_lbl} "
            f"({direction}, max depth {depth_cap})."
        )

    return PathFinderReport(
        source_id=source_id,
        target_id=target_id,
        direction=direction,
        max_depth=depth_cap,
        paths=paths,
        found=len(paths) > 0,
        explanation=explanation,
    )
