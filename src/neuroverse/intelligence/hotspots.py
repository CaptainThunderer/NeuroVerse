"""M14.5 — Deterministic code hotspot scoring from measurable structural indicators."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from neuroverse.models.code import ImportResolution, ModuleInfo, ParseStatus
from neuroverse.models.findings import Severity
from neuroverse.models.graph import ArchitectureGraph, EdgeKind, ResolutionStatus
from neuroverse.models.intelligence import (
    ComplexityMetric,
    HotspotBreakdown,
    HotspotEntry,
    StronglyConnectedComponent,
)


def _hotspot_id(node_id: str) -> str:
    return f"hotspot:{hashlib.sha256(node_id.encode('utf-8')).hexdigest()[:12]}"


def compute_hotspots(
    modules: Sequence[ModuleInfo],
    graph: ArchitectureGraph,
    complexity_metrics: Sequence[ComplexityMetric],
    sccs: Sequence[StronglyConnectedComponent],
    *,
    limit: int = 100,
) -> list[HotspotEntry]:
    """Rank modules by deterministic structural concentration and coupling indicators.

    Note: The score represents structural concentration/complexity/coupling and is NOT a runtime
    performance benchmark or defect probability prediction.
    """
    mod_by_nid: dict[str, ModuleInfo] = {}
    for mod in modules:
        if mod.parse_status is not ParseStatus.PARSED:
            continue
        nid = f"module:{mod.path}" if mod.language == "python" else f"file:{mod.path}"
        mod_by_nid[nid] = mod

    node_to_mod_nid: dict[str, str] = {}
    for n in graph.nodes:
        if n.path:
            py_nid = f"module:{n.path}"
            file_nid = f"file:{n.path}"
            if py_nid in mod_by_nid:
                node_to_mod_nid[n.id] = py_nid
            elif file_nid in mod_by_nid:
                node_to_mod_nid[n.id] = file_nid

    in_deps: dict[str, set[str]] = {}
    out_deps: dict[str, set[str]] = {}
    call_rels: dict[str, int] = {}
    unresolved_rels: dict[str, int] = {}

    for edge in graph.edges:
        if edge.kind is EdgeKind.CONTAINS:
            continue
        src_mod = node_to_mod_nid.get(edge.source)
        tgt_mod = node_to_mod_nid.get(edge.target)
        if edge.kind in (
            EdgeKind.IMPORTS,
            EdgeKind.CALLS_API,
            EdgeKind.INHERITS,
            EdgeKind.REFERENCES,
        ):
            if tgt_mod and src_mod != tgt_mod:
                in_deps.setdefault(tgt_mod, set()).add(edge.source)
            if src_mod and src_mod != tgt_mod:
                out_deps.setdefault(src_mod, set()).add(edge.target)
        elif edge.kind is EdgeKind.IMPORTS_PACKAGE and src_mod:
            out_deps.setdefault(src_mod, set()).add(edge.target)

        if edge.kind in (EdgeKind.CALLS, EdgeKind.CALLS_API):
            if src_mod:
                call_rels[src_mod] = call_rels.get(src_mod, 0) + 1
            if tgt_mod and tgt_mod != src_mod:
                call_rels[tgt_mod] = call_rels.get(tgt_mod, 0) + 1

        if src_mod and edge.resolution_status is ResolutionStatus.UNRESOLVED:
            unresolved_rels[src_mod] = unresolved_rels.get(src_mod, 0) + 1

    cycle_counts: dict[str, int] = {}
    for scc in sccs:
        for mp in scc.modules:
            for prefix in ("module:", "file:"):
                cand = prefix + mp
                if cand in mod_by_nid:
                    cycle_counts[cand] = cycle_counts.get(cand, 0) + 1

    max_cc_by_mod: dict[str, int | None] = {}
    struct_by_mod: dict[str, float | None] = {}
    for cm in complexity_metrics:
        key = f"module:{cm.path}" if cm.language == "python" else f"file:{cm.path}"
        if key not in mod_by_nid:
            continue
        if cm.kind == "module":
            struct_by_mod[key] = cm.structural_complexity
        if cm.cyclomatic_complexity is not None:
            prev = max_cc_by_mod.get(key)
            max_cc_by_mod[key] = (
                cm.cyclomatic_complexity if prev is None else max(prev, cm.cyclomatic_complexity)
            )

    raw_entries: list[HotspotEntry] = []
    for nid, mod in mod_by_nid.items():
        inc = len(in_deps.get(nid, set()))
        out = len(out_deps.get(nid, set()))
        calls = call_rels.get(nid, 0)
        cyc = cycle_counts.get(nid, 0)
        unres = unresolved_rels.get(nid, 0) + sum(
            1
            for imp in mod.imports
            if imp.resolution in (ImportResolution.UNRESOLVED, ImportResolution.AMBIGUOUS)
        )
        max_cc = max_cc_by_mod.get(nid)
        struct = struct_by_mod.get(nid)
        sym_cnt = len(mod.symbols)

        # Deterministic bounded structural score (0..100).
        raw_points = (
            min(22.0, inc * 2.5)
            + min(14.0, out * 1.4)
            + min(18.0, calls * 1.2)
            + (min(20.0, max_cc * 1.5) if max_cc is not None else 0.0)
            + min(12.0, cyc * 6.0)
            + min(10.0, sym_cnt * 0.5)
            + min(8.0, unres * 2.0)
        )
        score = round(min(100.0, raw_points), 1)
        if score <= 0.0:
            continue

        explanations: list[str] = []
        if inc:
            explanations.append(f"{inc} incoming cross-module dependency/reference(s)")
        if out:
            explanations.append(f"{out} outgoing import/package dependencies")
        if calls:
            explanations.append(f"{calls} call relationship edge(s)")
        if max_cc is not None:
            explanations.append(f"max cyclomatic complexity {max_cc}")
        if cyc:
            explanations.append(f"participates in {cyc} dependency SCC(s)")
        if sym_cnt:
            explanations.append(f"{sym_cnt} declared symbol(s)")
        if unres:
            explanations.append(f"{unres} unresolved import/call link(s)")

        sev = (
            Severity.ERROR
            if score >= 65.0
            else Severity.WARNING
            if score >= 35.0
            else Severity.INFO
        )
        raw_entries.append(
            HotspotEntry(
                id=_hotspot_id(nid),
                node_id=nid,
                name=mod.name,
                kind="module" if mod.language == "python" else "file",
                path=mod.path,
                line=1,
                score=score,
                rank=1,
                severity=sev,
                indicators=HotspotBreakdown(
                    incoming_dependencies=inc,
                    outgoing_dependencies=out,
                    call_relationships=calls,
                    max_cyclomatic=max_cc,
                    structural_complexity=struct,
                    cycle_participations=cyc,
                    symbol_count=sym_cnt,
                    unresolved_relationships=unres,
                ),
                explanations=explanations,
            )
        )

    raw_entries.sort(key=lambda h: (-h.score, -(h.indicators.max_cyclomatic or 0), h.path))
    ranked = [
        entry.model_copy(update={"rank": idx})
        for idx, entry in enumerate(raw_entries[:limit], start=1)
    ]
    return ranked
