"""Internal/external dependency analysis, cycle detection, and findings."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from neuroverse.models.code import ImportResolution, ModuleInfo
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem
from neuroverse.models.findings import Finding, FindingKind, Severity
from neuroverse.models.intelligence import (
    CircularDependency,
    CycleEdge,
    StronglyConnectedComponent,
)
from neuroverse.names import KNOWN_IMPORT_TO_DISTRIBUTION, normalize_python_name


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def _internal_import_edges(
    modules: Sequence[ModuleInfo],
) -> tuple[dict[str, str], dict[str, list[CycleEdge]]]:
    """Build language-tagged node prefix map and internal adjacency with import evidence."""
    lang_by_path = {m.path: m.language for m in modules}
    edge_map: dict[tuple[str, str], CycleEdge] = {}
    adj: dict[str, list[CycleEdge]] = {}

    for mod in modules:
        for imp in mod.imports:
            if imp.resolution is not ImportResolution.INTERNAL or not imp.target_path:
                continue
            if imp.target_path == mod.path:
                continue
            status = (
                "confirmed"
                if imp.confidence is Confidence.HIGH and not imp.is_dynamic
                else "heuristic"
            )
            key = (mod.path, imp.target_path)
            cand = CycleEdge(
                source=mod.path,
                target=imp.target_path,
                line=imp.line,
                statement=imp.statement(),
                resolution_status=status,
                confidence=imp.confidence,
            )
            prev = edge_map.get(key)
            if prev is None or (prev.resolution_status != "confirmed" and status == "confirmed"):
                edge_map[key] = cand

    for src in sorted({k[0] for k in edge_map}):
        edges = sorted(
            [e for (s, _), e in edge_map.items() if s == src],
            key=lambda e: e.target,
        )
        adj[src] = edges
    return lang_by_path, adj


def _node_id_for(path: str, lang_by_path: dict[str, str]) -> str:
    return f"module:{path}" if lang_by_path.get(path, "python") == "python" else f"file:{path}"


def detect_circular_dependencies(modules: Sequence[ModuleInfo]) -> list[CircularDependency]:
    """Find elementary cycles in the internal module import graph with per-edge provenance."""
    lang_by_path, edge_adj = _internal_import_edges(modules)
    adj: dict[str, list[str]] = {src: [e.target for e in es] for src, es in edge_adj.items()}
    edge_lookup: dict[tuple[str, str], CycleEdge] = {
        (e.source, e.target): e for es in edge_adj.values() for e in es
    }

    seen_canonical: set[tuple[str, ...]] = set()
    cycles: list[CircularDependency] = []

    def canonical(cyc: list[str]) -> tuple[str, ...]:
        min_idx = min(range(len(cyc)), key=lambda i: cyc[i])
        return tuple(cyc[min_idx:] + cyc[:min_idx])

    def dfs(curr: str, root: str, stack: list[str], on_stack: set[str]) -> None:
        if len(cycles) >= 50:
            return
        for nxt in adj.get(curr, ()):
            if nxt == root and len(stack) >= 2:
                canon = canonical(stack)
                if canon not in seen_canonical:
                    seen_canonical.add(canon)
                    closed = [*canon, canon[0]]
                    cyc_edges = [
                        edge_lookup[(closed[i], closed[i + 1])]
                        for i in range(len(canon))
                        if (closed[i], closed[i + 1]) in edge_lookup
                    ]
                    all_confirmed = bool(cyc_edges) and all(
                        e.resolution_status == "confirmed" for e in cyc_edges
                    )
                    nids: list[str] = []
                    for p in canon:
                        nids.append(_node_id_for(p, lang_by_path))
                        file_id = f"file:{p}"
                        if file_id not in nids:
                            nids.append(file_id)
                    cycles.append(
                        CircularDependency(
                            cycle=closed,
                            node_ids=nids,
                            edges=cyc_edges,
                            all_confirmed=all_confirmed,
                        )
                    )
            elif nxt not in on_stack and nxt > root and len(stack) < 12:
                on_stack.add(nxt)
                stack.append(nxt)
                dfs(nxt, root, stack, on_stack)
                stack.pop()
                on_stack.remove(nxt)

    for start in sorted(adj):
        dfs(start, start, [start], {start})

    return cycles


def detect_strongly_connected_components(
    modules: Sequence[ModuleInfo],
) -> list[StronglyConnectedComponent]:
    """Identify strongly connected components (size >= 2) using Tarjan's algorithm."""
    lang_by_path, edge_adj = _internal_import_edges(modules)
    vertices = sorted(set(edge_adj.keys()) | {e.target for es in edge_adj.values() for e in es})

    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    sccs_raw: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index_counter
        indices[v] = index_counter
        lowlink[v] = index_counter
        index_counter += 1
        stack.append(v)
        on_stack.add(v)

        for e in edge_adj.get(v, ()):
            w = e.target
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) >= 2:
                sccs_raw.append(sorted(comp))

    for v in vertices:
        if v not in indices:
            strongconnect(v)

    sccs_raw.sort(key=lambda c: (-len(c), c[0]))
    out: list[StronglyConnectedComponent] = []
    for comp in sccs_raw:
        comp_set = set(comp)
        comp_edges = [e for s in comp for e in edge_adj.get(s, ()) if e.target in comp_set]
        nids = [_node_id_for(p, lang_by_path) for p in comp]
        all_conf = bool(comp_edges) and all(e.resolution_status == "confirmed" for e in comp_edges)
        out.append(
            StronglyConnectedComponent(
                id=_stable_id("scc", "|".join(comp)),
                modules=comp,
                node_ids=nids,
                edge_count=len(comp_edges),
                edges=comp_edges,
                all_confirmed=all_conf,
            )
        )
    return out


