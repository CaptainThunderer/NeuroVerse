"""Internal/external dependency analysis, cycle detection, and findings."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from neuroverse.models.code import ImportResolution, ModuleInfo
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem
from neuroverse.models.findings import Finding, FindingKind, Severity
from neuroverse.models.intelligence import CircularDependency
from neuroverse.names import KNOWN_IMPORT_TO_DISTRIBUTION, normalize_python_name


def _stable_id(prefix: str, key: str) -> str:
    return f"{prefix}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def detect_circular_dependencies(modules: Sequence[ModuleInfo]) -> list[CircularDependency]:
    """Find elementary cycles in the internal module import graph."""
    py_modules = [m for m in modules if m.language == "python"]
    adj: dict[str, list[str]] = {}
    for mod in py_modules:
        targets = sorted(
            {
                imp.target_path
                for imp in mod.imports
                if imp.resolution is ImportResolution.INTERNAL
                and imp.target_path
                and imp.target_path != mod.path
            }
        )
        adj[mod.path] = targets

    seen_canonical: set[tuple[str, ...]] = set()
    cycles: list[CircularDependency] = []

    def canonical(cyc: list[str]) -> tuple[str, ...]:
        min_idx = min(range(len(cyc)), key=lambda i: cyc[i])
        return tuple(cyc[min_idx:] + cyc[:min_idx])

    for start in sorted(adj):
        stack: list[str] = [start]
        on_stack: set[str] = {start}

        def dfs(curr: str, root: str) -> None:
            if len(cycles) >= 50:
                return
            for nxt in adj.get(curr, ()):
                if nxt == root and len(stack) >= 2:
                    canon = canonical(stack)
                    if canon not in seen_canonical:
                        seen_canonical.add(canon)
                        cycles.append(
                            CircularDependency(
                                cycle=[*canon, canon[0]],
                                node_ids=[f"module:{p}" for p in canon] + [f"file:{p}" for p in canon],
                            )
                        )
                elif nxt not in on_stack and nxt > root and len(stack) < 12:
                    on_stack.add(nxt)
                    stack.append(nxt)
                    dfs(nxt, root)
                    stack.pop()
                    on_stack.remove(nxt)

        dfs(start, start)

    return cycles


def analyze_dependencies(
    modules: Sequence[ModuleInfo],
    dependencies: Sequence[DependencyDecl],
) -> tuple[list[CircularDependency], list[str], list[str], list[Finding]]:
    """Analyze internal cycles, unresolved imports, and undeclared external packages."""
    cycles = detect_circular_dependencies(modules)
    declared_py = {
        d.normalized_name
        for d in dependencies
        if d.ecosystem is DependencyEcosystem.PYTHON
    }

    findings: list[Finding] = []
    unresolved_list: list[str] = []
    undeclared_list: list[str] = []

    for cyc in cycles:
        chain = " -> ".join(cyc.cycle)
        findings.append(
            Finding(
                id=_stable_id(FindingKind.CIRCULAR_DEPENDENCY.value, chain),
                kind=FindingKind.CIRCULAR_DEPENDENCY,
                severity=Severity.WARNING,
                title=f"Circular dependency ({len(cyc.cycle) - 1} modules)",
                message=f"Internal import cycle detected: {chain}",
                confidence=Confidence.HIGH,
                node_ids=cyc.node_ids,
                evidence=[
                    Evidence(
                        analyzer="dependency-intelligence",
                        kind=EvidenceKind.AST,
                        path=cyc.cycle[0],
                        detail=chain,
                        confidence=Confidence.HIGH,
                    )
                ],
            )
        )

    seen_undeclared: set[tuple[str, str]] = set()
    for mod in modules:
        if mod.language != "python":
            continue
        for imp in mod.imports:
            if imp.resolution is ImportResolution.UNRESOLVED:
                stmt = imp.statement()
                unresolved_list.append(f"{mod.path}:{imp.line}: {stmt}")
                findings.append(
                    Finding(
                        id=_stable_id(FindingKind.UNRESOLVED_IMPORT.value, f"{mod.path}:{stmt}"),
                        kind=FindingKind.UNRESOLVED_IMPORT,
                        severity=Severity.WARNING,
                        title=f"Unresolved internal import in {mod.path}",
                        message=f"Could not resolve `{stmt}` to a repository module.",
                        confidence=imp.confidence,
                        node_ids=[f"module:{mod.path}", f"file:{mod.path}"],
                        evidence=[
                            Evidence(
                                analyzer="dependency-intelligence",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=imp.line,
                                detail=stmt,
                                confidence=imp.confidence,
                            )
                        ],
                    )
                )
            elif imp.resolution is ImportResolution.EXTERNAL and imp.top_level:
                dist = KNOWN_IMPORT_TO_DISTRIBUTION.get(
                    imp.top_level.lower(), normalize_python_name(imp.top_level)
                )
                if declared_py and dist not in declared_py:
                    key = (mod.path, dist)
                    if key not in seen_undeclared:
                        seen_undeclared.add(key)
                        undeclared_list.append(f"{mod.path}: {dist}")
                        findings.append(
                            Finding(
                                id=_stable_id(
                                    FindingKind.UNDECLARED_DEPENDENCY.value, f"{mod.path}:{dist}"
                                ),
                                kind=FindingKind.UNDECLARED_DEPENDENCY,
                                severity=Severity.INFO,
                                title=f"External import `{dist}` not in Python manifest",
                                message=f"`{mod.path}` imports `{imp.top_level}` (`{dist}`), "
                                "which was not found in scanned Python manifests.",
                                confidence=Confidence.MEDIUM,
                                node_ids=[
                                    f"module:{mod.path}",
                                    f"ext:python:{normalize_python_name(imp.top_level)}",
                                ],
                                evidence=[
                                    Evidence(
                                        analyzer="dependency-intelligence",
                                        kind=EvidenceKind.AST,
                                        path=mod.path,
                                        line=imp.line,
                                        detail=imp.statement(),
                                        confidence=Confidence.MEDIUM,
                                    )
                                ],
                            )
                        )

    return cycles, sorted(set(undeclared_list)), sorted(set(unresolved_list)), findings
