"""M14.6 — Architecture boundary, layering, subsystem cycle, and coupling analysis."""

from __future__ import annotations

import fnmatch
import hashlib
from collections.abc import Sequence
from pathlib import PurePosixPath

from neuroverse.models.code import ImportResolution, ModuleInfo
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.config import ScanConfig
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.findings import Severity
from neuroverse.models.graph import ArchitectureGraph, EdgeKind
from neuroverse.models.intelligence import (
    BoundaryRule,
    BoundaryViolation,
    BoundaryViolationKind,
    FeatureCluster,
)

# Built-in conservative layering rules when subsystem names are unambiguously layered.
_DEFAULT_BOUNDARY_RULES: tuple[BoundaryRule, ...] = (
    BoundaryRule(
        name="models-independent-of-presentation",
        source_pattern="models",
        forbidden_target_pattern="cli",
        description="Data/domain models should not depend on CLI entrypoint layers.",
        severity=Severity.WARNING,
    ),
    BoundaryRule(
        name="models-independent-of-server",
        source_pattern="models",
        forbidden_target_pattern="server",
        description="Data/domain models should not depend on HTTP/server transport layers.",
        severity=Severity.WARNING,
    ),
    BoundaryRule(
        name="models-independent-of-analyzers",
        source_pattern="models",
        forbidden_target_pattern="analyzers",
        description="Data/domain models should remain independent of analyzer implementations.",
        severity=Severity.WARNING,
    ),
    BoundaryRule(
        name="models-independent-of-ui",
        source_pattern="models",
        forbidden_target_pattern="frontend",
        description="Domain models should not depend on frontend UI code.",
        severity=Severity.WARNING,
    ),
    BoundaryRule(
        name="analyzers-independent-of-cli-server",
        source_pattern="analyzers",
        forbidden_target_pattern="server",
        description="Static analyzers should remain decoupled from HTTP server layers.",
        severity=Severity.WARNING,
    ),
    BoundaryRule(
        name="analyzers-independent-of-cli",
        source_pattern="analyzers",
        forbidden_target_pattern="cli",
        description="Static analyzers should remain decoupled from CLI formatting/commands.",
        severity=Severity.WARNING,
    ),
)


def _bv_id(kind: BoundaryViolationKind, key: str) -> str:
    return f"bnd:{kind.value}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def _subsystem_of(path: str, feature_by_file: dict[str, str]) -> str:
    if path in feature_by_file:
        return feature_by_file[path]
    parts = PurePosixPath(path).parts
    if len(parts) >= 3 and parts[0] in ("src", "app", "packages"):
        if parts[1] == "neuroverse" and len(parts) >= 4:
            return parts[2]
        return parts[1]
    if len(parts) >= 2:
        return parts[0]
    return "root"


def _matches_pattern(subsystem: str, path: str, pattern: str) -> bool:
    pat = pattern.lower()
    sub = subsystem.lower()
    p = path.lower()
    if pat == sub:
        return True
    if fnmatch.fnmatch(sub, pat) or fnmatch.fnmatch(p, pat):
        return True
    parts = PurePosixPath(p).parts
    return pat in parts


