"""M14.1 — Deterministic multi-level call chain exploration with cycle & unresolved tracking."""

from __future__ import annotations

import builtins
from collections import deque

from neuroverse.models.common import Confidence
from neuroverse.models.graph import EdgeKind, NodeKind, ResolutionStatus
from neuroverse.models.intelligence import (
    CallChainEdge,
    CallChainNode,
    CallChainPath,
    CallChainReport,
)
from neuroverse.models.result import ScanResult

_PY_BUILTINS: frozenset[str] = frozenset(dir(builtins)) | frozenset(
    {
        "self",
        "cls",
        "super",
        "append",
        "extend",
        "insert",
        "pop",
        "remove",
        "clear",
        "copy",
        "update",
        "get",
        "setdefault",
        "items",
        "keys",
        "values",
        "add",
        "discard",
        "join",
        "split",
        "strip",
        "lstrip",
        "rstrip",
        "lower",
        "upper",
        "replace",
        "startswith",
        "endswith",
        "format",
        "encode",
        "decode",
        "read_text",
        "write_text",
        "read_bytes",
        "write_bytes",
        "model_dump",
        "model_copy",
        "model_validate",
        "isoformat",
        "push",
        "map",
        "filter",
        "reduce",
        "forEach",
        "slice",
        "find",
        "some",
        "every",
        "includes",
        "indexOf",
        "trim",
        "console.log",
        "console.error",
        "console.warn",
        "JSON.stringify",
        "JSON.parse",
        "Object.keys",
        "Object.entries",
        "Object.values",
        "Math.max",
        "Math.min",
        "Math.round",
        "Array.from",
    }
)


def _symbol_node_id(path: str, kind: str, name: str, parent: str | None) -> str:
    if kind == "class":
        return f"class:{path}:{name}"
    if kind == "method" and parent:
        return f"method:{path}:{parent}.{name}"
    return f"func:{path}:{name}"


def _resolve_chain_target(result: ScanResult, target: str) -> str | None:
    nodes = {n.id: n for n in result.graph.nodes}
    if target in nodes:
        return target
    for n in result.graph.nodes:
        if n.path == target and n.kind in (NodeKind.MODULE, NodeKind.FILE):
            return n.id
    low = target.lower()
    for n in result.graph.nodes:
        if n.kind in (NodeKind.FUNCTION, NodeKind.METHOD, NodeKind.ROUTE, NodeKind.CLASS) and (
            n.label.lower() == low or n.id.lower().endswith(f":{low}")
        ):
            return n.id
    for n in result.graph.nodes:
        if low in n.id.lower() or low in n.label.lower():
            return n.id
    return None


