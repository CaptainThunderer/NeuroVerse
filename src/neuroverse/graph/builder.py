"""Builds the evidence-backed architecture graph from analysis results.

Rules enforced here: every edge carries at least one :class:`Evidence`; node health is
``unknown`` unless a warning-level finding applies (then ``warning``), never ``healthy``;
nothing is added unless an analyzer observed it.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath

from neuroverse.errors import GraphIntegrityError
from neuroverse.models.code import ImportInfo, ImportResolution, ModuleInfo, SymbolKind
from neuroverse.models.common import (
    Confidence,
    Evidence,
    EvidenceKind,
    HealthStatus,
    Provenance,
    strongest,
)
from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem
from neuroverse.models.files import FileInfo
from neuroverse.models.findings import Finding, Severity
from neuroverse.models.graph import (
    ArchitectureGraph,
    EdgeKind,
    GraphEdge,
    GraphNode,
    NodeKind,
    ResolutionStatus,
)
from neuroverse.models.result import FrameworkDetection
from neuroverse.models.routes import ApiIntelligence, MatchStatus
from neuroverse.names import KNOWN_IMPORT_TO_DISTRIBUTION, normalize_python_name

ANALYZER = "graph-builder"
REPO_ID = "repo"


def validate_graph(graph: ArchitectureGraph) -> list[str]:
    """Return a list of integrity problems (empty if the graph is sound)."""
    problems: list[str] = []
    node_ids: set[str] = set()
    for node in graph.nodes:
        if node.id in node_ids:
            problems.append(f"duplicate node id: {node.id}")
        node_ids.add(node.id)
    edge_ids: set[str] = set()
    for edge in graph.edges:
        if edge.id in edge_ids:
            problems.append(f"duplicate edge id: {edge.id}")
        edge_ids.add(edge.id)
        if edge.source not in node_ids:
            problems.append(f"edge {edge.id} has unknown source {edge.source}")
        if edge.target not in node_ids:
            problems.append(f"edge {edge.id} has unknown target {edge.target}")
        if edge.source == edge.target:
            problems.append(f"edge {edge.id} is a self-loop")
        if not edge.evidence:
            problems.append(f"edge {edge.id} has no evidence")
    return problems


def _edge(
    kind: EdgeKind,
    source: str,
    target: str,
    evidence: list[Evidence],
    *,
    resolution_status: ResolutionStatus = ResolutionStatus.CONFIRMED,
) -> GraphEdge:
    first = evidence[0]
    src_loc = f"{first.path}:{first.line}" if first.path and first.line else first.path
    return GraphEdge(
        id=f"{kind.value}:{source}->{target}",
        kind=kind,
        source=source,
        target=target,
        confidence=strongest([e.confidence for e in evidence]),
        resolution_status=resolution_status,
        source_location=src_loc,
        evidence=evidence,
    )


def _dir_id(path: str) -> str:
    return f"dir:{path}"


def build_graph(
    repository_name: str,
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    dependencies: Sequence[DependencyDecl],
    frameworks: Sequence[FrameworkDetection],
    api: ApiIntelligence | None = None,
    findings: Sequence[Finding] = (),
    locked_packages: Sequence[tuple[str, str, str, str, str, int | None]] = (),
) -> ArchitectureGraph:
    nodes: dict[str, GraphNode] = {}
    edges: dict[str, GraphEdge] = {}

    def add_node(node: GraphNode) -> None:
        nodes.setdefault(node.id, node)

    def add_edge(edge: GraphEdge) -> None:
        existing = edges.get(edge.id)
        if existing is None:
            edges[edge.id] = edge
            return
        merged = [*existing.evidence, *edge.evidence]
        edges[edge.id] = _edge(edge.kind, edge.source, edge.target, merged)

    add_node(GraphNode(id=REPO_ID, kind=NodeKind.REPOSITORY, label=repository_name, path=""))
    module_by_path = {m.path: m for m in modules}

    # --- containment: directories, files and Python modules --------------------------
    def contain(parent: str, child: str, child_path: str, what: str) -> None:
        add_edge(
            _edge(
                EdgeKind.CONTAINS,
                parent,
                child,
                [
                    Evidence(
                        analyzer=ANALYZER,
                        kind=EvidenceKind.FILESYSTEM,
                        path=child_path,
                        detail=f"{what} exists in its parent directory.",
                    )
                ],
            )
        )

    for file in files:
        pure = PurePosixPath(file.path)
        parent_id = REPO_ID
        for depth in range(1, len(pure.parts)):
            dir_path = "/".join(pure.parts[:depth])
            dir_node_id = _dir_id(dir_path)
            if dir_node_id not in nodes:
                add_node(
                    GraphNode(id=dir_node_id, kind=NodeKind.DIRECTORY, label=pure.parts[depth - 1],
                              path=dir_path)
                )  # fmt: skip
                contain(parent_id, dir_node_id, dir_path, "Directory")
            parent_id = dir_node_id

        module = module_by_path.get(file.path)
        attrs: dict[str, str | int | float | bool | None] = {
            "language": file.language,
            "role": file.role.value,
            "size_bytes": file.size_bytes,
        }
        if module is not None and module.language == "python":
            node_id = f"module:{file.path}"
            attrs.update(
                module_name=module.name,
                is_package=module.is_package,
                is_entry_point=module.is_entry_point,
                parse_status=module.parse_status.value,
            )
            kind = NodeKind.MODULE
        else:
            node_id = f"file:{file.path}"
            if module is not None:
                attrs.update(
                    module_name=module.name,
                    parse_status=module.parse_status.value,
                )
            kind = NodeKind.FILE
        add_node(
            GraphNode(id=node_id, kind=kind, label=pure.name, path=file.path, attributes=attrs)
        )
        contain(parent_id, node_id, file.path, "File")

    # --- declared dependencies --------------------------------------------------------
    declared: dict[tuple[str, str], str] = {}  # (ecosystem, normalized) -> node id
    for decl in dependencies:
        key = (decl.ecosystem.value, decl.normalized_name)
        dep_id = f"dep:{decl.ecosystem.value}:{decl.normalized_name}"
        declared[key] = dep_id
        add_node(
            GraphNode(
                id=dep_id,
                kind=NodeKind.DEPENDENCY,
                label=decl.name,
                attributes={"ecosystem": decl.ecosystem.value, "declared": True},
            )
        )
        manifest_id = f"file:{decl.source_path}"
        if manifest_id in nodes:
            detail = f"Declared as {decl.scope.value} dependency"
            if decl.group:
                detail += f" (group '{decl.group}')"
            if decl.version_spec:
                detail += f" with spec '{decl.version_spec}'"
            add_edge(
                _edge(
                    EdgeKind.DECLARES,
                    manifest_id,
                    dep_id,
                    [
                        Evidence(
                            analyzer="manifests",
                            kind=EvidenceKind.MANIFEST,
                            path=decl.source_path,
                            line=decl.line,
                            detail=detail + ".",
                        )
                    ],
                )
            )

    # --- locked dependencies (lockfile -> dependency, distinct from DECLARES) ---------
    seen_lock_edges: set[tuple[str, str]] = set()
    for eco_val, pkg_name, pkg_ver, lock_path, pkg_scope, lock_line in locked_packages:
        norm = normalize_python_name(pkg_name) if eco_val == "python" else pkg_name.lower()
        dep_id = f"dep:{eco_val}:{norm}"
        is_direct = (eco_val, norm) in declared
        add_node(
            GraphNode(
                id=dep_id,
                kind=NodeKind.DEPENDENCY,
                label=pkg_name,
                attributes={
                    "ecosystem": eco_val,
                    "declared": is_direct,
                    "locked": True,
                    "locked_version": pkg_ver,
                    "relationship": "direct" if is_direct else "transitive",
                },
            )
        )
        lock_file_id = f"file:{lock_path}"
        pair = (lock_file_id, dep_id)
        if lock_file_id in nodes and pair not in seen_lock_edges:
            seen_lock_edges.add(pair)
            add_edge(
                _edge(
                    EdgeKind.LOCKS,
                    lock_file_id,
                    dep_id,
                    [
                        Evidence(
                            analyzer="lockfiles",
                            kind=EvidenceKind.MANIFEST,
                            path=lock_path,
                            line=lock_line,
                            detail=(
                                f"Locked {pkg_scope} version '{pkg_ver}' "
                                f"({'direct' if is_direct else 'transitive'})."
                            ),
                            confidence=Confidence.HIGH,
                            extraction_method="lockfile",
                            provenance=Provenance.STATIC,
                        )
                    ],
                    resolution_status=ResolutionStatus.CONFIRMED,
                )
            )

    # --- imports -----------------------------------------------------------------------
    def package_node(imp: ImportInfo) -> tuple[str, Confidence] | None:
        top = imp.top_level
        if top is None:
            return None
        py = DependencyEcosystem.PYTHON.value
        direct = declared.get((py, normalize_python_name(top)))
        if direct:
            return direct, Confidence.HIGH
        mapped_name = KNOWN_IMPORT_TO_DISTRIBUTION.get(top)
        if mapped_name:
            mapped = declared.get((py, normalize_python_name(mapped_name)))
            if mapped:
                return mapped, Confidence.MEDIUM
        ext_id = f"ext:{py}:{top}"
        add_node(
            GraphNode(
                id=ext_id,
                kind=NodeKind.EXTERNAL_PACKAGE,
                label=top,
                attributes={"ecosystem": py, "declared": False},
            )
        )
        return ext_id, Confidence.HIGH

    def _mod_node_id(mod: ModuleInfo) -> str:
        return f"module:{mod.path}" if mod.language == "python" else f"file:{mod.path}"

    for module in modules:
        source_id = _mod_node_id(module)
        if source_id not in nodes:
            continue
        eco = (
            DependencyEcosystem.PYTHON.value
            if module.language == "python"
            else DependencyEcosystem.NPM.value
        )
        for imp in module.imports:
            is_py = module.language == "python"
            is_js = module.language in ("javascript", "typescript")
            imp_analyzer = (
                "python-imports" if is_py else ("js-ts-ast" if is_js else "polyglot-structural")
            )
            imp_kind = EvidenceKind.AST if (is_py or is_js) else EvidenceKind.PATTERN
            imp_method = "ast" if is_py else ("tree-sitter" if is_js else "structural")
            evidence = Evidence(
                analyzer=imp_analyzer,
                kind=imp_kind,
                path=module.path,
                line=imp.line,
                detail=f"`{imp.statement()}` resolved as {imp.resolution.value}.",
                confidence=imp.confidence,
                extraction_method=imp_method,
                provenance=Provenance.STATIC,
            )
            if imp.resolution is ImportResolution.INTERNAL and imp.target_path:
                target_mod = module_by_path.get(imp.target_path)
                target_id = _mod_node_id(target_mod) if target_mod else f"file:{imp.target_path}"
                if target_id in nodes and target_id != source_id:
                    res_st = (
                        ResolutionStatus.CONFIRMED
                        if imp.confidence is Confidence.HIGH
                        else ResolutionStatus.HEURISTIC
                    )
                    add_edge(
                        _edge(
                            EdgeKind.IMPORTS,
                            source_id,
                            target_id,
                            [evidence],
                            resolution_status=res_st,
                        )
                    )
            elif imp.resolution is ImportResolution.EXTERNAL:
                if eco == DependencyEcosystem.PYTHON.value:
                    found = package_node(imp)
                else:
                    top = imp.top_level
                    if top:
                        matched_dep_id = declared.get((eco, top.lower()))
                        if matched_dep_id:
                            found = (matched_dep_id, Confidence.HIGH)
                        else:
                            ext_id = f"ext:{eco}:{top}"
                            add_node(
                                GraphNode(
                                    id=ext_id,
                                    kind=NodeKind.EXTERNAL_PACKAGE,
                                    label=top,
                                    attributes={"ecosystem": eco, "declared": False},
                                )
                            )
                            found = (ext_id, Confidence.HIGH)
                    else:
                        found = None
                if found:
                    target_id, link_confidence = found
                    weakest = (
                        link_confidence
                        if link_confidence is Confidence.MEDIUM
                        else evidence.confidence
                    )
                    adjusted = evidence.model_copy(update={"confidence": weakest})
                    add_edge(_edge(EdgeKind.IMPORTS_PACKAGE, source_id, target_id, [adjusted]))

    # --- classes, functions, methods & intra/cross-module relationships ---------------
    # Build symbol lookup per module: (mod.path, symbol_name) -> symbol node_id
    symbol_index: dict[tuple[str, str], tuple[str, SymbolKind]] = {}
    for module in modules:
        mod_id = _mod_node_id(module)
        if mod_id not in nodes:
            continue
        for sym in module.symbols:
            if sym.kind is SymbolKind.CLASS:
                sym_id = f"class:{module.path}:{sym.name}"
                nkind = NodeKind.CLASS
                parent_id = mod_id
            elif sym.kind is SymbolKind.METHOD and sym.parent:
                sym_id = f"method:{module.path}:{sym.parent}.{sym.name}"
                nkind = NodeKind.METHOD
                parent_id = f"class:{module.path}:{sym.parent}"
            else:
                sym_id = f"func:{module.path}:{sym.name}"
                nkind = NodeKind.FUNCTION
                parent_id = mod_id

            symbol_index[(module.path, sym.name)] = (sym_id, sym.kind)
            if sym.parent:
                symbol_index[(module.path, f"{sym.parent}.{sym.name}")] = (sym_id, sym.kind)

            sym_attrs: dict[str, str | int | float | bool | None] = {
                "language": module.language,
                "parameters": ", ".join(sym.parameters) if sym.parameters else "",
                "bases": ", ".join(sym.bases) if sym.bases else "",
            }
            if sym.end_line is not None:
                sym_attrs["end_line"] = sym.end_line
            if sym.parent:
                sym_attrs["parent_class"] = sym.parent
            add_node(
                GraphNode(
                    id=sym_id,
                    kind=nkind,
                    label=sym.name,
                    path=module.path,
                    line=sym.line,
                    attributes=sym_attrs,
                )
            )
            if parent_id in nodes and parent_id != sym_id:
                add_edge(
                    _edge(
                        EdgeKind.CONTAINS,
                        parent_id,
                        sym_id,
                        [
                            Evidence(
                                analyzer=(
                                    "python-imports" if module.language == "python" else "js-ts-ast"
                                ),
                                kind=EvidenceKind.AST,
                                path=module.path,
                                line=sym.line,
                                detail=f"{sym.kind.value} `{sym.name}` defined in {module.path}.",
                            )
                        ],
                    )
                )

    def _resolve_sym(
        name: str,
        mod_path: str,
        imported_name_to_target: dict[str, tuple[str, str]],
        imported_targets: list[str],
    ) -> tuple[str, SymbolKind, ResolutionStatus] | None:
        if (mod_path, name) in symbol_index:
            sid, sk = symbol_index[(mod_path, name)]
            return sid, sk, ResolutionStatus.CONFIRMED
        if name in imported_name_to_target:
            tpath, orig_name = imported_name_to_target[name]
            if (tpath, orig_name) in symbol_index:
                sid, sk = symbol_index[(tpath, orig_name)]
                status = (
                    ResolutionStatus.CONFIRMED if name == orig_name else ResolutionStatus.HEURISTIC
                )
                return sid, sk, status
        for tpath in imported_targets:
            if (tpath, name) in symbol_index:
                sid, sk = symbol_index[(tpath, name)]
                return sid, sk, ResolutionStatus.HEURISTIC
        return None

    # Resolve inheritance, calls, and class references
    for module in modules:
        imported_targets = [
            imp.target_path
            for imp in module.imports
            if imp.resolution is ImportResolution.INTERNAL and imp.target_path
        ]
        # Map local imported name -> (target module path, original symbol name)
        imported_name_to_target: dict[str, tuple[str, str]] = {}
        for imp in module.imports:
            if imp.resolution is ImportResolution.INTERNAL and imp.target_path and imp.name:
                local_name = imp.alias or imp.name
                imported_name_to_target[local_name] = (imp.target_path, imp.name)

        for sym in module.symbols:
            if sym.kind is SymbolKind.CLASS:
                src_id = f"class:{module.path}:{sym.name}"
                for base in sym.bases:
                    sym_match = _resolve_sym(
                        base, module.path, imported_name_to_target, imported_targets
                    )
                    if sym_match and sym_match[0] != src_id and sym_match[0] in nodes:
                        add_edge(
                            _edge(
                                EdgeKind.INHERITS,
                                src_id,
                                sym_match[0],
                                [
                                    Evidence(
                                        analyzer=(
                                            "python-imports"
                                            if module.language == "python"
                                            else "js-ts-ast"
                                        ),
                                        kind=EvidenceKind.AST,
                                        path=module.path,
                                        line=sym.line,
                                        detail=f"class `{sym.name}` inherits `{base}`.",
                                        confidence=Confidence.HIGH
                                        if sym_match[2] is ResolutionStatus.CONFIRMED
                                        else Confidence.MEDIUM,
                                    )
                                ],
                                resolution_status=sym_match[2],
                            )
                        )
            elif sym.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD):
                src_id = (
                    f"method:{module.path}:{sym.parent}.{sym.name}"
                    if sym.kind is SymbolKind.METHOD and sym.parent
                    else f"func:{module.path}:{sym.name}"
                )
                for callee in sym.calls:
                    sym_match = _resolve_sym(
                        callee, module.path, imported_name_to_target, imported_targets
                    )
                    if sym_match and sym_match[0] != src_id and sym_match[0] in nodes:
                        ekind = (
                            EdgeKind.REFERENCES
                            if sym_match[1] is SymbolKind.CLASS
                            else EdgeKind.CALLS
                        )
                        add_edge(
                            _edge(
                                ekind,
                                src_id,
                                sym_match[0],
                                [
                                    Evidence(
                                        analyzer=(
                                            "python-imports"
                                            if module.language == "python"
                                            else "js-ts-ast"
                                        ),
                                        kind=EvidenceKind.AST,
                                        path=module.path,
                                        line=sym.line,
                                        detail=f"`{sym.name}` invokes `{callee}`.",
                                        confidence=Confidence.HIGH
                                        if sym_match[2] is ResolutionStatus.CONFIRMED
                                        else Confidence.MEDIUM,
                                    )
                                ],
                                resolution_status=sym_match[2],
                            )
                        )
                for ref in sym.references:
                    sym_match = _resolve_sym(
                        ref, module.path, imported_name_to_target, imported_targets
                    )
                    if sym_match and sym_match[0] != src_id and sym_match[0] in nodes:
                        add_edge(
                            _edge(
                                EdgeKind.REFERENCES,
                                src_id,
                                sym_match[0],
                                [
                                    Evidence(
                                        analyzer=(
                                            "python-imports"
                                            if module.language == "python"
                                            else "js-ts-ast"
                                        ),
                                        kind=EvidenceKind.AST,
                                        path=module.path,
                                        line=sym.line,
                                        detail=f"`{sym.name}` references `{ref}`.",
                                        confidence=Confidence.MEDIUM,
                                    )
                                ],
                                resolution_status=sym_match[2],
                            )
                        )

    # --- frameworks --------------------------------------------------------------------
    for fw in frameworks:
        fw_id = f"framework:{fw.language}:{fw.slug}"
        add_node(
            GraphNode(
                id=fw_id,
                kind=NodeKind.FRAMEWORK,
                label=fw.name,
                attributes={"language": fw.language, "category": fw.category},
            )
        )
        add_edge(_edge(EdgeKind.USES, REPO_ID, fw_id, list(fw.evidence)))

    # --- backend routes and statically matched frontend calls -------------------------
    if api is not None:
        for route in api.routes:
            add_node(
                GraphNode(
                    id=route.id,
                    kind=NodeKind.ROUTE,
                    label=f"{route.method} {route.path}",
                    path=route.file,
                    line=route.line,
                    attributes={
                        "framework": route.framework,
                        "method": route.method,
                        "normalized_path": route.normalized_path,
                        "handler": route.handler,
                        "confidence": route.confidence.value,
                    },
                )
            )
            module_id = f"module:{route.file}"
            if module_id in nodes:
                add_edge(
                    _edge(
                        EdgeKind.DEFINES_ROUTE,
                        module_id,
                        route.id,
                        [
                            Evidence(
                                analyzer="python-routes",
                                kind=EvidenceKind.AST,
                                path=route.file,
                                line=route.line,
                                detail=f"{route.framework} route {route.method} {route.path}"
                                + (f" ({route.note})" if route.note else ""),
                                confidence=route.confidence,
                            )
                        ],
                    )
                )
        calls = {c.id: c for c in api.calls}
        for call in api.calls:
            call_node_id = f"api_call:{call.id}"
            file_node_id = f"file:{call.file}"
            add_node(
                GraphNode(
                    id=call_node_id,
                    kind=NodeKind.API_CALL,
                    label=f"{call.method or 'ANY'} {call.path}",
                    path=call.file,
                    line=call.line,
                    attributes={
                        "library": call.library,
                        "method": call.method or "ANY",
                        "path": call.path,
                        "raw": call.raw,
                        "dynamic": call.dynamic,
                    },
                )
            )
            if file_node_id in nodes:
                add_edge(
                    _edge(
                        EdgeKind.CONTAINS,
                        file_node_id,
                        call_node_id,
                        [
                            Evidence(
                                analyzer="js-api",
                                kind=EvidenceKind.PATTERN,
                                path=call.file,
                                line=call.line,
                                detail=f"{call.library} {call.method or '?'} {call.path}",
                                confidence=call.confidence,
                            )
                        ],
                    )
                )
        for match in api.matches:
            matched_call = calls.get(match.call_id)
            source_id = f"file:{matched_call.file}" if matched_call else ""
            if matched_call is None or source_id not in nodes or match.route_id not in nodes:
                continue
            res_status = (
                ResolutionStatus.CONFIRMED
                if match.status is MatchStatus.CONFIRMED
                else ResolutionStatus.UNRESOLVED
                if match.status is MatchStatus.METHOD_MISMATCH
                else ResolutionStatus.HEURISTIC
            )
            call_desc = f"{matched_call.library} {matched_call.method or '?'} {matched_call.path}"
            ev = Evidence(
                analyzer="js-api",
                kind=EvidenceKind.PATTERN,
                path=matched_call.file,
                line=matched_call.line,
                detail=f"{call_desc} -> {match.status.value}: {match.reason}",
                confidence=match.confidence,
            )
            add_edge(
                _edge(
                    EdgeKind.CALLS_API,
                    source_id,
                    match.route_id,
                    [ev],
                    resolution_status=res_status,
                )
            )
            call_node_id = f"api_call:{matched_call.id}"
            if call_node_id in nodes:
                add_edge(
                    _edge(
                        EdgeKind.REFERENCES,
                        call_node_id,
                        match.route_id,
                        [ev],
                        resolution_status=res_status,
                    )
                )

    # --- findings drive node health (errors -> failed, warnings -> warning; never "healthy") --
    warned = {
        node_id
        for finding in findings
        if finding.severity is Severity.WARNING
        for node_id in finding.node_ids
    }
    for node_id in warned & nodes.keys():
        nodes[node_id] = nodes[node_id].model_copy(update={"health": HealthStatus.WARNING})
    failed = {
        node_id
        for finding in findings
        if finding.severity is Severity.ERROR
        for node_id in finding.node_ids
    }
    for node_id in failed & nodes.keys():
        nodes[node_id] = nodes[node_id].model_copy(update={"health": HealthStatus.FAILED})

    graph = ArchitectureGraph(
        nodes=sorted(nodes.values(), key=lambda n: n.id),
        edges=sorted(edges.values(), key=lambda e: e.id),
    )
    problems = validate_graph(graph)
    if problems:
        raise GraphIntegrityError(problems)
    return graph
