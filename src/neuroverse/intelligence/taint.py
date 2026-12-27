"""Conservative intraprocedural taint analysis for Python.

Tracks explicit source -> propagation -> sink flows with *context-sensitive* sanitizers:
an HTML escaper clears ``html`` taint only (never ``sql``, ``shell``, or ``code`` taint).
Findings are reported as ``potential`` or ``conditional`` flows — never claimed as proven
exploits.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass

from neuroverse.intelligence.dataflow import _collect_names, _expr_label

SOURCE_HINTS: dict[str, str] = {
    "request.args": "http-query",
    "request.form": "http-form",
    "request.json": "http-body",
    "request.get_json": "http-body",
    "request.headers": "http-header",
    "input": "stdin",
    "os.environ": "env",
    "os.getenv": "env",
    "sys.argv": "cli-arg",
}

SINK_RULES: dict[str, tuple[str, str]] = {
    "execute": ("sql", "sql-execution"),
    "executemany": ("sql", "sql-execution"),
    "os.system": ("shell", "shell-command"),
    "os.popen": ("shell", "shell-command"),
    "subprocess.run": ("shell", "shell-command"),
    "subprocess.Popen": ("shell", "shell-command"),
    "subprocess.call": ("shell", "shell-command"),
    "eval": ("code", "dynamic-code"),
    "exec": ("code", "dynamic-code"),
    "render_template_string": ("html", "html-template"),
    "Markup": ("html", "html-markup"),
    "open": ("path", "filesystem-open"),
}

# No sanitizer unconditionally clears taint without verifying exact output/shell/path context.
# All recognized sanitizers are recorded as advisory notes while keeping findings visible
# at ``confidence="low"`` so developers verify the exact sink context (HTML text vs JS/CSS/URL,
# POSIX shell vs cmd.exe/PowerShell, basename vs symlink/containment).
SANITIZERS: dict[str, frozenset[str]] = {}

PARTIAL_SANITIZERS: dict[str, tuple[str, str]] = {
    "html.escape": (
        "html",
        "html.escape covers HTML text/quoted attributes only; verify context is not JS/CSS/URL.",
    ),
    "bleach.clean": (
        "html",
        "bleach.clean covers HTML fragments only; verify allowed tags/attrs and non-HTML contexts.",
    ),
    "shlex.quote": (
        "shell",
        "shlex.quote is POSIX-shell-only; verify target interpreter is not cmd.exe/PowerShell.",
    ),
    "os.path.basename": (
        "path",
        "os.path.basename alone does not guarantee containment (check symlinks/reserved names).",
    ),
}


@dataclass(frozen=True, slots=True)
class TaintFinding:
    path: str
    scope: str
    source_rule: str
    source_line: int
    sink_rule: str
    sink_context: str
    sink_line: int
    status: str  # "potential" | "conditional"
    confidence: str  # "medium" | "low"
    variable: str
    sanitized_other_contexts: tuple[str, ...] = ()
    advisory_notes: tuple[str, ...] = ()
    limitation: str = (
        "Intraprocedural static taint estimate only; does not prove runtime exploitability."
    )


def _match_source(expr_text: str) -> str | None:
    for prefix, rule in SOURCE_HINTS.items():
        if prefix in expr_text:
            return rule
    return None


def _match_sanitizer(expr_text: str) -> frozenset[str]:
    cleared: set[str] = set()
    for name, ctxs in SANITIZERS.items():
        if name in expr_text:
            cleared.update(ctxs)
    return frozenset(cleared)


def _match_partial_sanitizer(expr_text: str, sink_ctx: str) -> list[str]:
    notes: list[str] = []
    for name, (ctx, note) in PARTIAL_SANITIZERS.items():
        if name in expr_text and ctx == sink_ctx:
            notes.append(note)
    return notes


def _match_sink(func_text: str) -> tuple[str, str] | None:
    if func_text in SINK_RULES:
        return SINK_RULES[func_text]
    leaf = func_text.rsplit(".", 1)[-1]
    if leaf in SINK_RULES:
        return SINK_RULES[leaf]
    return None


def analyze_python_taint(path: str, source: str) -> list[TaintFinding]:
    """Find conservative intraprocedural source-to-sink taint flows in Python ``source``."""
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError:
        return []

    findings: list[TaintFinding] = []

    def _scan_fn(fn_node: ast.FunctionDef | ast.AsyncFunctionDef, scope: str) -> None:
        # var -> (source_rule, source_line, cleared_contexts, partial_notes)
        tainted: dict[str, tuple[str, int, frozenset[str], frozenset[str]]] = {}

        def _walk_stmts(stmts: list[ast.stmt], conditional: bool) -> None:
            for stmt in stmts:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if isinstance(stmt, ast.Assign):
                    expr_txt = _expr_label(stmt.value)
                    src_rule = _match_source(expr_txt)
                    san = _match_sanitizer(expr_txt)
                    part_notes = frozenset(name for name in PARTIAL_SANITIZERS if name in expr_txt)
                    propagated: tuple[str, int, frozenset[str], frozenset[str]] | None = None
                    if src_rule is not None:
                        propagated = (src_rule, stmt.lineno, san, part_notes)
                    else:
                        for nm in _collect_names(stmt.value):
                            if nm in tainted:
                                r, ln, prev_san, prev_part = tainted[nm]
                                propagated = (r, ln, prev_san | san, prev_part | part_notes)
                                break
                    for tgt in stmt.targets:
                        if isinstance(tgt, ast.Name):
                            if propagated is not None:
                                tainted[tgt.id] = propagated
                            else:
                                tainted.pop(tgt.id, None)
                elif isinstance(stmt, ast.If):
                    _walk_stmts(stmt.body, True)
                    _walk_stmts(stmt.orelse, True)
                elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                    _walk_stmts(stmt.body, True)
                elif (isinstance(stmt, (ast.Expr, ast.Return))) and isinstance(
                    stmt.value, ast.Call
                ):
                    callee = _expr_label(stmt.value.func).removesuffix("(...)")
                    sink = _match_sink(callee)
                    if sink is None:
                        continue
                    sink_ctx, sink_rule = sink
                    for arg in stmt.value.args:
                        arg_txt = _expr_label(arg)
                        arg_san = _match_sanitizer(arg_txt)
                        arg_partial = _match_partial_sanitizer(arg_txt, sink_ctx)
                        for nm in _collect_names(arg):
                            if nm not in tainted:
                                continue
                            s_rule, s_line, cleared, prev_partial = tainted[nm]
                            all_cleared = cleared | arg_san
                            if sink_ctx in all_cleared:
                                continue  # Sanitized for THIS specific sink context
                            notes = sorted(
                                set(arg_partial)
                                | {
                                    PARTIAL_SANITIZERS[p][1]
                                    for p in prev_partial
                                    if PARTIAL_SANITIZERS[p][0] == sink_ctx
                                }
                            )
                            is_low = conditional or bool(notes)
                            findings.append(
                                TaintFinding(
                                    path=path,
                                    scope=scope,
                                    source_rule=s_rule,
                                    source_line=s_line,
                                    sink_rule=sink_rule,
                                    sink_context=sink_ctx,
                                    sink_line=stmt.lineno,
                                    status="conditional" if conditional else "potential",
                                    confidence="low" if is_low else "medium",
                                    variable=nm,
                                    sanitized_other_contexts=tuple(sorted(all_cleared)),
                                    advisory_notes=tuple(notes),
                                )
                            )

        _walk_stmts(fn_node.body, False)

    def _visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                _visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = f"{prefix}{child.name}"
                _scan_fn(child, scope)
                _visit(child, f"{scope}.")

    _visit(tree)
    return findings