def analyze_boundaries(
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    graph: ArchitectureGraph,
    features: Sequence[FeatureCluster],
    config: ScanConfig | None = None,
) -> list[BoundaryViolation]:
    """Detect boundary violations, subsystem cycles, high coupling, and excessive responsibility."""
    cfg = config or ScanConfig()
    violations: list[BoundaryViolation] = []
    seen_ids: set[str] = set()
    file_roles = {f.path: f.role for f in files}

    feature_by_file: dict[str, str] = {}
    for feat in features:
        for fp in feat.file_paths:
            # Prefer specific subfolder over generic bucket when path has multiple parts
            parts = PurePosixPath(fp).parts
            if parts[:2] == ("src", "neuroverse") and len(parts) >= 4:
                feature_by_file[fp] = parts[2]
            else:
                feature_by_file[fp] = feat.name

    def add_violation(v: BoundaryViolation) -> None:
        if v.id not in seen_ids:
            seen_ids.add(v.id)
            violations.append(v)

    active_rules: list[BoundaryRule] = list(_DEFAULT_BOUNDARY_RULES) + list(cfg.boundary_rules)
    if len(cfg.layer_order) >= 2:
        # Lower layer indices may be depended on by higher indices, not vice versa.
        # Convention: ["models", "core", "api", "ui"] -> earlier layers must not import later ones.
        for i, low in enumerate(cfg.layer_order):
            for high in cfg.layer_order[i + 1 :]:
                active_rules.append(
                    BoundaryRule(
                        name=f"layer:{low}-to-{high}",
                        source_pattern=low,
                        forbidden_target_pattern=high,
                        description=(
                            f"Layering rule: '{low}' sits below '{high}' and must not import it."
                        ),
                        severity=Severity.WARNING,
                    )
                )

    mod_by_path = {m.path: m for m in modules}
    subsystem_adj: dict[str, dict[str, tuple[str, int, str]]] = {}

    # 1. Explicit rules, layering violations, and unexpected cross-subsystem private imports
    for mod in modules:
        if file_roles.get(mod.path) is FileRole.TEST:
            continue
        src_sub = _subsystem_of(mod.path, feature_by_file)
        mod_nid = f"module:{mod.path}" if mod.language == "python" else f"file:{mod.path}"

        for imp in mod.imports:
            if imp.resolution is not ImportResolution.INTERNAL or not imp.target_path:
                continue
            if file_roles.get(imp.target_path) is FileRole.TEST:
                continue
            tgt_sub = _subsystem_of(imp.target_path, feature_by_file)
            if src_sub == tgt_sub:
                continue

            # Record cross-subsystem dependency edge
            subsystem_adj.setdefault(src_sub, {}).setdefault(
                tgt_sub, (mod.path, imp.line, imp.statement())
            )

            conf = Confidence.HIGH if imp.confidence is Confidence.HIGH else Confidence.MEDIUM

            # Check explicit & layer rules
            rule_hit = False
            for rule in active_rules:
                if _matches_pattern(src_sub, mod.path, rule.source_pattern) and _matches_pattern(
                    tgt_sub, imp.target_path, rule.forbidden_target_pattern
                ):
                    rule_hit = True
                    vid = _bv_id(
                        BoundaryViolationKind.LAYERING_VIOLATION,
                        f"{rule.name}:{mod.path}:{imp.target_path}",
                    )
                    add_violation(
                        BoundaryViolation(
                            id=vid,
                            kind=BoundaryViolationKind.LAYERING_VIOLATION,
                            title=f"Layering rule `{rule.name}`: {src_sub} -> {tgt_sub}",
                            message=(
                                f"`{mod.path}` imports `{imp.target_path}` ({rule.description})"
                            ),
                            source_subsystem=src_sub,
                            target_subsystem=tgt_sub,
                            node_id=mod_nid,
                            path=mod.path,
                            line=imp.line,
                            severity=rule.severity,
                            confidence=conf,
                            evidence=[
                                Evidence(
                                    analyzer="boundary-analysis",
                                    kind=EvidenceKind.AST,
                                    path=mod.path,
                                    line=imp.line,
                                    detail=f"`{imp.statement()}` -> `{imp.target_path}`",
                                    confidence=conf,
                                )
                            ],
                        )
                    )

            # Check private symbol imports across subsystem boundaries
            if (
                not rule_hit
                and imp.name
                and imp.name.startswith("_")
                and not imp.name.startswith("__")
            ):
                vid = _bv_id(
                    BoundaryViolationKind.CROSS_SUBSYSTEM,
                    f"priv:{mod.path}:{imp.target_path}:{imp.name}",
                )
                add_violation(
                    BoundaryViolation(
                        id=vid,
                        kind=BoundaryViolationKind.CROSS_SUBSYSTEM,
                        title=f"Cross-subsystem private import: {src_sub} -> {tgt_sub}",
                        message=(
                            f"`{mod.path}` imports private symbol `{imp.name}` across subsystem "
                            f"boundary from `{imp.target_path}`."
                        ),
                        source_subsystem=src_sub,
                        target_subsystem=tgt_sub,
                        node_id=mod_nid,
                        path=mod.path,
                        line=imp.line,
                        severity=Severity.WARNING,
                        confidence=conf,
                        evidence=[
                            Evidence(
                                analyzer="boundary-analysis",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=imp.line,
                                detail=imp.statement(),
                                confidence=conf,
                            )
                        ],
                    )
                )

    # 2. Circular subsystem relationships via Tarjan SCC
    subs = sorted(set(subsystem_adj.keys()) | {t for ds in subsystem_adj.values() for t in ds})
    idx_c = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    st: list[str] = []
    on_st: set[str] = set()

    def scc_walk(v: str) -> None:
        nonlocal idx_c
        indices[v] = idx_c
        lowlink[v] = idx_c
        idx_c += 1
        st.append(v)
        on_st.add(v)
        for w in sorted(subsystem_adj.get(v, {})):
            if w not in indices:
                scc_walk(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_st:
                lowlink[v] = min(lowlink[v], indices[w])
        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = st.pop()
                on_st.remove(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) >= 2:
                comp_sorted = sorted(comp)
                comp_set = set(comp_sorted)
                sample = next(
                    (
                        (s, t, meta)
                        for s in comp_sorted
                        for t, meta in subsystem_adj.get(s, {}).items()
                        if t in comp_set
                    ),
                    None,
                )
                sample_path, sample_line, sample_stmt = sample[2] if sample else ("", None, "")
                vid = _bv_id(BoundaryViolationKind.CIRCULAR_SUBSYSTEM, "|".join(comp_sorted))
                add_violation(
                    BoundaryViolation(
                        id=vid,
                        kind=BoundaryViolationKind.CIRCULAR_SUBSYSTEM,
                        title=f"Circular subsystem dependency ({len(comp_sorted)} subsystems)",
                        message=(
                            "Mutually dependent subsystems form a cycle: "
                            + " <-> ".join(comp_sorted)
                        ),
                        source_subsystem=comp_sorted[0],
                        target_subsystem=comp_sorted[1],
                        node_id=(f"dir:{comp_sorted[0]}" if comp_sorted[0] != "root" else "repo"),
                        path=sample_path,
                        line=sample_line,
                        severity=Severity.WARNING,
                        confidence=Confidence.HIGH,
                        evidence=[
                            Evidence(
                                analyzer="boundary-analysis",
                                kind=EvidenceKind.AST,
                                path=sample_path or None,
                                line=sample_line,
                                detail=f"cycle {', '.join(comp_sorted)} via `{sample_stmt}`",
                                confidence=Confidence.HIGH,
                            )
                        ],
                    )
                )

    for s in subs:
        if s not in indices:
            scc_walk(s)

    # 3. Highly coupled modules & 4. Modules with excessive responsibility
    in_mod: dict[str, set[str]] = {}
    out_mod: dict[str, set[str]] = {}
    for edge in graph.edges:
        if edge.kind is EdgeKind.IMPORTS and edge.source != edge.target:
            out_mod.setdefault(edge.source, set()).add(edge.target)
            in_mod.setdefault(edge.target, set()).add(edge.source)

    for nid in sorted(set(in_mod.keys()) | set(out_mod.keys())):
        fan_in = len(in_mod.get(nid, set()))
        fan_out = len(out_mod.get(nid, set()))
        total_coupling = fan_in + fan_out
        if total_coupling >= 10 or (fan_in >= 4 and fan_out >= 4):
            path = nid.split(":", 1)[1] if ":" in nid else nid
            if file_roles.get(path) is FileRole.TEST:
                continue
            add_violation(
                BoundaryViolation(
                    id=_bv_id(BoundaryViolationKind.HIGHLY_COUPLED, nid),
                    kind=BoundaryViolationKind.HIGHLY_COUPLED,
                    title=f"Highly coupled module ({total_coupling} internal links)",
                    message=(
                        f"`{path}` has {fan_in} incoming and {fan_out} outgoing module "
                        f"dependencies (total coupling {total_coupling})."
                    ),
                    source_subsystem=_subsystem_of(path, feature_by_file),
                    node_id=nid,
                    path=path,
                    line=1,
                    severity=Severity.WARNING if total_coupling >= 14 else Severity.INFO,
                    confidence=Confidence.HIGH,
                    evidence=[
                        Evidence(
                            analyzer="boundary-analysis",
                            kind=EvidenceKind.AST,
                            path=path,
                            line=1,
                            detail=f"fan_in={fan_in}, fan_out={fan_out}",
                            confidence=Confidence.HIGH,
                        )
                    ],
                )
            )

    for path, mod in mod_by_path.items():
        if file_roles.get(path) is FileRole.TEST:
            continue
        sym_cnt = len(mod.symbols)
        internal_out = len(
            {
                i.target_path
                for i in mod.imports
                if i.resolution is ImportResolution.INTERNAL and i.target_path
            }
        )
        if sym_cnt >= 16 or (sym_cnt >= 12 and (mod.line_count or 0) >= 350 and internal_out >= 5):
            nid = f"module:{path}" if mod.language == "python" else f"file:{path}"
            add_violation(
                BoundaryViolation(
                    id=_bv_id(BoundaryViolationKind.EXCESSIVE_RESPONSIBILITY, path),
                    kind=BoundaryViolationKind.EXCESSIVE_RESPONSIBILITY,
                    title=f"High responsibility module ({sym_cnt} symbols)",
                    message=(
                        f"`{path}` defines {sym_cnt} symbols across {mod.line_count or '?'} lines "
                        f"with {internal_out} internal module dependencies."
                    ),
                    source_subsystem=_subsystem_of(path, feature_by_file),
                    node_id=nid,
                    path=path,
                    line=1,
                    severity=Severity.INFO if sym_cnt < 22 else Severity.WARNING,
                    confidence=Confidence.MEDIUM,
                    evidence=[
                        Evidence(
                            analyzer="boundary-analysis",
                            kind=EvidenceKind.AST,
                            path=path,
                            line=1,
                            detail=(
                                f"{sym_cnt} symbols, {mod.line_count or '?'}L, "
                                f"{internal_out} imports"
                            ),
                            confidence=Confidence.MEDIUM,
                        )
                    ],
                )
            )

    sev_rank = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
    violations.sort(key=lambda v: (sev_rank[v.severity], v.kind.value, v.path))
    return violations
