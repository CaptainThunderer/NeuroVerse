"""Rule-based static bug-pattern diagnostic engine (read-only AST analysis)."""

from __future__ import annotations

import ast
import hashlib
import warnings
from collections.abc import Sequence
from pathlib import Path

from neuroverse.config import ScanConfig
from neuroverse.models.code import ModuleInfo, ParseStatus
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.findings import Finding, FindingKind, Severity
from neuroverse.scanner.paths import read_bytes_safe

ANALYZER_NAME = "bug-diagnostics"
_TERMINATORS = (ast.Return, ast.Raise, ast.Break, ast.Continue)


def _bug_id(rule_id: str, path: str, symbol: str, line: int) -> str:
    digest = hashlib.sha1(f"{rule_id}:{path}:{symbol}:{line}".encode()).hexdigest()[:10]
    return f"F-{rule_id}-{digest}"


def _make_finding(
    rule_id: str,
    path: str,
    line: int,
    symbol: str,
    *,
    severity: Severity,
    confidence: Confidence,
    title: str,
    message: str,
    detail: str,
    explanation: str,
    why_it_matters: str,
    remediation: str,
) -> Finding:
    return Finding(
        id=_bug_id(rule_id, path, symbol, line),
        kind=FindingKind.BUG_PATTERN,
        severity=severity,
        title=title,
        message=message,
        confidence=confidence,
        node_ids=[f"module:{path}"],
        evidence=[
            Evidence(
                analyzer=ANALYZER_NAME,
                kind=EvidenceKind.AST,
                path=path,
                line=line,
                detail=detail,
                confidence=confidence,
            )
        ],
        rule_id=rule_id,
        explanation=explanation,
        why_it_matters=why_it_matters,
        remediation=remediation,
    )


def _check_block_unreachable(stmts: list[ast.stmt], path: str, out: list[Finding]) -> None:
    for idx, stmt in enumerate(stmts):
        if isinstance(stmt, _TERMINATORS) and idx + 1 < len(stmts):
            next_stmt = stmts[idx + 1]
            out.append(
                _make_finding(
                    "NV-BUG-001",
                    path,
                    next_stmt.lineno,
                    f"unreachable:{next_stmt.lineno}",
                    severity=Severity.WARNING,
                    confidence=Confidence.HIGH,
                    title="Unreachable statement after control-flow terminator",
                    message=(
                        f"{path}:{next_stmt.lineno} appears immediately after "
                        f"`{type(stmt).__name__.lower()}` and cannot execute."
                    ),
                    detail=f"statement after {type(stmt).__name__} at line {stmt.lineno}",
                    explanation="Control flow unconditionally exits the block before this line.",
                    why_it_matters=(
                        "Dead branches often indicate accidental early returns or logic errors."
                    ),
                    remediation="Remove unreachable code or fix the preceding conditional branch.",
                )
            )
            break
        for child_body_name in ("body", "orelse", "finalbody"):
            child_body = getattr(stmt, child_body_name, None)
            if isinstance(child_body, list):
                _check_block_unreachable(child_body, path, out)
        if isinstance(stmt, ast.Try):
            for handler in stmt.handlers:
                _check_block_unreachable(handler.body, path, out)


