"""Conservative interprocedural data-flow and taint analysis for JavaScript & TypeScript.

Reuses NEUROVERSE's existing Tree-sitter parsers (``analyzers.tree_sitter_js``),
intraprocedural helpers (``intelligence.js_dataflow``), and shared interprocedural data
models (``intelligence.interprocedural``).

Guarantees:
- Offline-first, zero target code execution, deterministic output.
- Stable language-aware identities keyed by ``f"{rel_path}:{scope}"`` (never bare names).
- Conservative ES module import/export and relative path resolution; ambiguous or dynamic
  calls remain ``ambiguous``, ``unresolved``, or ``unsupported``.
- Bounded fixed-point propagation that terminates safely on direct/mutual recursion and
  cyclic module imports.
- All recognized sanitizers remain advisory-only (``confidence="low"`` with caveats).
"""

from __future__ import annotations

import posixpath
from pathlib import PurePosixPath
from typing import Any

from neuroverse.analyzers.tree_sitter_js import _get_parser, _language_key, _node_text
from neuroverse.intelligence.interprocedural import (
    CallResolution,
    FunctionSummary,
    InterprocDataFlowEdge,
    InterproceduralReport,
    InterprocTaintFinding,
    _find_recursive_ids,
)
from neuroverse.intelligence.js_dataflow import (
    JS_PARTIAL_SANITIZERS,
    _collect_identifiers,
    _extract_param_names,
    _iter_functions,
    _match_sink,
    _match_source,
    _unwrap_await,
)
from neuroverse.intelligence.js_modules import (
    MAX_MODULE_NODES,
    ModuleExports,
    ResolvedExport,
    extract_import_bindings,
    extract_module_exports,
    resolve_export,
)

MAX_JS_FIXED_POINT_ROUNDS = 6
MAX_JS_SUMMARIES = 1000
MAX_JS_CALL_RESOLUTIONS = 2000
MAX_JS_FINDINGS = 500

_RESOLVE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")


