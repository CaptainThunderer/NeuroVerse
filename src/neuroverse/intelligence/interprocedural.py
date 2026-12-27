"""Conservative interprocedural data-flow and taint analysis for Python (stdlib AST).

Builds bounded, reusable :class:`FunctionSummary` records keyed by stable
``f"{path}:{scope}"`` identities (never bare names), resolves local and statically imported
calls without executing target code, and propagates parameter/return taint using a bounded
fixed-point iteration that safely terminates on direct and mutual recursion.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from neuroverse.intelligence.dataflow import _collect_names, _expr_label
from neuroverse.intelligence.taint import (
    PARTIAL_SANITIZERS,
    _match_sink,
    _match_source,
)

MAX_FIXED_POINT_ROUNDS = 6
MAX_INTERPROC_FINDINGS = 500


@dataclass(frozen=True, slots=True)
class FunctionSummary:
    function_id: str
    path: str
    scope: str
    line: int
    parameters: tuple[str, ...]
    return_sources: tuple[str, ...] = ()
    param_to_return: tuple[int, ...] = ()
    param_to_sinks: tuple[tuple[int, str, str, int], ...] = ()  # (idx, ctx, rule, line)
    advisory_sanitizers: tuple[str, ...] = ()
    is_recursive: bool = False
    language: str = "python"


@dataclass(frozen=True, slots=True)
class CallResolution:
    caller_id: str
    caller_path: str
    line: int
    callee_expr: str
    status: str  # "resolved" | "ambiguous" | "unresolved" | "unsupported"
    target_id: str | None = None
    candidates: tuple[str, ...] = ()
    language: str = "python"
    resolution_strategy: str | None = None
    resolution_chain: tuple[str, ...] = ()
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class InterprocDataFlowEdge:
    kind: str  # "arg_to_param" | "return_to_caller"
    caller_id: str
    callee_id: str
    line: int
    source: str
    target: str
    confidence: str = "medium"
    language: str = "python"


@dataclass(frozen=True, slots=True)
class InterprocTaintFinding:
    caller_id: str
    callee_id: str
    path: str
    line: int
    source_rule: str
    sink_context: str
    sink_rule: str
    status: str  # "potential"
    confidence: str  # "medium" | "low"
    chain: tuple[str, ...]
    advisory_notes: tuple[str, ...] = ()
    limitation: str = (
        "Conservative static interprocedural estimate; does not prove runtime exploitability."
    )
    language: str = "python"


@dataclass(frozen=True, slots=True)
class InterproceduralReport:
    summaries: tuple[FunctionSummary, ...] = ()
    call_resolutions: tuple[CallResolution, ...] = ()
    dataflow_edges: tuple[InterprocDataFlowEdge, ...] = ()
    taint_findings: tuple[InterprocTaintFinding, ...] = ()
    recursive_functions: tuple[str, ...] = ()
    fixed_point_converged: bool = True
    truncated: bool = False
    limitations: tuple[str, ...] = field(
        default=(
            "Python AST only; dynamic dispatch, *args/**kwargs, closures, and third-party "
            "libraries without local source remain unresolved.",
        )
    )


def _module_name_for_path(rel_path: str) -> str:
    p = PurePosixPath(rel_path)
    parts = list(p.with_suffix("").parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _build_import_map(tree: ast.AST, mod_to_path: dict[str, str]) -> dict[str, str]:
    """Map local alias/name -> target ``f"{path}:{symbol}"`` or module path marker."""
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            target_path = mod_to_path.get(node.module)
            if target_path is None:
                continue
            for alias in node.names:
                local = alias.asname or alias.name
                aliases[local] = f"{target_path}:{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                target_path = mod_to_path.get(alias.name)
                if target_path is None:
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"MOD::{target_path}"
    return aliases


def _resolve_call_target(
    callee_expr: str,
    caller_path: str,
    import_map: dict[str, str],
    local_funcs: dict[str, dict[str, str]],
    all_ids: set[str],
) -> tuple[str, str | None, tuple[str, ...]]:
    """Resolve ``callee_expr`` strictly using local scope and explicit imports."""
    same_mod = local_funcs.get(caller_path, {})
    if "." not in callee_expr:
        if callee_expr in same_mod:
            return "resolved", same_mod[callee_expr], (same_mod[callee_expr],)
        mapped = import_map.get(callee_expr)
        if mapped and not mapped.startswith("MOD::") and mapped in all_ids:
            return "resolved", mapped, (mapped,)
        return "unresolved", None, ()
    head, tail = callee_expr.split(".", 1)
    mapped_mod = import_map.get(head)
    if mapped_mod and mapped_mod.startswith("MOD::"):
        mod_path = mapped_mod[5:]
        cand = f"{mod_path}:{tail}"
        if cand in all_ids:
            return "resolved", cand, (cand,)
    return "unresolved", None, ()


def _find_recursive_ids(adj: dict[str, set[str]]) -> set[str]:
    """Detect all function IDs participating in direct or mutual recursion."""
    recursive: set[str] = set()
    for start in adj:
        stack = list(adj[start])
        visited: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur == start:
                recursive.add(start)
                break
            if cur in visited:
                continue
            visited.add(cur)
            stack.extend(adj.get(cur, ()))
    return recursive


def analyze_interprocedural(files_by_path: dict[str, str]) -> InterproceduralReport:
    """Analyze Python modules for cross-function summaries, data-flow edges, and taint."""
    mod_to_path: dict[str, str] = {}
    parsed: dict[str, ast.Module] = {}
    fn_nodes: dict[str, tuple[str, str, ast.FunctionDef | ast.AsyncFunctionDef]] = {}
    local_funcs: dict[str, dict[str, str]] = {}

    for rel in sorted(files_by_path):
        try:
            tree = ast.parse(files_by_path[rel], filename=rel)
        except SyntaxError:
            continue
        parsed[rel] = tree
        mod_to_path[_module_name_for_path(rel)] = rel
        local_funcs[rel] = {}

        def _collect(node: ast.AST, prefix: str = "", _rel: str = rel) -> None:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.ClassDef):
                    _collect(child, f"{prefix}{child.name}.", _rel)
                elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    scope = f"{prefix}{child.name}"
                    fid = f"{_rel}:{scope}"
                    fn_nodes[fid] = (_rel, scope, child)
                    if not prefix:
                        local_funcs[_rel][child.name] = fid
                    _collect(child, f"{scope}.", _rel)

        _collect(tree)

    all_ids = set(fn_nodes)
    import_maps = {rel: _build_import_map(tree, mod_to_path) for rel, tree in parsed.items()}

    # Build call resolutions & call graph adjacency
    call_resolutions: list[CallResolution] = []
    call_adj: dict[str, set[str]] = {fid: set() for fid in all_ids}
    call_sites_by_fn: dict[str, list[tuple[ast.Call, str | None, str]]] = {}

    for fid in sorted(fn_nodes):
        rel, _scope, fn = fn_nodes[fid]
        imp_map = import_maps[rel]
        sites: list[tuple[ast.Call, str | None, str]] = []
        for sub in ast.walk(fn):
            if not isinstance(sub, ast.Call):
                continue
            callee_expr = _expr_label(sub.func).removesuffix("(...)")
            status, tgt, cands = _resolve_call_target(
                callee_expr, rel, imp_map, local_funcs, all_ids
            )
            call_resolutions.append(
                CallResolution(
                    caller_id=fid,
                    caller_path=rel,
                    line=sub.lineno,
                    callee_expr=callee_expr,
                    status=status,
                    target_id=tgt,
                    candidates=cands,
                )
            )
            if tgt is not None:
                call_adj[fid].add(tgt)
            sites.append((sub, tgt, callee_expr))
        call_sites_by_fn[fid] = sites

    recursive_ids = _find_recursive_ids(call_adj)

    # Initialize summaries
    summaries: dict[str, FunctionSummary] = {}
    for fid in sorted(fn_nodes):
        rel, scope, fn = fn_nodes[fid]
        params = tuple(a.arg for a in fn.args.args)
        summaries[fid] = FunctionSummary(
            function_id=fid,
            path=rel,
            scope=scope,
            line=fn.lineno,
            parameters=params,
            is_recursive=(fid in recursive_ids),
        )

    # Bounded fixed-point iteration for summary propagation
    converged = False
    for _round in range(MAX_FIXED_POINT_ROUNDS):
        changed = False
        for fid in sorted(fn_nodes):
            rel, scope, fn = fn_nodes[fid]
            params = tuple(a.arg for a in fn.args.args)
            param_idx = {p: i for i, p in enumerate(params)}

            var_sources: dict[str, set[str]] = {}
            var_params: dict[str, set[int]] = {p: {i} for i, p in enumerate(params)}
            var_san: dict[str, set[str]] = {}
            ret_sources: set[str] = set()
            ret_params: set[int] = set()
            param_sinks: set[tuple[int, str, str, int]] = set()
            fn_san: set[str] = set()

            for stmt in fn.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(stmt, ast.Assign):
                    expr_txt = _expr_label(stmt.value)
                    src_rule = _match_source(expr_txt)
                    found_san = {k for k in PARTIAL_SANITIZERS if k in expr_txt}
                    fn_san.update(found_san)

                    rhs_srcs: set[str] = {src_rule} if src_rule else set()
                    rhs_p: set[int] = set()
                    rhs_san: set[str] = set(found_san)

                    if isinstance(stmt.value, ast.Call):
                        ce = _expr_label(stmt.value.func).removesuffix("(...)")
                        sink = _match_sink(ce)
                        if sink is not None:
                            s_ctx, s_rule = sink
                            for arg in stmt.value.args:
                                for nm in _collect_names(arg):
                                    for pidx in var_params.get(nm, ()):
                                        param_sinks.add((pidx, s_ctx, s_rule, stmt.lineno))
                        _st, tgt, _c = _resolve_call_target(
                            ce, rel, import_maps[rel], local_funcs, all_ids
                        )
                        if tgt is not None:
                            callee_sum = summaries[tgt]
                            rhs_srcs.update(callee_sum.return_sources)
                            rhs_san.update(callee_sum.advisory_sanitizers)
                            for pidx in callee_sum.param_to_return:
                                if pidx < len(stmt.value.args):
                                    for nm in _collect_names(stmt.value.args[pidx]):
                                        rhs_srcs.update(var_sources.get(nm, ()))
                                        rhs_p.update(var_params.get(nm, ()))
                                        rhs_san.update(var_san.get(nm, ()))
                    else:
                        for nm in _collect_names(stmt.value):
                            rhs_srcs.update(var_sources.get(nm, ()))
                            rhs_p.update(var_params.get(nm, ()))
                            rhs_san.update(var_san.get(nm, ()))

                    for target in stmt.targets:
                        if isinstance(target, ast.Name):
                            var_sources[target.id] = rhs_srcs
                            var_params[target.id] = rhs_p
                            var_san[target.id] = rhs_san

                elif isinstance(stmt, ast.Return) and stmt.value is not None:
                    expr_txt = _expr_label(stmt.value)
                    fn_san.update(k for k in PARTIAL_SANITIZERS if k in expr_txt)
                    src_rule = _match_source(expr_txt)
                    if src_rule:
                        ret_sources.add(src_rule)
                    for nm in _collect_names(stmt.value):
                        ret_sources.update(var_sources.get(nm, ()))
                        ret_params.update(var_params.get(nm, ()))
                    if isinstance(stmt.value, ast.Call):
                        ce = _expr_label(stmt.value.func).removesuffix("(...)")
                        sink = _match_sink(ce)
                        if sink is not None:
                            s_ctx, s_rule = sink
                            for arg in stmt.value.args:
                                for nm in _collect_names(arg):
                                    for pidx in var_params.get(nm, ()):
                                        param_sinks.add((pidx, s_ctx, s_rule, stmt.lineno))
                        _st, tgt, _c = _resolve_call_target(
                            ce, rel, import_maps[rel], local_funcs, all_ids
                        )
                        if tgt is not None:
                            cs = summaries[tgt]
                            ret_sources.update(cs.return_sources)
                            for pidx in cs.param_to_return:
                                if pidx < len(stmt.value.args):
                                    for nm in _collect_names(stmt.value.args[pidx]):
                                        ret_sources.update(var_sources.get(nm, ()))
                                        ret_params.update(var_params.get(nm, ()))

                elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                    ce = _expr_label(stmt.value.func).removesuffix("(...)")
                    sink = _match_sink(ce)
                    if sink is not None:
                        s_ctx, s_rule = sink
                        for arg in stmt.value.args:
                            for nm in _collect_names(arg):
                                for pidx in var_params.get(nm, ()):
                                    param_sinks.add((pidx, s_ctx, s_rule, stmt.lineno))

            for p_name, pidx in param_idx.items():
                _ = p_name, pidx

            new_sum = FunctionSummary(
                function_id=fid,
                path=rel,
                scope=scope,
                line=fn.lineno,
                parameters=params,
                return_sources=tuple(sorted(ret_sources)),
                param_to_return=tuple(sorted(ret_params)),
                param_to_sinks=tuple(sorted(param_sinks)),
                advisory_sanitizers=tuple(sorted(fn_san)),
                is_recursive=(fid in recursive_ids),
            )
            if new_sum != summaries[fid]:
                summaries[fid] = new_sum
                changed = True
        if not changed:
            converged = True
            break

    # Emit interprocedural data-flow edges & cross-function taint findings
    df_edges: list[InterprocDataFlowEdge] = []
    taint_findings: list[InterprocTaintFinding] = []
    truncated = False

    for fid in sorted(fn_nodes):
        rel, _scope, fn = fn_nodes[fid]
        var_sources = {}
        var_san = {}
        for stmt in fn.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            call_node: ast.Call | None = None
            assigned_to: str | None = None
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Call):
                call_node = stmt.value
                if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                    assigned_to = stmt.targets[0].id
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call_node = stmt.value
            elif isinstance(stmt, ast.Assign):
                et = _expr_label(stmt.value)
                sr = _match_source(et)
                s_set = {k for k in PARTIAL_SANITIZERS if k in et}
                srcs = {sr} if sr else set()
                for nm in _collect_names(stmt.value):
                    srcs.update(var_sources.get(nm, ()))
                    s_set.update(var_san.get(nm, ()))
                for t in stmt.targets:
                    if isinstance(t, ast.Name):
                        var_sources[t.id] = srcs
                        var_san[t.id] = s_set

            if call_node is None:
                continue
            ce = _expr_label(call_node.func).removesuffix("(...)")
            _st, tgt, _c = _resolve_call_target(ce, rel, import_maps[rel], local_funcs, all_ids)
            if tgt is None:
                if assigned_to is not None:
                    sr = _match_source(_expr_label(call_node))
                    if sr:
                        var_sources[assigned_to] = {sr}
                    else:
                        arg_prop: set[str] = set()
                        for arg in call_node.args:
                            for nm in _collect_names(arg):
                                arg_prop.update(var_sources.get(nm, ()))
                        if arg_prop:
                            var_sources[assigned_to] = arg_prop
                continue
            cs = summaries[tgt]
            # Collect positional and exact keyword argument bindings for this call site
            bound_args: list[tuple[int, ast.expr]] = [
                (idx, arg) for idx, arg in enumerate(call_node.args) if idx < len(cs.parameters)
            ]
            param_pos = {p: i for i, p in enumerate(cs.parameters)}
            for kw in call_node.keywords:
                if kw.arg is not None and kw.arg in param_pos:
                    bound_args.append((param_pos[kw.arg], kw.value))

            for idx, arg in bound_args:
                df_edges.append(
                    InterprocDataFlowEdge(
                        kind="arg_to_param",
                        caller_id=fid,
                        callee_id=tgt,
                        line=call_node.lineno,
                        source=_expr_label(arg),
                        target=f"{tgt}:{cs.parameters[idx]}",
                    )
                )
                arg_srcs: set[str] = set()
                arg_san = set(cs.advisory_sanitizers)
                for nm in _collect_names(arg):
                    arg_srcs.update(var_sources.get(nm, ()))
                    arg_san.update(var_san.get(nm, ()))
                for pidx, s_ctx, s_rule, _sln in cs.param_to_sinks:
                    if pidx == idx and arg_srcs:
                        for sr in sorted(arg_srcs):
                            if len(taint_findings) >= MAX_INTERPROC_FINDINGS:
                                truncated = True
                                break
                            notes = tuple(
                                PARTIAL_SANITIZERS[k][1]
                                for k in sorted(arg_san)
                                if PARTIAL_SANITIZERS[k][0] == s_ctx
                            )
                            taint_findings.append(
                                InterprocTaintFinding(
                                    caller_id=fid,
                                    callee_id=tgt,
                                    path=rel,
                                    line=call_node.lineno,
                                    source_rule=sr,
                                    sink_context=s_ctx,
                                    sink_rule=s_rule,
                                    status="potential",
                                    confidence="low" if notes else "medium",
                                    chain=(fid, tgt),
                                    advisory_notes=notes,
                                )
                            )
            if assigned_to is not None:
                ret_srcs = set(cs.return_sources)
                ret_san = set(cs.advisory_sanitizers)
                for pidx in cs.param_to_return:
                    for bidx, barg in bound_args:
                        if bidx == pidx:
                            for nm in _collect_names(barg):
                                ret_srcs.update(var_sources.get(nm, ()))
                                ret_san.update(var_san.get(nm, ()))
                var_sources[assigned_to] = ret_srcs
                var_san[assigned_to] = ret_san
                df_edges.append(
                    InterprocDataFlowEdge(
                        kind="return_to_caller",
                        caller_id=fid,
                        callee_id=tgt,
                        line=call_node.lineno,
                        source=f"<return:{tgt}>",
                        target=assigned_to,
                    )
                )

    return InterproceduralReport(
        summaries=tuple(summaries[k] for k in sorted(summaries)),
        call_resolutions=tuple(call_resolutions),
        dataflow_edges=tuple(df_edges),
        taint_findings=tuple(taint_findings),
        recursive_functions=tuple(sorted(recursive_ids)),
        fixed_point_converged=converged,
        truncated=truncated,
    )