def analyze_call_chain(
    result: ScanResult,
    target: str,
    *,
    direction: str = "both",
    max_depth: int = 5,
    include_unresolved: bool = True,
) -> CallChainReport:
    """Trace callers and callees across multiple levels with cycle and unresolved tracking."""
    depth_limit = max(1, min(12, int(max_depth)))
    dir_norm = direction if direction in ("callers", "callees", "both") else "both"
    node_map = {n.id: n for n in result.graph.nodes}
    entry_paths = {m.path for m in result.modules if m.is_entry_point}

    start_id = _resolve_chain_target(result, target)
    if start_id is None:
        return CallChainReport(target=target, direction=dir_norm, max_depth=depth_limit)

    start_node = node_map[start_id]

    # Seed node IDs: handle route -> handler matching line and module/file -> contained callables.
    out_adj: dict[str, list[CallChainEdge]] = {}
    in_adj: dict[str, list[CallChainEdge]] = {}

    # Index functions/methods by (path, line) to connect routes directly to handler functions.
    sym_by_loc: dict[tuple[str, int], str] = {}
    for n in result.graph.nodes:
        if n.kind in (NodeKind.FUNCTION, NodeKind.METHOD) and n.path and n.line:
            sym_by_loc[(n.path, n.line)] = n.id

    def register_edge(edge: CallChainEdge) -> None:
        out_adj.setdefault(edge.source_id, []).append(edge)
        in_adj.setdefault(edge.target_id, []).append(edge)

    resolved_calls_per_sym: dict[str, set[str]] = {}
    for ge in result.graph.edges:
        if ge.kind not in (EdgeKind.CALLS, EdgeKind.CALLS_API, EdgeKind.REFERENCES):
            continue
        src = node_map.get(ge.source)
        tgt = node_map.get(ge.target)
        if src is None or tgt is None:
            continue
        if src.kind not in (
            NodeKind.FUNCTION,
            NodeKind.METHOD,
            NodeKind.ROUTE,
            NodeKind.FILE,
            NodeKind.MODULE,
            NodeKind.API_CALL,
        ):
            continue
        if ge.kind is EdgeKind.REFERENCES and tgt.kind is not NodeKind.CLASS:
            continue
        ev = ge.evidence[0] if ge.evidence else None
        is_rec = ge.source == ge.target
        raw_end = src.attributes.get("end_line")
        edge = CallChainEdge(
            source_id=ge.source,
            target_id=ge.target,
            source_label=src.label,
            target_label=tgt.label,
            path=src.path or (ev.path if ev else None),
            line=src.line or (ev.line if ev else None),
            end_line=raw_end if isinstance(raw_end, int) else src.line,
            resolution_status=ge.resolution_status.value,
            confidence=ge.confidence,
            is_recursive=is_rec,
        )
        register_edge(edge)
        if ge.kind is EdgeKind.CALLS:
            for item in ge.evidence:
                resolved_calls_per_sym.setdefault(ge.source, set()).add(item.detail)

    # Link backend routes to their handler symbol when located on/near the handler line.
    for route in result.api.routes:
        handler_id = sym_by_loc.get((route.file, route.line))
        if handler_id is None:
            for offset in (1, 2, 3):
                handler_id = sym_by_loc.get((route.file, route.line + offset))
                if handler_id:
                    break
        if handler_id and route.id in node_map and handler_id in node_map:
            r_node = node_map[route.id]
            h_node = node_map[handler_id]
            register_edge(
                CallChainEdge(
                    source_id=route.id,
                    target_id=handler_id,
                    source_label=r_node.label,
                    target_label=h_node.label,
                    path=route.file,
                    line=route.line,
                    resolution_status="confirmed",
                    confidence=Confidence.HIGH,
                )
            )

    # Unresolved call sites per symbol from parsed ModuleInfo ASTs.
    unresolved_by_src: dict[str, list[CallChainEdge]] = {}
    for mod in result.modules:
        for sym in mod.symbols:
            if sym.kind.value not in ("function", "method"):
                continue
            sid = _symbol_node_id(mod.path, sym.kind.value, sym.name, sym.parent)
            if sid not in node_map:
                continue
            resolved_details = resolved_calls_per_sym.get(sid, set())
            sym_label = f"{sym.parent}.{sym.name}" if sym.parent else sym.name
            self_call_names = (
                {f"self.{sym.name}", f"cls.{sym.name}", f"this.{sym.name}", sym_label}
                if sym.parent
                else {sym.name}
            )
            for callee in sym.calls:
                if callee in self_call_names:
                    register_edge(
                        CallChainEdge(
                            source_id=sid,
                            target_id=sid,
                            source_label=sym_label,
                            target_label=sym_label,
                            path=mod.path,
                            line=sym.line,
                            end_line=sym.end_line or sym.line,
                            resolution_status="confirmed",
                            confidence=Confidence.HIGH,
                            is_recursive=True,
                        )
                    )
                    continue
                short = callee.rsplit(".", 1)[-1]
                if callee in _PY_BUILTINS or short in _PY_BUILTINS:
                    continue
                if any(f"`{callee}`" in d for d in resolved_details):
                    continue
                uid = f"unresolved:{sid}:{callee}"
                u_edge = CallChainEdge(
                    source_id=sid,
                    target_id=uid,
                    source_label=sym_label,
                    target_label=callee,
                    path=mod.path,
                    line=sym.line,
                    end_line=sym.end_line or sym.line,
                    resolution_status=ResolutionStatus.UNRESOLVED.value,
                    confidence=Confidence.LOW,
                )
                unresolved_by_src.setdefault(sid, []).append(u_edge)

    # Determine initial seeds (if module/file is passed, seed from its callables).
    seed_ids: list[str] = [start_id]
    if start_node.kind in (NodeKind.FILE, NodeKind.MODULE):
        contained_callables = [
            ge.target
            for ge in result.graph.edges
            if ge.kind is EdgeKind.CONTAINS
            and ge.source == start_id
            and ge.target in node_map
            and node_map[ge.target].kind in (NodeKind.FUNCTION, NodeKind.METHOD, NodeKind.ROUTE)
        ]
        if contained_callables:
            seed_ids = contained_callables[:15]

    visited_nodes: dict[str, CallChainNode] = {}
    collected_edges: dict[tuple[str, str, str], CallChainEdge] = {}
    recursive_cycles: list[list[str]] = []
    seen_cycles: set[tuple[str, ...]] = set()
    unresolved_found: list[CallChainEdge] = []

    def add_node_entry(nid: str, depth: int, *, recursive: bool = False) -> None:
        if nid in visited_nodes:
            if recursive:
                visited_nodes[nid] = visited_nodes[nid].model_copy(update={"is_recursive": True})
            return
        gn = node_map.get(nid)
        if gn is None:
            return
        gn_end = gn.attributes.get("end_line")
        visited_nodes[nid] = CallChainNode(
            id=gn.id,
            label=gn.label,
            kind=gn.kind.value,
            path=gn.path,
            line=gn.line,
            end_line=gn_end if isinstance(gn_end, int) else gn.line,
            depth=depth,
            is_recursive=recursive,
            is_entry_point=(gn.path in entry_paths) if gn.path else False,
        )

    for s in seed_ids:
        add_node_entry(s, 0)

    downstream_paths: list[CallChainPath] = []
    upstream_paths: list[CallChainPath] = []

    def _trace(
        roots: list[str],
        adj: dict[str, list[CallChainEdge]],
        *,
        is_downstream: bool,
        path_bucket: list[CallChainPath],
    ) -> None:
        # Track depths via BFS first so shortest distance from seed is recorded accurately.
        q: deque[tuple[str, int]] = deque((r, 0) for r in roots)
        seen_bfs: set[str] = set(roots)
        while q:
            curr, d = q.popleft()
            if d >= depth_limit:
                continue
            for e in adj.get(curr, ()):
                nxt = e.target_id if is_downstream else e.source_id
                collected_edges[(e.source_id, e.target_id, e.resolution_status)] = e
                if e.source_id == e.target_id:
                    add_node_entry(curr, d, recursive=True)
                    cyc_key = (curr, curr)
                    if cyc_key not in seen_cycles:
                        seen_cycles.add(cyc_key)
                        recursive_cycles.append([curr, curr])
                    continue
                add_node_entry(nxt, d + 1 if is_downstream else -(d + 1))
                if nxt not in seen_bfs:
                    seen_bfs.add(nxt)
                    q.append((nxt, d + 1))

        # Enumerate bounded execution paths with strict cycle detection.
        def dfs(curr: str, stack: list[str], has_unresolved: bool) -> None:
            if len(path_bucket) >= 60:
                return
            edges = adj.get(curr, ())
            if len(stack) - 1 >= depth_limit or not edges:
                if len(stack) > 1:
                    seq = list(stack) if is_downstream else list(reversed(stack))
                    path_bucket.append(
                        CallChainPath(
                            steps=seq,
                            labels=[
                                visited_nodes[s].label if s in visited_nodes else s for s in seq
                            ],
                            has_cycle=False,
                            has_unresolved=has_unresolved,
                        )
                    )
                return

            progressed = False
            for e in edges[:15]:
                nxt = e.target_id if is_downstream else e.source_id
                if nxt in stack:
                    idx = stack.index(nxt)
                    cyc = stack[idx:] + [nxt]
                    cyc_ordered = cyc if is_downstream else list(reversed(cyc))
                    key = tuple(cyc_ordered)
                    if key not in seen_cycles:
                        seen_cycles.add(key)
                        recursive_cycles.append(cyc_ordered)
                    for member in cyc:
                        if member in visited_nodes:
                            visited_nodes[member] = visited_nodes[member].model_copy(
                                update={"is_recursive": True}
                            )
                    collected_edges[(e.source_id, e.target_id, e.resolution_status)] = e.model_copy(
                        update={"is_recursive": True}
                    )
                    if len(path_bucket) < 60:
                        seq = stack + [nxt] if is_downstream else list(reversed(stack + [nxt]))
                        path_bucket.append(
                            CallChainPath(
                                steps=seq,
                                labels=[
                                    visited_nodes[s].label if s in visited_nodes else s for s in seq
                                ],
                                has_cycle=True,
                                has_unresolved=has_unresolved,
                            )
                        )
                    continue
                progressed = True
                stack.append(nxt)
                dfs(
                    nxt,
                    stack,
                    has_unresolved or e.resolution_status == ResolutionStatus.UNRESOLVED.value,
                )
                stack.pop()
            if not progressed and len(stack) > 1 and len(path_bucket) < 60:
                seq = list(stack) if is_downstream else list(reversed(stack))
                path_bucket.append(
                    CallChainPath(
                        steps=seq,
                        labels=[visited_nodes[s].label if s in visited_nodes else s for s in seq],
                        has_cycle=False,
                        has_unresolved=has_unresolved,
                    )
                )

        for r in roots[:8]:
            dfs(r, [r], False)

    if dir_norm in ("callees", "both"):
        _trace(seed_ids, out_adj, is_downstream=True, path_bucket=downstream_paths)
    if dir_norm in ("callers", "both"):
        _trace(seed_ids, in_adj, is_downstream=False, path_bucket=upstream_paths)

    if include_unresolved and dir_norm in ("callees", "both"):
        for nid in list(visited_nodes.keys()):
            for u in unresolved_by_src.get(nid, ())[:8]:
                unresolved_found.append(u)
                collected_edges[(u.source_id, u.target_id, u.resolution_status)] = u
                if u.target_id not in visited_nodes:
                    src_node = visited_nodes.get(nid)
                    visited_nodes[u.target_id] = CallChainNode(
                        id=u.target_id,
                        label=u.target_label,
                        kind="unresolved",
                        path=u.path,
                        line=u.line,
                        end_line=u.end_line,
                        depth=(src_node.depth + 1) if src_node else 1,
                    )

    edges_list = sorted(
        collected_edges.values(),
        key=lambda e: (e.resolution_status, e.source_label, e.target_label),
    )
    nodes_list = sorted(visited_nodes.values(), key=lambda n: (abs(n.depth), n.label))
    confirmed_cnt = sum(1 for e in edges_list if e.resolution_status == "confirmed")
    heuristic_cnt = sum(1 for e in edges_list if e.resolution_status == "heuristic")

    return CallChainReport(
        target=start_id,
        target_label=start_node.label,
        direction=dir_norm,
        max_depth=depth_limit,
        nodes=nodes_list,
        edges=edges_list,
        downstream_paths=downstream_paths,
        upstream_paths=upstream_paths,
        recursive_cycles=recursive_cycles,
        unresolved_calls=unresolved_found,
        confirmed_edge_count=confirmed_cnt,
        heuristic_edge_count=heuristic_cnt,
        unresolved_count=len(unresolved_found),
    )