def analyze_dependencies(
    modules: Sequence[ModuleInfo],
    dependencies: Sequence[DependencyDecl],
) -> tuple[list[CircularDependency], list[str], list[str], list[Finding]]:
    """Analyze internal cycles, unresolved imports, and undeclared external packages."""
    cycles = detect_circular_dependencies(modules)
    declared_py = {
        d.normalized_name for d in dependencies if d.ecosystem is DependencyEcosystem.PYTHON
    }

    findings: list[Finding] = []
    unresolved_list: list[str] = []
    undeclared_list: list[str] = []

    for cyc in cycles:
        chain = " -> ".join(cyc.cycle)
        findings.append(
            Finding(
                id=_stable_id(FindingKind.CIRCULAR_DEPENDENCY.value, chain),
                kind=FindingKind.CIRCULAR_DEPENDENCY,
                severity=Severity.WARNING,
                title=f"Circular dependency ({len(cyc.cycle) - 1} modules)",
                message=f"Internal import cycle detected: {chain}",
                confidence=Confidence.HIGH,
                node_ids=cyc.node_ids,
                evidence=[
                    Evidence(
                        analyzer="dependency-intelligence",
                        kind=EvidenceKind.AST,
                        path=cyc.cycle[0],
                        detail=chain,
                        confidence=Confidence.HIGH,
                    )
                ],
            )
        )

    seen_undeclared: set[tuple[str, str]] = set()
    for mod in modules:
        if mod.language != "python":
            continue
        for imp in mod.imports:
            if imp.resolution is ImportResolution.UNRESOLVED:
                stmt = imp.statement()
                unresolved_list.append(f"{mod.path}:{imp.line}: {stmt}")
                findings.append(
                    Finding(
                        id=_stable_id(FindingKind.UNRESOLVED_IMPORT.value, f"{mod.path}:{stmt}"),
                        kind=FindingKind.UNRESOLVED_IMPORT,
                        severity=Severity.WARNING,
                        title=f"Unresolved internal import in {mod.path}",
                        message=f"Could not resolve `{stmt}` to a repository module.",
                        confidence=imp.confidence,
                        node_ids=[f"module:{mod.path}", f"file:{mod.path}"],
                        evidence=[
                            Evidence(
                                analyzer="dependency-intelligence",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=imp.line,
                                detail=stmt,
                                confidence=imp.confidence,
                            )
                        ],
                    )
                )
            elif imp.resolution is ImportResolution.EXTERNAL and imp.top_level:
                dist = KNOWN_IMPORT_TO_DISTRIBUTION.get(
                    imp.top_level.lower(), normalize_python_name(imp.top_level)
                )
                if declared_py and dist not in declared_py:
                    key = (mod.path, dist)
                    if key not in seen_undeclared:
                        seen_undeclared.add(key)
                        undeclared_list.append(f"{mod.path}: {dist}")
                        findings.append(
                            Finding(
                                id=_stable_id(
                                    FindingKind.UNDECLARED_DEPENDENCY.value, f"{mod.path}:{dist}"
                                ),
                                kind=FindingKind.UNDECLARED_DEPENDENCY,
                                severity=Severity.INFO,
                                title=f"External import `{dist}` not in Python manifest",
                                message=f"`{mod.path}` imports `{imp.top_level}` (`{dist}`), "
                                "which was not found in scanned Python manifests.",
                                confidence=Confidence.MEDIUM,
                                node_ids=[
                                    f"module:{mod.path}",
                                    f"ext:python:{normalize_python_name(imp.top_level)}",
                                ],
                                evidence=[
                                    Evidence(
                                        analyzer="dependency-intelligence",
                                        kind=EvidenceKind.AST,
                                        path=mod.path,
                                        line=imp.line,
                                        detail=imp.statement(),
                                        confidence=Confidence.MEDIUM,
                                    )
                                ],
                            )
                        )

    return cycles, sorted(set(undeclared_list)), sorted(set(unresolved_list)), findings