def build_bug_pattern_findings(
    root: Path,
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    config: ScanConfig,
    *,
    max_findings: int = 100,
) -> list[Finding]:
    """Run conservative AST bug-pattern diagnostics on parsed Python source modules."""
    if not config.enable_bug_diagnostics:
        return []

    file_roles = {f.path: f.role for f in files}
    findings: list[Finding] = []

    for mod in modules:
        if len(findings) >= max_findings:
            break
        if mod.language != "python" or mod.parse_status is not ParseStatus.PARSED:
            continue
        if file_roles.get(mod.path) in (FileRole.TEST, FileRole.GENERATED):
            continue
        try:
            source = read_bytes_safe(root / mod.path, config.max_file_size_bytes)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                tree = ast.parse(source, filename=mod.path)
        except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
            continue

        _check_block_unreachable(tree.body, mod.path, findings)

        with_open_ids: set[int] = set()
        for node in ast.walk(tree):
            if len(findings) >= max_findings:
                break
            if isinstance(node, (ast.With, ast.AsyncWith)):
                for item in node.items:
                    if isinstance(item.context_expr, ast.Call):
                        with_open_ids.add(id(item.context_expr))

        for node in ast.walk(tree):
            if len(findings) >= max_findings:
                break
            if isinstance(node, ast.ExceptHandler):
                is_bare = node.type is None
                is_swallow = len(node.body) == 1 and isinstance(node.body[0], ast.Pass)
                if is_bare or (
                    isinstance(node.type, ast.Name)
                    and node.type.id in ("Exception", "BaseException")
                    and is_swallow
                ):
                    findings.append(
                        _make_finding(
                            "NV-BUG-002",
                            mod.path,
                            node.lineno,
                            f"except:{node.lineno}",
                            severity=Severity.WARNING,
                            confidence=Confidence.HIGH if is_bare else Confidence.MEDIUM,
                            title="Over-broad or silent exception handler",
                            message=(
                                f"{mod.path}:{node.lineno} catches "
                                f"{'all exceptions' if is_bare else 'Exception'} "
                                f"{'and silently passes' if is_swallow else 'without narrowing'}."
                            ),
                            detail="bare except or `except Exception: pass`",
                            explanation=(
                                "Broad exception handlers can mask KeyboardInterrupt or real bugs."
                            ),
                            why_it_matters=(
                                "Silent failure hides root causes and complicates debugging."
                            ),
                            remediation=(
                                "Catch specific exception types and log or handle the error."
                            ),
                        )
                    )
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for default in (*node.args.defaults, *node.args.kw_defaults):
                    if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                        findings.append(
                            _make_finding(
                                "NV-BUG-003",
                                mod.path,
                                node.lineno,
                                f"mutable_default:{node.name}",
                                severity=Severity.WARNING,
                                confidence=Confidence.HIGH,
                                title="Mutable default argument in function signature",
                                message=(
                                    f"`{node.name}` at {mod.path}:{node.lineno} uses a mutable "
                                    f"{type(default).__name__.lower()} literal as a default."
                                ),
                                detail=f"mutable default {type(default).__name__} in {node.name}()",
                                explanation=(
                                    "Python evaluates default arguments once at definition time."
                                ),
                                why_it_matters=(
                                    "Mutating the default leaks state across subsequent calls."
                                ),
                                remediation=(
                                    "Use `None` as default and initialize inside the function body."
                                ),
                            )
                        )
                        break
            elif isinstance(node, ast.Compare):
                for op, comp in zip(node.ops, node.comparators, strict=False):
                    if (
                        isinstance(op, (ast.Is, ast.IsNot))
                        and isinstance(comp, ast.Constant)
                        and isinstance(comp.value, (str, int, float, bytes))
                        and not isinstance(comp.value, bool)
                    ):
                        findings.append(
                            _make_finding(
                                "NV-BUG-004",
                                mod.path,
                                node.lineno,
                                f"identity_literal:{node.lineno}",
                                severity=Severity.WARNING,
                                confidence=Confidence.HIGH,
                                title="Identity comparison (`is`) against a literal value",
                                message=(
                                    f"{mod.path}:{node.lineno} compares a value with a literal "
                                    "using `is` / `is not` instead of `==` / `!=`."
                                ),
                                detail="identity check (`is`/`is not`) with constant literal",
                                explanation="`is` checks object identity, not value equality.",
                                why_it_matters=(
                                    "String/int interning is implementation-defined "
                                    "and unreliable."
                                ),
                                remediation=(
                                    "Replace `is` / `is not` with `==` / `!=` for value checks."
                                ),
                            )
                        )
            elif (
                isinstance(node, ast.Call)
                and id(node) not in with_open_ids
                and isinstance(node.func, ast.Name)
                and node.func.id == "open"
            ):
                findings.append(
                    _make_finding(
                        "NV-BUG-005",
                        mod.path,
                        node.lineno,
                        f"open_no_with:{node.lineno}",
                        severity=Severity.INFO,
                        confidence=Confidence.MEDIUM,
                        title="File opened without a `with` context manager",
                        message=(
                            f"{mod.path}:{node.lineno} calls `open(...)` outside a `with` block."
                        ),
                        detail="`open(...)` not directly managed by `with` statement",
                        explanation=(
                            "Without `with`, file handles wait for garbage collection "
                            "or leak on error."
                        ),
                        why_it_matters="Leaked descriptors can exhaust OS handles on Windows.",
                        remediation="Wrap `open(...)` in `with open(...) as handle:`.",
                    )
                )

    findings.sort(
        key=lambda f: (f.rule_id or "", f.evidence[0].path or "", f.evidence[0].line or 0)
    )
    return findings
