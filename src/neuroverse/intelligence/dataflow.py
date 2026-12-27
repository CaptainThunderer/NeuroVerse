"""Intraprocedural data-flow foundation for Python using stdlib ``ast``.

Tracks variable definitions, versioned reassignments (``name#1``, ``name#2``), parameter
origins, call arguments, attribute access, conditional branch context, and return values
inside each individual function or method. Does *not* claim full compiler-grade SSA or
cross-file interprocedural flow.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

MAX_FLOWS_PER_FUNCTION = 250


@dataclass(frozen=True, slots=True)
class DataFlowStep:
    path: str
    scope: str
    kind: str  # "param" | "assign" | "reassign" | "call_arg" | "return"
    source: str
    target: str
    line: int
    column: int
    conditional: bool = False
    condition: str | None = None
    confidence: str = "high"


@dataclass(frozen=True, slots=True)
class FunctionDataFlow:
    path: str
    scope: str
    line: int
    parameters: tuple[str, ...]
    steps: tuple[DataFlowStep, ...] = ()
    truncated: bool = False
    limitations: tuple[str, ...] = field(
        default=("Intraprocedural Python AST analysis only; no cross-function summaries.",)
    )


def _expr_label(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_expr_label(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return f"{_expr_label(node.func)}(...)"
    if isinstance(node, ast.Subscript):
        return f"{_expr_label(node.value)}[...]"
    if isinstance(node, ast.Constant):
        return repr(node.value)[:40]
    if isinstance(node, ast.JoinedStr):
        return "f-string"
    if isinstance(node, ast.BinOp):
        return f"{_expr_label(node.left)} op {_expr_label(node.right)}"
    return type(node).__name__


def _collect_names(node: ast.AST) -> list[str]:
    out: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            out.append(child.id)
    return out


class _FnFlowWalker:
    def __init__(self, path: str, scope: str, params: list[str]) -> None:
        self.path = path
        self.scope = scope
        self.versions: dict[str, int] = {}
        self.steps: list[DataFlowStep] = []
        self.truncated = False
        self.cond_stack: list[str] = []

        for p in params:
            self.versions[p] = 1
            self._emit(
                DataFlowStep(
                    path=path,
                    scope=scope,
                    kind="param",
                    source=f"<param:{p}>",
                    target=f"{p}#1",
                    line=1,
                    column=0,
                )
            )

    def _emit(self, step: DataFlowStep) -> None:
        if len(self.steps) >= MAX_FLOWS_PER_FUNCTION:
            self.truncated = True
            return
        self.steps.append(step)

    def _cur(self, name: str) -> str:
        ver = self.versions.get(name, 0)
        return f"{name}#{ver}" if ver > 0 else name

    def _new_def(self, name: str) -> tuple[str, str]:
        prev = self.versions.get(name, 0)
        nxt = prev + 1
        self.versions[name] = nxt
        kind = "reassign" if prev > 0 else "assign"
        return kind, f"{name}#{nxt}"

    def visit_stmts(self, stmts: list[ast.stmt]) -> None:
        for stmt in stmts:
            if self.truncated:
                return
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                # Nested scopes are analyzed separately by analyze_python_dataflow.
                continue
            if isinstance(stmt, ast.Assign):
                rhs_names = _collect_names(stmt.value)
                rhs_label = (
                    self._cur(rhs_names[0]) if len(rhs_names) == 1 else _expr_label(stmt.value)
                )
                for tgt in stmt.targets:
                    if isinstance(tgt, ast.Name):
                        kind, versioned = self._new_def(tgt.id)
                        self._emit(
                            DataFlowStep(
                                path=self.path,
                                scope=self.scope,
                                kind=kind,
                                source=rhs_label,
                                target=versioned,
                                line=stmt.lineno,
                                column=stmt.col_offset,
                                conditional=bool(self.cond_stack),
                                condition=self.cond_stack[-1] if self.cond_stack else None,
                            )
                        )
            elif (
                isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name) and stmt.value
            ):
                rhs_names = _collect_names(stmt.value)
                rhs_label = (
                    self._cur(rhs_names[0]) if len(rhs_names) == 1 else _expr_label(stmt.value)
                )
                kind, versioned = self._new_def(stmt.target.id)
                self._emit(
                    DataFlowStep(
                        path=self.path,
                        scope=self.scope,
                        kind=kind,
                        source=rhs_label,
                        target=versioned,
                        line=stmt.lineno,
                        column=stmt.col_offset,
                        conditional=bool(self.cond_stack),
                        condition=self.cond_stack[-1] if self.cond_stack else None,
                    )
                )
            elif isinstance(stmt, ast.Return) and stmt.value is not None:
                rhs_names = _collect_names(stmt.value)
                src = self._cur(rhs_names[0]) if len(rhs_names) == 1 else _expr_label(stmt.value)
                self._emit(
                    DataFlowStep(
                        path=self.path,
                        scope=self.scope,
                        kind="return",
                        source=src,
                        target=f"<return:{self.scope}>",
                        line=stmt.lineno,
                        column=stmt.col_offset,
                        conditional=bool(self.cond_stack),
                        condition=self.cond_stack[-1] if self.cond_stack else None,
                    )
                )
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                callee = _expr_label(stmt.value.func).removesuffix("(...)")
                for arg in stmt.value.args:
                    arg_names = _collect_names(arg)
                    src = self._cur(arg_names[0]) if len(arg_names) == 1 else _expr_label(arg)
                    self._emit(
                        DataFlowStep(
                            path=self.path,
                            scope=self.scope,
                            kind="call_arg",
                            source=src,
                            target=f"{callee}(...)",
                            line=stmt.lineno,
                            column=stmt.col_offset,
                            conditional=bool(self.cond_stack),
                            condition=self.cond_stack[-1] if self.cond_stack else None,
                        )
                    )
            elif isinstance(stmt, ast.If):
                label = _expr_label(stmt.test)
                self.cond_stack.append(label)
                self.visit_stmts(stmt.body)
                self.cond_stack.pop()
                if stmt.orelse:
                    self.cond_stack.append(f"not ({label})")
                    self.visit_stmts(stmt.orelse)
                    self.cond_stack.pop()
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
                self.cond_stack.append("loop")
                self.visit_stmts(stmt.body)
                self.cond_stack.pop()
            elif isinstance(stmt, ast.Try):
                self.visit_stmts(stmt.body)
                for h in stmt.handlers:
                    self.visit_stmts(h.body)
                self.visit_stmts(stmt.finalbody)


def analyze_python_dataflow(path: str, source: str) -> list[FunctionDataFlow]:
    """Run intraprocedural data-flow analysis on every function/method in Python ``source``."""
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError:
        return []

    results: list[FunctionDataFlow] = []

    def _visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                _visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                scope = f"{prefix}{child.name}"
                params = [a.arg for a in child.args.args]
                walker = _FnFlowWalker(path, scope, params)
                walker.visit_stmts(child.body)
                results.append(
                    FunctionDataFlow(
                        path=path,
                        scope=scope,
                        line=child.lineno,
                        parameters=tuple(params),
                        steps=tuple(walker.steps),
                        truncated=walker.truncated,
                    )
                )
                _visit(child, f"{scope}.")

    _visit(tree)
    return results
