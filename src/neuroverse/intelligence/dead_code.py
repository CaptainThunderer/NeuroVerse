"""M14.2 — Conservative dead-code, unused import, and unused symbol detection."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Sequence
from pathlib import PurePosixPath

from neuroverse.models.code import ModuleInfo, ParseStatus, SymbolKind
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.findings import Severity
from neuroverse.models.graph import ArchitectureGraph, EdgeKind
from neuroverse.models.intelligence import DeadCodeConfidence, DeadCodeFinding, DeadCodeKind
from neuroverse.models.routes import RouteDef
from neuroverse.models.testing import DiscoveredTestSuite

_FRAMEWORK_DECORATOR_HINTS = (
    "route",
    "get",
    "post",
    "put",
    "delete",
    "patch",
    "head",
    "options",
    "websocket",
    "command",
    "callback",
    "fixture",
    "validator",
    "field_validator",
    "model_validator",
    "computed_field",
    "property",
    "abstractmethod",
    "override",
    "asynccontextmanager",
    "contextmanager",
    "lru_cache",
    "receiver",
    "register",
    "on_event",
    "middleware",
    "exception_handler",
    "errorhandler",
    "before_request",
    "after_request",
    "teardown_",
    "depends",
    "typer",
    "click",
    "subscribe",
    "handler",
    "plugin",
)

_FRAMEWORK_HOOK_NAMES = frozenset(
    {
        "main",
        "cli",
        "app",
        "create_app",
        "analyze",
        "run",
        "handle",
        "setup",
        "teardown",
        "configure",
        "lifespan",
        "default",
        "render",
    }
)

_FRAMEWORK_BASES = frozenset(
    {
        "BaseModel",
        "NeuroModel",
        "Analyzer",
        "Enum",
        "StrEnum",
        "IntEnum",
        "Protocol",
        "ABC",
        "Exception",
    }
)


def _dead_id(kind: DeadCodeKind, key: str) -> str:
    return f"dead:{kind.value}:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def _to_ev_confidence(dc: DeadCodeConfidence) -> Confidence:
    if dc is DeadCodeConfidence.CONFIRMED:
        return Confidence.HIGH
    if dc is DeadCodeConfidence.LIKELY:
        return Confidence.MEDIUM
    return Confidence.LOW


def _has_framework_decorator(decorators: Sequence[str]) -> bool:
    for dec in decorators:
        low = dec.lower()
        if any(h in low for h in _FRAMEWORK_DECORATOR_HINTS):
            return True
    return False


def _is_entry_module(mod: ModuleInfo, file_info: FileInfo | None) -> bool:
    name = PurePosixPath(mod.path).name.lower()
    if mod.is_entry_point:
        return True
    if name in (
        "__init__.py",
        "__main__.py",
        "conftest.py",
        "setup.py",
        "main.py",
        "app.py",
        "manage.py",
    ):
        return True
    if name.startswith(("main.", "index.", "vite.config.", "vitest.config.", "playwright.config.")):
        return True
    return file_info is not None and file_info.role in (
        FileRole.TEST,
        FileRole.CONFIG,
        FileRole.DOCS,
        FileRole.MANIFEST,
        FileRole.GENERATED,
    )


def detect_dead_code(
    modules: Sequence[ModuleInfo],
    files: Sequence[FileInfo],
    routes: Sequence[RouteDef],
    graph: ArchitectureGraph,
    test_suites: Sequence[DiscoveredTestSuite],
) -> list[DeadCodeFinding]:
    """Identify potentially unused imports, symbols, exports, and modules conservatively."""
    findings: list[DeadCodeFinding] = []
    file_map = {f.path: f for f in files}
    test_paths = {t.path for t in test_suites}
    route_locs = {(r.file, r.line) for r in routes}
    route_files = {r.file for r in routes}

    # Precompute incoming non-CONTAINS edges per graph node & imported modules.
    inbound_refs: dict[str, int] = {}
    inbound_imports: dict[str, int] = {}
    for edge in graph.edges:
        if edge.kind is EdgeKind.CONTAINS:
            continue
        inbound_refs[edge.target] = inbound_refs.get(edge.target, 0) + 1
        if edge.kind is EdgeKind.IMPORTS:
            inbound_imports[edge.target] = inbound_imports.get(edge.target, 0) + 1

    # Track names explicitly imported from each target module or referenced across other modules.
    explicitly_imported_by_target: dict[str, set[str]] = {}
    all_module_used_names: dict[str, set[str]] = {}
    name_module_counts: Counter[str] = Counter()
    any_dynamic = any(m.has_dynamic_dispatch for m in modules)
    dynamic_container_targets: set[str] = {
        r.target
        for m in modules
        for r in m.dynamic_relationships
        if r.target and r.kind in ("callback-registration", "container-dispatch", "di-pattern")
    }

    for m in modules:
        used_m = set(m.used_names)
        all_module_used_names[m.path] = used_m
        for uname in used_m:
            name_module_counts[uname] += 1
        for imp in m.imports:
            if imp.target_path and imp.name:
                explicitly_imported_by_target.setdefault(imp.target_path, set()).add(imp.name)

    def referenced_externally(symbol_name: str, owner_path: str) -> bool:
        if symbol_name in explicitly_imported_by_target.get(owner_path, set()):
            return True
        total_refs = name_module_counts.get(symbol_name, 0)
        if total_refs == 0:
            return False
        own_offset = 1 if symbol_name in all_module_used_names.get(owner_path, set()) else 0
        return total_refs > own_offset

    for mod in modules:
        if mod.parse_status is not ParseStatus.PARSED:
            continue
        f_info = file_map.get(mod.path)
        is_test = mod.path in test_paths or (f_info is not None and f_info.role is FileRole.TEST)
        is_entry = _is_entry_module(mod, f_info) or mod.path in route_files
        used_set = set(mod.used_names) | set(mod.exports)

        # 1. Unused imports (Python resolved per-import; JS/TS via imported_bindings)
        seen_import_keys: set[tuple[str, int]] = set()
        if mod.language == "python":
            is_pkg_init = PurePosixPath(mod.path).name == "__init__.py"
            for imp in mod.imports:
                if imp.module == "__future__" or imp.name == "*":
                    continue
                bound = imp.alias or (
                    imp.name
                    if imp.kind.value == "from" and imp.name
                    else imp.module.split(".", 1)[0]
                )
                if not bound or bound.startswith("_"):
                    continue
                if bound in used_set:
                    continue
                key = (bound, imp.line)
                if key in seen_import_keys:
                    continue
                seen_import_keys.add(key)
                if is_pkg_init:
                    conf = DeadCodeConfidence.UNCERTAIN
                    reason = (
                        f"Import `{bound}` in package `__init__.py` is not referenced locally; "
                        "it may be an intentional package re-export."
                    )
                else:
                    conf = DeadCodeConfidence.CONFIRMED
                    reason = (
                        f"Imported name `{bound}` (`{imp.statement()}`) has zero references "
                        "outside import declarations in this module."
                    )
                findings.append(
                    DeadCodeFinding(
                        id=_dead_id(DeadCodeKind.UNUSED_IMPORT, f"{mod.path}:{imp.line}:{bound}"),
                        kind=DeadCodeKind.UNUSED_IMPORT,
                        symbol_name=bound,
                        node_id=f"module:{mod.path}",
                        path=mod.path,
                        line=imp.line,
                        confidence=conf,
                        severity=Severity.INFO
                        if conf is DeadCodeConfidence.UNCERTAIN
                        else Severity.WARNING,
                        reason=reason,
                        evidence=[
                            Evidence(
                                analyzer="dead-code",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=imp.line,
                                detail=imp.statement(),
                                confidence=_to_ev_confidence(conf),
                            )
                        ],
                    )
                )
        else:
            is_jsx = mod.path.lower().endswith((".jsx", ".tsx"))
            for bound in mod.imported_bindings:
                if not bound or bound in used_set:
                    continue
                if is_jsx and bound == "React":
                    continue
                conf = DeadCodeConfidence.CONFIRMED if mod.used_names else DeadCodeConfidence.LIKELY
                findings.append(
                    DeadCodeFinding(
                        id=_dead_id(DeadCodeKind.UNUSED_IMPORT, f"{mod.path}:{bound}"),
                        kind=DeadCodeKind.UNUSED_IMPORT,
                        symbol_name=bound,
                        node_id=f"file:{mod.path}",
                        path=mod.path,
                        line=1,
                        confidence=conf,
                        severity=Severity.WARNING
                        if conf is DeadCodeConfidence.CONFIRMED
                        else Severity.INFO,
                        reason=(
                            f"Imported JS/TS identifier `{bound}` is not referenced "
                            "outside imports."
                        ),
                        evidence=[
                            Evidence(
                                analyzer="dead-code",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=1,
                                detail=f"unused binding `{bound}`",
                                confidence=_to_ev_confidence(conf),
                            )
                        ],
                    )
                )

        if is_test:
            continue  # Test functions/classes/fixtures are collected dynamically by test runners.

        # Class lookup for base protections
        class_bases = {s.name: set(s.bases) for s in mod.symbols if s.kind is SymbolKind.CLASS}

        # 2. Unused functions, classes, and methods
        for sym in mod.symbols:
            if sym.name.startswith("__") and sym.name.endswith("__"):
                continue
            if _has_framework_decorator(sym.decorators):
                continue
            if any(
                abs(sym.line - rline) <= 3 and rfile == mod.path for (rfile, rline) in route_locs
            ):
                continue
            if sym.name in _FRAMEWORK_HOOK_NAMES and (is_entry or mod.exports):
                continue

            if sym.name in dynamic_container_targets:
                continue

            if sym.kind is SymbolKind.METHOD and sym.parent:
                parent_bases = class_bases.get(sym.parent, set())
                if parent_bases & _FRAMEWORK_BASES:
                    continue
                node_id = f"method:{mod.path}:{sym.parent}.{sym.name}"
                kind = DeadCodeKind.UNUSED_METHOD
            elif sym.kind is SymbolKind.CLASS:
                if set(sym.bases) & _FRAMEWORK_BASES:
                    continue
                node_id = f"class:{mod.path}:{sym.name}"
                kind = DeadCodeKind.UNUSED_CLASS
            else:
                if sym.name in ("main", "app", "cli") and is_entry:
                    continue
                node_id = f"func:{mod.path}:{sym.name}"
                kind = DeadCodeKind.UNUSED_FUNCTION

            if inbound_refs.get(node_id, 0) > 0:
                continue
            if sym.name in used_set or referenced_externally(sym.name, mod.path):
                continue

            has_subclass_bases = (
                sym.kind is SymbolKind.METHOD
                and sym.parent is not None
                and bool(class_bases.get(sym.parent))
            )
            if (
                mod.has_dynamic_dispatch
                or has_subclass_bases
                or (sym.name not in mod.exports and is_entry)
            ):
                conf = DeadCodeConfidence.UNCERTAIN
            elif sym.kind is SymbolKind.METHOD:
                conf = DeadCodeConfidence.UNCERTAIN if any_dynamic else DeadCodeConfidence.LIKELY
            elif sym.name.startswith("_") and not mod.has_dynamic_dispatch:
                conf = DeadCodeConfidence.LIKELY
            else:
                conf = DeadCodeConfidence.UNCERTAIN if any_dynamic else DeadCodeConfidence.LIKELY

            findings.append(
                DeadCodeFinding(
                    id=_dead_id(kind, f"{mod.path}:{sym.parent or ''}:{sym.name}"),
                    kind=kind,
                    symbol_name=f"{sym.parent}.{sym.name}" if sym.parent else sym.name,
                    node_id=node_id,
                    path=mod.path,
                    line=sym.line,
                    end_line=sym.end_line,
                    confidence=conf,
                    severity=Severity.INFO,
                    reason=(
                        "No static callers, references, exports, or route decorators reference "
                        f"`{sym.name}` (dynamic dispatch cannot be ruled out statically)."
                    ),
                    evidence=[
                        Evidence(
                            analyzer="dead-code",
                            kind=EvidenceKind.AST,
                            path=mod.path,
                            line=sym.line,
                            detail=f"{sym.kind.value} `{sym.name}`: 0 static refs",
                            confidence=_to_ev_confidence(conf),
                        )
                    ],
                )
            )

        # 3. Unused exports (skip __init__.py public API barrels and entry points)
        if not is_entry and mod.exports:
            for ex in mod.exports:
                if ex in explicitly_imported_by_target.get(mod.path, set()):
                    continue
                if referenced_externally(ex, mod.path):
                    continue
                conf = DeadCodeConfidence.UNCERTAIN if any_dynamic else DeadCodeConfidence.LIKELY
                findings.append(
                    DeadCodeFinding(
                        id=_dead_id(DeadCodeKind.UNUSED_EXPORT, f"{mod.path}:{ex}"),
                        kind=DeadCodeKind.UNUSED_EXPORT,
                        symbol_name=ex,
                        node_id=f"module:{mod.path}"
                        if mod.language == "python"
                        else f"file:{mod.path}",
                        path=mod.path,
                        line=1,
                        confidence=conf,
                        severity=Severity.INFO,
                        reason=(
                            f"Exported symbol `{ex}` is not imported by any other analyzed "
                            "repository module."
                        ),
                        evidence=[
                            Evidence(
                                analyzer="dead-code",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=1,
                                detail=f"export `{ex}` unused internally",
                                confidence=_to_ev_confidence(conf),
                            )
                        ],
                    )
                )

        # 4. Potentially unreferenced internal modules
        if not is_entry and mod.imports:
            mod_nid = f"module:{mod.path}" if mod.language == "python" else f"file:{mod.path}"
            if inbound_imports.get(mod_nid, 0) == 0:
                conf = DeadCodeConfidence.UNCERTAIN
                findings.append(
                    DeadCodeFinding(
                        id=_dead_id(DeadCodeKind.UNUSED_MODULE, mod.path),
                        kind=DeadCodeKind.UNUSED_MODULE,
                        symbol_name=mod.name,
                        node_id=mod_nid,
                        path=mod.path,
                        line=1,
                        end_line=mod.line_count,
                        confidence=conf,
                        severity=Severity.INFO,
                        reason=(
                            f"Module `{mod.path}` has no incoming static imports or routes; "
                            "it may still be invoked as a script, plugin, or dynamic module."
                        ),
                        evidence=[
                            Evidence(
                                analyzer="dead-code",
                                kind=EvidenceKind.AST,
                                path=mod.path,
                                line=1,
                                detail="0 inbound internal imports",
                                confidence=Confidence.LOW,
                            )
                        ],
                    )
                )

    conf_order = {
        DeadCodeConfidence.CONFIRMED: 0,
        DeadCodeConfidence.LIKELY: 1,
        DeadCodeConfidence.UNCERTAIN: 2,
    }
    findings.sort(key=lambda f: (conf_order[f.confidence], f.path, f.line, f.symbol_name))
    return findings
