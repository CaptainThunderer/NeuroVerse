"""Optional offline security-pattern diagnostic engine (separate from core architecture scan)."""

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

ANALYZER_NAME = "security-diagnostics"
_SECRET_VAR_HINTS = ("password", "passwd", "secret", "api_key", "apikey", "token", "private_key")


def _sec_id(rule_id: str, path: str, line: int, key: str) -> str:
    digest = hashlib.sha1(f"{rule_id}:{path}:{line}:{key}".encode()).hexdigest()[:10]
    return f"F-{rule_id}-{digest}"


def _sec_finding(
    rule_id: str,
    path: str,
    line: int,
    key: str,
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
        id=_sec_id(rule_id, path, line, key),
        kind=FindingKind.SECURITY_PATTERN,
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


def _call_dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _call_dotted_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""


def run_security_analysis(
    root: Path,
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    config: ScanConfig,
    *,
    max_findings: int = 100,
) -> list[Finding]:
    """Run offline static security pattern checks. Does not execute scanned code."""
    file_roles = {f.path: f.role for f in files}
    findings: list[Finding] = []

    # 1. Sensitive files present in repository tree (never read their contents)
    for f in files:
        if len(findings) >= max_findings:
            break
        if f.sensitive:
            findings.append(
                Finding(
                    id=_sec_id("NV-SEC-005", f.path, 1, "sensitive-file"),
                    kind=FindingKind.SECURITY_PATTERN,
                    severity=Severity.WARNING,
                    title="Sensitive credential or key file present in repository",
                    message=f"Sensitive file `{f.path}` was detected (content not read).",
                    confidence=Confidence.HIGH,
                    node_ids=[f"file:{f.path}"],
                    evidence=[
                        Evidence(
                            analyzer=ANALYZER_NAME,
                            kind=EvidenceKind.FILESYSTEM,
                            path=f.path,
                            line=1,
                            detail="Matched sensitive filename rule.",
                            confidence=Confidence.HIGH,
                        )
                    ],
                    rule_id="NV-SEC-005",
                    explanation="Filename matches credential or private key patterns.",
                    why_it_matters="Committed secrets can leak credentials if pushed or packaged.",
                    remediation="Exclude sensitive files via .gitignore and rotate if exposed.",
                )
            )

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

        for node in ast.walk(tree):
            if len(findings) >= max_findings:
                break
            if isinstance(node, ast.Assign):
                if (
                    isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                    and len(node.value.value) >= 8
                ):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name):
                            low = tgt.id.lower()
                            if any(h in low for h in _SECRET_VAR_HINTS):
                                findings.append(
                                    _sec_finding(
                                        "NV-SEC-001",
                                        mod.path,
                                        node.lineno,
                                        tgt.id,
                                        severity=Severity.WARNING,
                                        confidence=Confidence.MEDIUM,
                                        title="Possible hardcoded credential or secret literal",
                                        message=(
                                            f"`{tgt.id}` at {mod.path}:{node.lineno} is assigned a "
                                            "hardcoded string literal (value redacted)."
                                        ),
                                        detail=f"assignment to `{tgt.id}` = <REDACTED>",
                                        explanation=(
                                            "Variable name matches credential/token conventions."
                                        ),
                                        why_it_matters=(
                                            "Hardcoded secrets risk credential exposure in VCS."
                                        ),
                                        remediation=(
                                            "Load secrets from env vars or a secret manager."
                                        ),
                                    )
                                )
            elif isinstance(node, ast.Call):
                callee = _call_dotted_name(node.func)
                if callee in ("pickle.load", "pickle.loads", "marshal.loads", "yaml.unsafe_load"):
                    findings.append(
                        _sec_finding(
                            "NV-SEC-002",
                            mod.path,
                            node.lineno,
                            callee,
                            severity=Severity.ERROR,
                            confidence=Confidence.HIGH,
                            title="Unsafe deserialization call",
                            message=f"{mod.path}:{node.lineno} calls `{callee}(...)`.",
                            detail=f"unsafe deserializer `{callee}`",
                            explanation=(
                                "Deserializing untrusted payloads can execute arbitrary code."
                            ),
                            why_it_matters=(
                                "Attackers supplying crafted payloads gain code execution."
                            ),
                            remediation=(
                                "Use safe formats (JSON, yaml.safe_load) for untrusted data."
                            ),
                        )
                    )
                elif callee == "yaml.load":
                    has_safe_loader = any(
                        kw.arg == "Loader" and "SafeLoader" in _call_dotted_name(kw.value)
                        for kw in node.keywords
                    )
                    if not has_safe_loader:
                        findings.append(
                            _sec_finding(
                                "NV-SEC-002",
                                mod.path,
                                node.lineno,
                                "yaml.load",
                                severity=Severity.WARNING,
                                confidence=Confidence.HIGH,
                                title="yaml.load() called without SafeLoader",
                                message=(
                                    f"{mod.path}:{node.lineno} calls `yaml.load(...)` "
                                    "without SafeLoader."
                                ),
                                detail="`yaml.load` missing `Loader=yaml.SafeLoader`",
                                explanation=(
                                    "Default or unsafe YAML loaders can instantiate "
                                    "arbitrary objects."
                                ),
                                why_it_matters=(
                                    "Untrusted YAML input can trigger arbitrary code execution."
                                ),
                                remediation=(
                                    "Use `yaml.safe_load(...)` or pass "
                                    "`Loader=yaml.SafeLoader`."
                                ),
                            )
                        )
                elif callee in ("os.system", "eval", "exec") or (
                    callee.startswith("subprocess.")
                    and any(
                        kw.arg == "shell"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is True
                        for kw in node.keywords
                    )
                ):
                    findings.append(
                        _sec_finding(
                            "NV-SEC-003",
                            mod.path,
                            node.lineno,
                            callee,
                            severity=Severity.WARNING,
                            confidence=Confidence.HIGH,
                            title="Risky shell or dynamic code execution",
                            message=f"{mod.path}:{node.lineno} invokes `{callee}`.",
                            detail=f"risky execution call `{callee}`",
                            explanation=(
                                "Shell invocation or eval/exec increases command-injection risk."
                            ),
                            why_it_matters=(
                                "Unvalidated input reaching shell/eval executes "
                                "arbitrary commands."
                            ),
                            remediation=(
                                "Pass argument lists with `shell=False` or avoid eval/exec."
                            ),
                        )
                    )
                elif callee in ("hashlib.md5", "hashlib.sha1"):
                    used_for_sec = not any(
                        kw.arg == "usedforsecurity"
                        and isinstance(kw.value, ast.Constant)
                        and kw.value.value is False
                        for kw in node.keywords
                    )
                    if used_for_sec:
                        findings.append(
                            _sec_finding(
                                "NV-SEC-004",
                                mod.path,
                                node.lineno,
                                callee,
                                severity=Severity.INFO,
                                confidence=Confidence.MEDIUM,
                                title="Weak cryptographic hash function usage",
                                message=f"{mod.path}:{node.lineno} uses `{callee}`.",
                                detail=f"weak hash `{callee}` without usedforsecurity=False",
                                explanation="MD5 and SHA-1 are vulnerable to collision attacks.",
                                why_it_matters=(
                                    "Weak hashes should not be used for integrity or passwords."
                                ),
                                remediation=(
                                    "Use SHA-256+ or pass `usedforsecurity=False` "
                                    "for non-security uses."
                                ),
                            )
                        )

    findings.sort(
        key=lambda f: (f.rule_id or "", f.evidence[0].path or "", f.evidence[0].line or 0)
    )
    return findings
