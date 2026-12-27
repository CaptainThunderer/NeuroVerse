"""Intraprocedural data-flow and conservative taint analysis for JavaScript & TypeScript.

Reuses NEUROVERSE's existing Tree-sitter parsers (``tree_sitter_javascript`` and
``tree_sitter_typescript`` via ``analyzers.tree_sitter_js._get_parser``). Zero new parser
dependencies, zero target code execution, and strictly intraprocedural scope.

All recognized JS/TS sanitizers are advisory-only: matching findings remain visible with
``confidence="low"`` and context caveats rather than being silently suppressed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from neuroverse.analyzers.tree_sitter_js import _get_parser, _language_key, _node_text
from neuroverse.intelligence.dataflow import DataFlowStep

MAX_FLOWS_PER_FUNCTION = 250

JS_SOURCE_HINTS: dict[str, str] = {
    "req.query": "http-query",
    "req.body": "http-body",
    "req.params": "http-param",
    "req.headers": "http-header",
    "window.location": "browser-url",
    "document.cookie": "browser-cookie",
    "process.env": "env",
    "process.argv": "cli-arg",
}

JS_SINK_RULES: dict[str, tuple[str, str]] = {
    "eval": ("code", "dynamic-code"),
    "Function": ("code", "dynamic-code"),
    "child_process.exec": ("shell", "shell-command"),
    "execSync": ("shell", "shell-command"),
    "exec": ("shell", "shell-command"),
    "db.query": ("sql", "sql-execution"),
    "query": ("sql", "sql-execution"),
    "document.write": ("html", "html-markup"),
    "res.send": ("html", "html-response"),
    "fs.readFile": ("path", "filesystem-read"),
    "fs.readFileSync": ("path", "filesystem-read"),
    "fs.writeFile": ("path", "filesystem-write"),
    "fs.writeFileSync": ("path", "filesystem-write"),
}

JS_PARTIAL_SANITIZERS: dict[str, tuple[str, str]] = {
    "DOMPurify.sanitize": (
        "html",
        "DOMPurify.sanitize covers HTML fragments only; verify non-HTML/JS/URL contexts.",
    ),
    "escapeHtml": (
        "html",
        "escapeHtml covers HTML text/quoted attributes only; verify JS/CSS/URL contexts.",
    ),
    "encodeURIComponent": (
        "html",
        "encodeURIComponent encodes URL query components only; not a general HTML/shell sanitizer.",
    ),
    "path.basename": (
        "path",
        "path.basename alone does not guarantee containment (check symlinks/reserved names).",
    ),
}

_FN_NODE_TYPES = frozenset(
    {"function_declaration", "method_definition", "arrow_function", "function_expression"}
)


@dataclass(frozen=True, slots=True)
class JsFunctionDataFlow:
    path: str
    language: str  # "javascript" | "typescript" | "tsx"
    scope: str
    line: int
    parameters: tuple[str, ...]
    steps: tuple[DataFlowStep, ...] = ()
    truncated: bool = False
    limitations: tuple[str, ...] = field(
        default=(
            "Intraprocedural Tree-sitter JS/TS analysis only; no cross-function summaries or "
            "dynamic property/closure alias resolution.",
        )
    )


@dataclass(frozen=True, slots=True)
class JsTaintFinding:
    path: str
    language: str
    scope: str
    source_rule: str
    source_line: int
    sink_rule: str
    sink_context: str
    sink_line: int
    status: str  # "potential" | "conditional"
    confidence: str  # "medium" | "low"
    variable: str
    advisory_notes: tuple[str, ...] = ()
    limitation: str = (
        "Intraprocedural JS/TS static taint estimate only; does not prove runtime exploitability."
    )


def _match_source(text: str) -> str | None:
    for prefix, rule in JS_SOURCE_HINTS.items():
        if prefix in text:
            return rule
    return None


def _match_sink(callee: str) -> tuple[str, str] | None:
    if callee in JS_SINK_RULES:
        return JS_SINK_RULES[callee]
    leaf = callee.rsplit(".", 1)[-1]
    if leaf in JS_SINK_RULES:
        return JS_SINK_RULES[leaf]
    return None


def _extract_param_names(fn_node: Any) -> list[str]:
    params_node = fn_node.child_by_field_name("parameters")
    if params_node is None:
        single = fn_node.child_by_field_name("parameter")
        return [_node_text(single)] if single is not None else []
    names: list[str] = []
    for ch in params_node.children:
        if ch.type == "identifier":
            names.append(_node_text(ch))
        elif ch.type in ("required_parameter", "optional_parameter"):
            pat = ch.child_by_field_name("pattern") or ch.child_by_field_name("name")
            if pat is not None and pat.type == "identifier":
                names.append(_node_text(pat))
        elif ch.type == "assignment_pattern":
            left = ch.child_by_field_name("left")
            if left is not None and left.type == "identifier":
                names.append(_node_text(left))
    return names


def _collect_identifiers(node: Any) -> list[str]:
    out: list[str] = []
    stack = [node]
    while stack:
        cur = stack.pop()
        if cur.type == "identifier":
            out.append(_node_text(cur))
            continue
        if cur.type in _FN_NODE_TYPES:
            continue
        stack.extend(reversed(cur.children))
    return out


def _unwrap_await(node: Any) -> Any:
    if node is not None and node.type == "await_expression":
        for ch in node.children:
            if ch.type != "await":
                return ch
    return node


def _fn_scope_name(fn_node: Any, fallback_idx: int) -> str:
    name_node = fn_node.child_by_field_name("name")
    if name_node is not None:
        return _node_text(name_node)
    parent = fn_node.parent
    if parent is not None and parent.type == "variable_declarator":
        p_name = parent.child_by_field_name("name")
        if p_name is not None:
            return _node_text(p_name)
    if parent is not None and parent.type == "pair":
        key = parent.child_by_field_name("key")
        if key is not None:
            return _node_text(key)
    return f"<anon:{fallback_idx}>"


def _iter_functions(root: Any) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []
    anon_counter = 0

    def _walk(node: Any, prefix: str) -> None:
        nonlocal anon_counter
        for ch in node.children:
            if ch.type == "class_declaration":
                cname_node = ch.child_by_field_name("name")
                cname = _node_text(cname_node) if cname_node else "<class>"
                _walk(ch, f"{prefix}{cname}.")
            elif ch.type in _FN_NODE_TYPES:
                anon_counter += 1
                scope = f"{prefix}{_fn_scope_name(ch, anon_counter)}"
                found.append((scope, ch))
            else:
                _walk(ch, prefix)

    _walk(root, "")
    return found


def _analyze_single_fn_dataflow(
    path: str, lang_key: str, scope: str, fn_node: Any
) -> JsFunctionDataFlow | None:
    body = fn_node.child_by_field_name("body")
    if body is None:
        return None
    params = _extract_param_names(fn_node)
    versions: dict[str, int] = {}
    steps: list[DataFlowStep] = []
    truncated = False
    cond_stack: list[str] = []
    fn_line = fn_node.start_point[0] + 1

    def _emit(step: DataFlowStep) -> None:
        nonlocal truncated
        if len(steps) >= MAX_FLOWS_PER_FUNCTION:
            truncated = True
            return
        steps.append(step)

    def _cur(name: str) -> str:
        ver = versions.get(name, 0)
        return f"{name}#{ver}" if ver > 0 else name

    def _new_def(name: str) -> tuple[str, str]:
        prev = versions.get(name, 0)
        nxt = prev + 1
        versions[name] = nxt
        return ("reassign" if prev > 0 else "assign"), f"{name}#{nxt}"

    for p in params:
        versions[p] = 1
        _emit(
            DataFlowStep(
                path=path,
                scope=scope,
                kind="param",
                source=f"<param:{p}>",
                target=f"{p}#1",
                line=fn_line,
                column=fn_node.start_point[1],
            )
        )

    def _rhs_label(expr: Any) -> str:
        unwrapped = _unwrap_await(expr)
        if unwrapped is None:
            return ""
        ids = _collect_identifiers(unwrapped)
        if unwrapped.type == "identifier":
            return _cur(_node_text(unwrapped))
        if len(ids) == 1 and unwrapped.type not in ("call_expression", "member_expression"):
            return _cur(ids[0])
        return _node_text(unwrapped)[:60]

    def _visit_block(node: Any) -> None:
        if truncated or node is None:
            return
        children = node.children if node.type == "statement_block" else [node]
        for stmt in children:
            if truncated:
                return
            st_type = stmt.type
            if st_type in ("lexical_declaration", "variable_declaration"):
                for decl in stmt.children:
                    if decl.type != "variable_declarator":
                        continue
                    name_n = decl.child_by_field_name("name")
                    val_n = decl.child_by_field_name("value")
                    if name_n is not None and name_n.type == "identifier" and val_n is not None:
                        kind, ver_name = _new_def(_node_text(name_n))
                        _emit(
                            DataFlowStep(
                                path=path,
                                scope=scope,
                                kind=kind,
                                source=_rhs_label(val_n),
                                target=ver_name,
                                line=stmt.start_point[0] + 1,
                                column=stmt.start_point[1],
                                conditional=bool(cond_stack),
                                condition=cond_stack[-1] if cond_stack else None,
                            )
                        )
            elif st_type == "expression_statement":
                expr = stmt.named_children[0] if stmt.named_children else None
                if expr is not None and expr.type == "assignment_expression":
                    left = expr.child_by_field_name("left")
                    right = expr.child_by_field_name("right")
                    if left is not None and left.type == "identifier" and right is not None:
                        kind, ver_name = _new_def(_node_text(left))
                        _emit(
                            DataFlowStep(
                                path=path,
                                scope=scope,
                                kind=kind,
                                source=_rhs_label(right),
                                target=ver_name,
                                line=stmt.start_point[0] + 1,
                                column=stmt.start_point[1],
                                conditional=bool(cond_stack),
                                condition=cond_stack[-1] if cond_stack else None,
                            )
                        )
            elif st_type == "return_statement":
                val_n = stmt.named_children[0] if stmt.named_children else None
                if val_n is not None:
                    _emit(
                        DataFlowStep(
                            path=path,
                            scope=scope,
                            kind="return",
                            source=_rhs_label(val_n),
                            target=f"<return:{scope}>",
                            line=stmt.start_point[0] + 1,
                            column=stmt.start_point[1],
                            conditional=bool(cond_stack),
                            condition=cond_stack[-1] if cond_stack else None,
                        )
                    )
            elif st_type == "if_statement":
                cond = stmt.child_by_field_name("condition")
                cons = stmt.child_by_field_name("consequence")
                alt = stmt.child_by_field_name("alternative")
                cond_txt = _node_text(cond)[:40] if cond else "if"
                cond_stack.append(cond_txt)
                if cons is not None:
                    _visit_block(cons)
                if alt is not None:
                    _visit_block(alt)
                cond_stack.pop()

    _visit_block(body)
    return JsFunctionDataFlow(
        path=path,
        language=lang_key,
        scope=scope,
        line=fn_line,
        parameters=tuple(params),
        steps=tuple(steps),
        truncated=truncated,
    )


def analyze_jsts_dataflow(path: str, source: str) -> list[JsFunctionDataFlow]:
    """Analyze intraprocedural JS/TS data-flow steps using Tree-sitter."""
    lang_key = _language_key(path)
    if lang_key is None:
        return []
    parser = _get_parser(lang_key)
    if parser is None:
        return []
    tree = parser.parse(source.encode("utf-8", errors="replace"))
    out: list[JsFunctionDataFlow] = []
    for scope, fn_node in _iter_functions(tree.root_node):
        fn_df = _analyze_single_fn_dataflow(path, lang_key, scope, fn_node)
        if fn_df is not None:
            out.append(fn_df)
    return out


def _analyze_single_fn_taint(
    path: str, lang_key: str, scope: str, fn_node: Any
) -> list[JsTaintFinding]:
    body = fn_node.child_by_field_name("body")
    if body is None:
        return []
    findings: list[JsTaintFinding] = []
    # var -> (source_rule, source_line, advisory_sanitizer_keys)
    tainted: dict[str, tuple[str, int, frozenset[str]]] = {}

    def _propagate(val_node: Any, line_no: int) -> tuple[str, int, frozenset[str]] | None:
        unwrapped = _unwrap_await(val_node)
        if unwrapped is None:
            return None
        txt = _node_text(unwrapped)
        found_san = frozenset(k for k in JS_PARTIAL_SANITIZERS if k in txt)
        src_rule = _match_source(txt)
        if src_rule is not None:
            return (src_rule, line_no, found_san)
        for nm in _collect_identifiers(unwrapped):
            if nm in tainted:
                r, ln, prev_san = tainted[nm]
                return (r, ln, prev_san | found_san)
        return None

    def _check_call(call_node: Any, line_no: int, conditional: bool) -> None:
        func_n = call_node.child_by_field_name("function")
        args_n = call_node.child_by_field_name("arguments")
        if func_n is None or args_n is None:
            return
        callee = _node_text(func_n)
        sink = _match_sink(callee)
        if sink is None:
            return
        sink_ctx, sink_rule = sink
        for arg in args_n.named_children:
            arg_txt = _node_text(arg)
            arg_san = {k for k in JS_PARTIAL_SANITIZERS if k in arg_txt}
            for nm in _collect_identifiers(arg):
                if nm not in tainted:
                    continue
                s_rule, s_line, prev_san = tainted[nm]
                notes = sorted(
                    {
                        JS_PARTIAL_SANITIZERS[k][1]
                        for k in (prev_san | arg_san)
                        if JS_PARTIAL_SANITIZERS[k][0] == sink_ctx
                    }
                )
                findings.append(
                    JsTaintFinding(
                        path=path,
                        language=lang_key,
                        scope=scope,
                        source_rule=s_rule,
                        source_line=s_line,
                        sink_rule=sink_rule,
                        sink_context=sink_ctx,
                        sink_line=line_no,
                        status="conditional" if conditional else "potential",
                        confidence="low" if (conditional or notes) else "medium",
                        variable=nm,
                        advisory_notes=tuple(notes),
                    )
                )

    def _walk_stmt(node: Any, conditional: bool) -> None:
        if node is None:
            return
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
                        prop = _propagate(val_n, ln)
                        vname = _node_text(name_n)
                        if prop is not None:
                            tainted[vname] = prop
                        else:
                            tainted.pop(vname, None)
            elif st == "expression_statement":
                expr = stmt.named_children[0] if stmt.named_children else None
                if expr is None:
                    continue
                if expr.type == "assignment_expression":
                    left = expr.child_by_field_name("left")
                    right = expr.child_by_field_name("right")
                    if left is not None and left.type == "identifier" and right is not None:
                        prop = _propagate(right, ln)
                        vname = _node_text(left)
                        if prop is not None:
                            tainted[vname] = prop
                        else:
                            tainted.pop(vname, None)
                elif expr.type == "call_expression":
                    _check_call(expr, ln, conditional)
            elif st == "return_statement":
                val_n = stmt.named_children[0] if stmt.named_children else None
                if val_n is not None and val_n.type == "call_expression":
                    _check_call(val_n, ln, conditional)
            elif st == "if_statement":
                cons = stmt.child_by_field_name("consequence")
                alt = stmt.child_by_field_name("alternative")
                if cons is not None:
                    _walk_stmt(cons, True)
                if alt is not None:
                    _walk_stmt(alt, True)

    _walk_stmt(body, False)
    return findings


def analyze_jsts_taint(path: str, source: str) -> list[JsTaintFinding]:
    """Conservative intraprocedural JS/TS taint analysis (advisory-only sanitizers)."""
    lang_key = _language_key(path)
    if lang_key is None:
        return []
    parser = _get_parser(lang_key)
    if parser is None:
        return []
    tree = parser.parse(source.encode("utf-8", errors="replace"))
    findings: list[JsTaintFinding] = []
    for scope, fn_node in _iter_functions(tree.root_node):
        findings.extend(_analyze_single_fn_taint(path, lang_key, scope, fn_node))
    return findings