def _strip_quotes(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"', "`"):
        return s[1:-1]
    return s


def _resolve_relative_module(from_path: str, spec: str, known_paths: set[str]) -> str | None:
    """Resolve a relative JS/TS module specifier against known repository POSIX paths."""
    if not spec.startswith("."):
        return None
    base_dir = str(PurePosixPath(from_path).parent)
    if base_dir == ".":
        joined = posixpath.normpath(spec)
    else:
        joined = posixpath.normpath(posixpath.join(base_dir, spec))
    if joined in known_paths:
        return joined
    for ext in _RESOLVE_EXTS:
        cand = joined + ext
        if cand in known_paths:
            return cand
    for ext in _RESOLVE_EXTS:
        cand = posixpath.join(joined, f"index{ext}")
        if cand in known_paths:
            return cand
    return None


def _extract_exports(root: Any) -> tuple[dict[str, str], str | None]:
    """Return ``(named_export_to_local, default_export_local)`` for a JS/TS module."""
    named: dict[str, str] = {}
    default_name: str | None = None

    for ch in root.children:
        if ch.type != "export_statement":
            continue
        is_default = any(tok.type == "default" for tok in ch.children)
        for sub in ch.children:
            if sub.type == "function_declaration":
                name_n = sub.child_by_field_name("name")
                if name_n is not None:
                    nm = _node_text(name_n)
                    named[nm] = nm
                    if is_default:
                        default_name = nm
            elif sub.type in ("lexical_declaration", "variable_declaration"):
                for decl in sub.children:
                    if decl.type == "variable_declarator":
                        n_node = decl.child_by_field_name("name")
                        if n_node is not None and n_node.type == "identifier":
                            nm = _node_text(n_node)
                            named[nm] = nm
                            if is_default:
                                default_name = nm
            elif sub.type == "identifier" and is_default:
                default_name = _node_text(sub)
            elif sub.type == "export_clause":
                for spec in sub.children:
                    if spec.type != "export_specifier":
                        continue
                    local_n = spec.child_by_field_name("name")
                    alias_n = spec.child_by_field_name("alias")
                    if local_n is not None:
                        local_nm = _node_text(local_n)
                        export_nm = _node_text(alias_n) if alias_n is not None else local_nm
                        named[export_nm] = local_nm
    return named, default_name


def _extract_imports(
    root: Any,
    rel_path: str,
    known_paths: set[str],
    exports_by_path: dict[str, tuple[dict[str, str], str | None]],
    local_funcs: dict[str, dict[str, str]],
) -> dict[str, str]:
    """Map local identifier/namespace -> target function_id or ``MOD::<path>`` marker."""
    imp_map: dict[str, str] = {}
    for ch in root.children:
        if ch.type != "import_statement":
            continue
        source_n = ch.child_by_field_name("source")
        if source_n is None:
            continue
        spec = _strip_quotes(_node_text(source_n))
        target_path = _resolve_relative_module(rel_path, spec, known_paths)
        if target_path is None:
            continue
        named_exp, default_exp = exports_by_path.get(target_path, ({}, None))
        target_locals = local_funcs.get(target_path, {})

        for sub in ch.children:
            if sub.type != "import_clause":
                continue
            for item in sub.children:
                if item.type == "identifier":
                    local_alias = _node_text(item)
                    if default_exp and default_exp in target_locals:
                        imp_map[local_alias] = target_locals[default_exp]
                elif item.type == "namespace_import":
                    for ns_ch in item.children:
                        if ns_ch.type == "identifier":
                            imp_map[_node_text(ns_ch)] = f"MOD::{target_path}"
                elif item.type == "named_imports":
                    for spec_node in item.children:
                        if spec_node.type != "import_specifier":
                            continue
                        orig_n = spec_node.child_by_field_name("name")
                        alias_n = spec_node.child_by_field_name("alias")
                        if orig_n is None:
                            continue
                        orig_nm = _node_text(orig_n)
                        local_nm = _node_text(alias_n) if alias_n is not None else orig_nm
                        mapped_local = named_exp.get(orig_nm)
                        if mapped_local and mapped_local in target_locals:
                            imp_map[local_nm] = target_locals[mapped_local]
    return imp_map


def _resolve_js_call_target(
    callee_expr: str,
    caller_path: str,
    bindings: tuple[dict[str, ResolvedExport], dict[str, str]],
    local_funcs: dict[str, dict[str, str]],
    exports_by_path: dict[str, ModuleExports],
    all_ids: set[str],
    call_node: Any = None,
) -> tuple[str, str | None, tuple[str, ...], bool, str | None, tuple[str, ...], str | None]:
    """Conservatively resolve a JS/TS call target using lexical scope & module/export graph."""
    if callee_expr == "import":
        if call_node is not None:
            args = _call_args(call_node)
            if args and (
                args[0].type == "string"
                or (
                    args[0].type == "template_string"
                    and not any(c.type == "template_substitution" for c in args[0].children)
                )
            ):
                return "resolved", None, (), False, "literal-dynamic-import", (), None
        return (
            "unsupported",
            None,
            (),
            False,
            "computed-dynamic-import",
            (),
            "Dynamic import() specifier is not a static string literal.",
        )
    direct_bindings, ns_bindings = bindings
    same_mod = local_funcs.get(caller_path, {})
    if "." not in callee_expr:
        if callee_expr in same_mod:
            tgt = same_mod[callee_expr]
            return "resolved", tgt, (tgt,), False, "same-module", (tgt,), None
        res = direct_bindings.get(callee_expr)
        if res is not None:
            if res.status == "resolved" and res.function_id in all_ids:
                return (
                    "resolved",
                    res.function_id,
                    res.candidates,
                    res.truncated,
                    res.strategy,
                    res.chain,
                    res.reason,
                )
            if res.status == "ambiguous":
                return (
                    "ambiguous",
                    None,
                    res.candidates,
                    res.truncated,
                    res.strategy,
                    res.chain,
                    res.reason,
                )
            return (
                "unresolved",
                None,
                res.candidates,
                res.truncated,
                res.strategy,
                res.chain,
                res.reason,
            )
        return "unresolved", None, (), False, None, (), None

    head, tail = callee_expr.split(".", 1)
    mod_path = ns_bindings.get(head)
    if mod_path is not None:
        exp = exports_by_path.get(mod_path)
        if exp is not None and tail in exp.namespace_reexports:
            return "unresolved", None, (), False, "nested-namespace", (), None
        res = resolve_export(mod_path, tail, exports_by_path, local_funcs)
        if res.status == "resolved" and res.function_id in all_ids:
            return (
                "resolved",
                res.function_id,
                res.candidates,
                res.truncated,
                res.strategy,
                res.chain,
                res.reason,
            )
        if res.status == "ambiguous":
            return (
                "ambiguous",
                None,
                res.candidates,
                res.truncated,
                res.strategy,
                res.chain,
                res.reason,
            )
        return (
            "unresolved",
            None,
            res.candidates,
            res.truncated,
            res.strategy,
            res.chain,
            res.reason,
        )
    return "unresolved", None, (), False, None, (), None


def _iter_calls(node: Any) -> list[Any]:
    calls: list[Any] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type == "call_expression":
            calls.append(cur)
        stack.extend(reversed(cur.children))
    return calls


def _call_args(call_node: Any) -> list[Any]:
    args_n = call_node.child_by_field_name("arguments")
    if args_n is None:
        return []
    return [a for a in args_n.named_children]


def _call_expr_text(call_node: Any) -> str:
    fn_n = call_node.child_by_field_name("function")
    return _node_text(fn_n).strip() if fn_n is not None else ""


def _summarize_js_fn(
    rel: str,
    scope: str,
    lang: str,
    fn_node: Any,
    fid: str,
    params: tuple[str, ...],
    imp_map: tuple[dict[str, ResolvedExport], dict[str, str]],
    local_funcs: dict[str, dict[str, str]],
    exports_by_path: dict[str, ModuleExports],
    all_ids: set[str],
    summaries: dict[str, FunctionSummary],
    is_recursive: bool,
) -> FunctionSummary:
    body = fn_node.child_by_field_name("body")
    if body is None:
        return summaries[fid]
    var_sources: dict[str, set[str]] = {}
    var_params: dict[str, set[int]] = {p: {i} for i, p in enumerate(params)}
    var_san: dict[str, set[str]] = {}
    ret_sources: set[str] = set()
    ret_params: set[int] = set()
    param_sinks: set[tuple[int, str, str, int]] = set()
    fn_san: set[str] = set()

    def _record_sink(call_n: Any, line_no: int) -> None:
        ce = _call_expr_text(call_n)
        sink = _match_sink(ce)
        if sink is None:
            return
        s_ctx, s_rule = sink
        for arg in _call_args(call_n):
            for nm in _collect_identifiers(arg):
                for pidx in var_params.get(nm, ()):
                    param_sinks.add((pidx, s_ctx, s_rule, line_no))

    def _eval_rhs(val_n: Any) -> tuple[set[str], set[int], set[str]]:
        unwrapped = _unwrap_await(val_n)
        txt = _node_text(unwrapped)
        found_san = {k for k in JS_PARTIAL_SANITIZERS if k in txt}
        fn_san.update(found_san)
        src_rule = _match_source(txt)
        srcs: set[str] = {src_rule} if src_rule else set()
        ps: set[int] = set()
        sans: set[str] = set(found_san)
        if unwrapped is not None and unwrapped.type == "call_expression":
            _record_sink(unwrapped, unwrapped.start_point[0] + 1)
            ce = _call_expr_text(unwrapped)
            _st, tgt, _c, _tr, _strat, _chain, _rsn = _resolve_js_call_target(
                ce, rel, imp_map, local_funcs, exports_by_path, all_ids, unwrapped
            )
            if tgt is not None:
                cs = summaries[tgt]
                srcs.update(cs.return_sources)
                sans.update(cs.advisory_sanitizers)
                cargs = _call_args(unwrapped)
                for pidx in cs.param_to_return:
                    if pidx < len(cargs):
                        for nm in _collect_identifiers(cargs[pidx]):
                            srcs.update(var_sources.get(nm, ()))
                            ps.update(var_params.get(nm, ()))
                            sans.update(var_san.get(nm, ()))
                return srcs, ps, sans
        for nm in _collect_identifiers(unwrapped):
            srcs.update(var_sources.get(nm, ()))
            ps.update(var_params.get(nm, ()))
            sans.update(var_san.get(nm, ()))
        return srcs, ps, sans

    def _walk_stmts(node: Any) -> None:
        children = node.children if node.type == "statement_block" else [node]
        for stmt in children:
            st = stmt.type
            ln = stmt.start_point[0] + 1
            if st in ("lexical_declaration", "variable_declaration"):
                for decl in stmt.children:
                    if decl.type != "variable_declarator":
                        continue
                    name_n = decl.child_by_field_name("name")
                    val_n = decl.child_by_field_name("value")
                    if name_n is not None and name_n.type == "identifier" and val_n is not None:
                        s_set, p_set, san_set = _eval_rhs(val_n)
                        vname = _node_text(name_n)
                        var_sources[vname] = s_set
                        var_params[vname] = p_set
                        var_san[vname] = san_set
            elif st == "expression_statement":
                expr = stmt.named_children[0] if stmt.named_children else None
                if expr is None:
                    continue
                if expr.type == "assignment_expression":
                    left = expr.child_by_field_name("left")
                    right = expr.child_by_field_name("right")
                    if left is not None and left.type == "identifier" and right is not None:
                        s_set, p_set, san_set = _eval_rhs(right)
                        vname = _node_text(left)
                        var_sources[vname] = s_set
                        var_params[vname] = p_set
                        var_san[vname] = san_set
                elif expr.type == "call_expression":
                    _record_sink(expr, ln)
            elif st == "return_statement":
                val_n = stmt.named_children[0] if stmt.named_children else None
                if val_n is not None:
                    s_set, p_set, _san = _eval_rhs(val_n)
                    ret_sources.update(s_set)
                    ret_params.update(p_set)
            elif st == "if_statement":
                cons = stmt.child_by_field_name("consequence")
                alt = stmt.child_by_field_name("alternative")
                if cons is not None:
                    _walk_stmts(cons)
                if alt is not None:
                    _walk_stmts(alt)

    _walk_stmts(body)
    return FunctionSummary(
        function_id=fid,
        path=rel,
        scope=scope,
        line=fn_node.start_point[0] + 1,
        parameters=params,
        return_sources=tuple(sorted(ret_sources)),
        param_to_return=tuple(sorted(ret_params)),
        param_to_sinks=tuple(sorted(param_sinks)),
        advisory_sanitizers=tuple(sorted(fn_san)),
        is_recursive=is_recursive,
        language=lang,
    )


def analyze_jsts_interprocedural(files_by_path: dict[str, str]) -> InterproceduralReport:
    """Analyze JS/TS/TSX modules for cross-function summaries, data-flow edges, and taint."""
    parsed_roots: dict[str, tuple[str, Any]] = {}
    fn_nodes: dict[str, tuple[str, str, str, Any]] = {}
    local_funcs: dict[str, dict[str, str]] = {}
    truncated = False

    for rel in sorted(files_by_path):
        if len(parsed_roots) >= MAX_MODULE_NODES:
            truncated = True
            break
        lang_key = _language_key(rel)
        if lang_key is None:
            continue
        parser = _get_parser(lang_key)
        if parser is None:
            continue
        tree = parser.parse(files_by_path[rel].encode("utf-8", errors="replace"))
        root = tree.root_node
        parsed_roots[rel] = (lang_key, root)
        local_funcs[rel] = {}
        for scope, fn_n in _iter_functions(root):
            if len(fn_nodes) >= MAX_JS_SUMMARIES:
                truncated = True
                break
            fid = f"{rel}:{scope}"
            fn_nodes[fid] = (rel, scope, lang_key, fn_n)
            local_funcs[rel][scope] = fid

    known_paths = set(parsed_roots)
    all_ids = set(fn_nodes)
    exports_by_path: dict[str, ModuleExports] = {
        rel: extract_module_exports(root, rel, known_paths)
        for rel, (_lk, root) in parsed_roots.items()
    }
    import_maps = {
        rel: extract_import_bindings(root, rel, known_paths, exports_by_path, local_funcs)
        for rel, (_lk, root) in parsed_roots.items()
    }

    call_resolutions: list[CallResolution] = []
    call_adj: dict[str, set[str]] = {fid: set() for fid in all_ids}
    for fid in sorted(fn_nodes):
        rel, _scope, lang_key, fn_n = fn_nodes[fid]
        body = fn_n.child_by_field_name("body")
        if body is None:
            continue
        for call_n in _iter_calls(body):
            if len(call_resolutions) >= MAX_JS_CALL_RESOLUTIONS:
                truncated = True
                break
            ce = _call_expr_text(call_n)
            status, tgt, cands, res_trunc, strat, chain, rsn = _resolve_js_call_target(
                ce, rel, import_maps[rel], local_funcs, exports_by_path, all_ids, call_n
            )
            truncated = truncated or res_trunc
            call_resolutions.append(
                CallResolution(
                    caller_id=fid,
                    caller_path=rel,
                    line=call_n.start_point[0] + 1,
                    callee_expr=ce,
                    status=status,
                    target_id=tgt,
                    candidates=cands,
                    language=lang_key,
                    resolution_strategy=strat,
                    resolution_chain=chain,
                    reason=rsn,
                )
            )
            if tgt is not None:
                call_adj[fid].add(tgt)

    recursive_ids = _find_recursive_ids(call_adj)

    summaries: dict[str, FunctionSummary] = {}
    for fid in sorted(fn_nodes):
        rel, scope, lang_key, fn_n = fn_nodes[fid]
        params = tuple(_extract_param_names(fn_n))
        summaries[fid] = FunctionSummary(
            function_id=fid,
            path=rel,
            scope=scope,
            line=fn_n.start_point[0] + 1,
            parameters=params,
            is_recursive=(fid in recursive_ids),
            language=lang_key,
        )

    converged = False
    for _round in range(MAX_JS_FIXED_POINT_ROUNDS):
        changed = False
        for fid in sorted(fn_nodes):
            rel, scope, lang_key, fn_n = fn_nodes[fid]
            params = tuple(_extract_param_names(fn_n))
            new_sum = _summarize_js_fn(
                rel,
                scope,
                lang_key,
                fn_n,
                fid,
                params,
                import_maps[rel],
                local_funcs,
                exports_by_path,
                all_ids,
                summaries,
                fid in recursive_ids,
            )
            if new_sum != summaries[fid]:
                summaries[fid] = new_sum
                changed = True
        if not changed:
            converged = True
            break

    df_edges: list[InterprocDataFlowEdge] = []
    taint_findings: list[InterprocTaintFinding] = []

    for fid in sorted(fn_nodes):
        rel, _scope, lang_key, fn_n = fn_nodes[fid]
        body = fn_n.child_by_field_name("body")
        if body is None:
            continue
        var_sources: dict[str, set[str]] = {}
        var_san: dict[str, set[str]] = {}
        imp_map = import_maps[rel]

        def _handle_call(
            call_n: Any,
            assigned_to: str | None,
            ln: int,
            *,
            _fid: str = fid,
            _rel: str = rel,
            _lang: str = lang_key,
            _imp: tuple[dict[str, ResolvedExport], dict[str, str]] = imp_map,
            _vs: dict[str, set[str]] = var_sources,
            _vsan: dict[str, set[str]] = var_san,
        ) -> None:
            nonlocal truncated
            ce = _call_expr_text(call_n)
            _st, tgt, _c, res_trunc, _strat, _chain, _rsn = _resolve_js_call_target(
                ce, _rel, _imp, local_funcs, exports_by_path, all_ids, call_n
            )
            truncated = truncated or res_trunc
            cargs = _call_args(call_n)
            if tgt is None:
                if assigned_to is not None:
                    sr = _match_source(_node_text(call_n))
                    if sr:
                        _vs[assigned_to] = {sr}
                    else:
                        prop: set[str] = set()
                        for a in cargs:
                            for nm in _collect_identifiers(a):
                                prop.update(_vs.get(nm, ()))
                        if prop:
                            _vs[assigned_to] = prop
                return
            cs = summaries[tgt]
            for idx, arg in enumerate(cargs):
                if idx >= len(cs.parameters):
                    break
                df_edges.append(
                    InterprocDataFlowEdge(
                        kind="arg_to_param",
                        caller_id=_fid,
                        callee_id=tgt,
                        line=ln,
                        source=_node_text(arg)[:60],
                        target=f"{tgt}:{cs.parameters[idx]}",
                        language=_lang,
                    )
                )
                arg_srcs: set[str] = set()
                arg_san = set(cs.advisory_sanitizers)
                for nm in _collect_identifiers(arg):
                    arg_srcs.update(_vs.get(nm, ()))
                    arg_san.update(_vsan.get(nm, ()))
                for pidx, s_ctx, s_rule, _sln in cs.param_to_sinks:
                    if pidx == idx and arg_srcs:
                        for sr in sorted(arg_srcs):
                            if len(taint_findings) >= MAX_JS_FINDINGS:
                                truncated = True
                                break
                            notes = tuple(
                                JS_PARTIAL_SANITIZERS[k][1]
                                for k in sorted(arg_san)
                                if JS_PARTIAL_SANITIZERS[k][0] == s_ctx
                            )
                            taint_findings.append(
                                InterprocTaintFinding(
                                    caller_id=_fid,
                                    callee_id=tgt,
                                    path=_rel,
                                    line=ln,
                                    source_rule=sr,
                                    sink_context=s_ctx,
                                    sink_rule=s_rule,
                                    status="potential",
                                    confidence="low" if notes else "medium",
                                    chain=(_fid, tgt),
                                    advisory_notes=notes,
                                    language=_lang,
                                )
                            )
            if assigned_to is not None:
                ret_srcs = set(cs.return_sources)
                ret_san = set(cs.advisory_sanitizers)
                for pidx in cs.param_to_return:
                    if pidx < len(cargs):
                        for nm in _collect_identifiers(cargs[pidx]):
                            ret_srcs.update(_vs.get(nm, ()))
                            ret_san.update(_vsan.get(nm, ()))
                _vs[assigned_to] = ret_srcs
                _vsan[assigned_to] = ret_san
                df_edges.append(
                    InterprocDataFlowEdge(
                        kind="return_to_caller",
                        caller_id=_fid,
                        callee_id=tgt,
                        line=ln,
                        source=f"<return:{tgt}>",
                        target=assigned_to,
                        language=_lang,
                    )
                )

        def _walk_emit(
            node: Any,
            *,
            _handle: Any = _handle_call,
            _vs: dict[str, set[str]] = var_sources,
            _vsan: dict[str, set[str]] = var_san,
        ) -> None:
            children = node.children if node.type == "statement_block" else [node]
            for stmt in children:
                ln = stmt.start_point[0] + 1
                if stmt.type in ("lexical_declaration", "variable_declaration"):
                    for decl in stmt.children:
                        if decl.type != "variable_declarator":
                            continue
                        n_node = decl.child_by_field_name("name")
                        v_node = decl.child_by_field_name("value")
                        if n_node is None or n_node.type != "identifier" or v_node is None:
                            continue
                        vname = _node_text(n_node)
                        unwrapped = _unwrap_await(v_node)
                        if unwrapped is not None and unwrapped.type == "call_expression":
                            _handle(unwrapped, vname, ln)
                        else:
                            et = _node_text(unwrapped)
                            sr = _match_source(et)
                            s_set = {k for k in JS_PARTIAL_SANITIZERS if k in et}
                            srcs = {sr} if sr else set()
                            for nm in _collect_identifiers(unwrapped):
                                srcs.update(_vs.get(nm, ()))
                                s_set.update(_vsan.get(nm, ()))
                            _vs[vname] = srcs
                            _vsan[vname] = s_set
                elif stmt.type == "expression_statement":
                    expr = stmt.named_children[0] if stmt.named_children else None
                    if expr is None:
                        continue
                    if expr.type == "call_expression":
                        _handle(expr, None, ln)
                    elif expr.type == "assignment_expression":
                        left = expr.child_by_field_name("left")
                        right = expr.child_by_field_name("right")
                        if left is not None and left.type == "identifier" and right is not None:
                            vname = _node_text(left)
                            unwrapped = _unwrap_await(right)
                            if unwrapped is not None and unwrapped.type == "call_expression":
                                _handle(unwrapped, vname, ln)
                            else:
                                et = _node_text(unwrapped)
                                sr = _match_source(et)
                                s_set = {k for k in JS_PARTIAL_SANITIZERS if k in et}
                                srcs = {sr} if sr else set()
                                for nm in _collect_identifiers(unwrapped):
                                    srcs.update(_vs.get(nm, ()))
                                    s_set.update(_vsan.get(nm, ()))
                                _vs[vname] = srcs
                                _vsan[vname] = s_set
                elif stmt.type == "return_statement":
                    val_n = stmt.named_children[0] if stmt.named_children else None
                    unwrapped = _unwrap_await(val_n)
                    if unwrapped is not None and unwrapped.type == "call_expression":
                        _handle(unwrapped, None, ln)
                elif stmt.type == "if_statement":
                    cons = stmt.child_by_field_name("consequence")
                    alt = stmt.child_by_field_name("alternative")
                    if cons is not None:
                        _walk_emit(cons)
                    if alt is not None:
                        _walk_emit(alt)

        _walk_emit(body)

    return InterproceduralReport(
        summaries=tuple(summaries[k] for k in sorted(summaries)),
        call_resolutions=tuple(call_resolutions),
        dataflow_edges=tuple(df_edges),
        taint_findings=tuple(taint_findings),
        recursive_functions=tuple(sorted(recursive_ids)),
        fixed_point_converged=converged and not truncated,
        truncated=truncated,
        limitations=(
            "Tree-sitter JS/TS/TSX static analysis only; dynamic import(), CommonJS require(), "
            "computed property calls, closures, and third-party packages remain unresolved or "
            "unsupported.",
        ),
    )
