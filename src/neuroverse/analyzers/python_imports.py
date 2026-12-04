"""Python module and import discovery using the standard-library ``ast`` module.

Source code is parsed, never imported or executed. Module names and import targets are
resolved with documented heuristics (see docs/ARCHITECTURE.md); the confidence of each
resolution is recorded on the import.
"""

from __future__ import annotations

import ast
import logging
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import ClassVar

from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.models.code import (
    ImportInfo,
    ImportKind,
    ImportResolution,
    ModuleInfo,
    ParseStatus,
    SymbolInfo,
    SymbolKind,
)
from neuroverse.models.common import Confidence
from neuroverse.models.files import ScanWarning
from neuroverse.redaction import redact_secrets
from neuroverse.scanner.paths import read_bytes_safe

logger = logging.getLogger(__name__)

STDLIB: frozenset[str] = frozenset(sys.stdlib_module_names)


@dataclass(frozen=True, slots=True)
class _RawImport:
    kind: ImportKind
    module: str
    level: int
    name: str | None
    line: int
    alias: str | None = None
    is_dynamic: bool = False


@dataclass(slots=True)
class _ModuleDraft:
    path: str
    name: str
    aliases: list[str]
    is_package: bool
    parse_status: ParseStatus
    parse_error: str | None = None
    entry_reason: str | None = None
    raw_imports: list[_RawImport] = field(default_factory=list)
    symbols: list[SymbolInfo] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Lookup:
    path: str | None = None
    ambiguous: bool = False
    via_primary: bool = True


def module_names(path: str, package_dirs: set[str]) -> tuple[str, list[str], bool]:
    """Compute ``(primary_name, aliases, is_package)`` for a ``.py`` file path.

    The primary name is the dotted path from the repository root, or from ``src/`` for
    files under ``src``. Aliases additionally include the name relative to the nearest
    ancestor directory that is not a regular package (``__init__.py``-less), which is
    how scripts and tests are usually imported.
    """
    parts = PurePosixPath(path).parts
    dir_parts = list(parts[:-1])
    stem = PurePosixPath(parts[-1]).stem
    is_package = stem == "__init__"
    base = dir_parts if is_package else [*dir_parts, stem]

    aliases: list[str] = []

    def add(chunk: list[str]) -> None:
        dotted = ".".join(chunk)
        if dotted and dotted not in aliases:
            aliases.append(dotted)

    under_src = bool(dir_parts) and dir_parts[0] == "src"
    primary_parts = base[1:] if under_src and len(base) > 1 else base
    add(primary_parts)
    add(base)
    i = len(dir_parts)
    while i > 0 and "/".join(dir_parts[:i]) in package_dirs:
        i -= 1
    add(base[i:])
    primary = aliases[0] if aliases else "__init__"
    return primary, aliases or [primary], is_package


def _has_main_guard(tree: ast.Module) -> bool:
    for node in tree.body:
        if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
            continue
        test = node.test
        if len(test.ops) != 1 or not isinstance(test.ops[0], ast.Eq):
            continue
        operands = [test.left, *test.comparators]
        has_name = any(isinstance(o, ast.Name) and o.id == "__name__" for o in operands)
        has_main = any(isinstance(o, ast.Constant) and o.value == "__main__" for o in operands)
        if has_name and has_main:
            return True
    return False


def _expr_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _expr_name(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    if isinstance(node, ast.Subscript):
        return _expr_name(node.value)
    return None


def _func_details(
    fn: ast.FunctionDef | ast.AsyncFunctionDef,
) -> tuple[list[str], list[str], list[str]]:
    params = [
        a.arg
        for a in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs)
        if a.arg not in ("self", "cls")
    ]
    if fn.args.vararg:
        params.append(f"*{fn.args.vararg.arg}")
    if fn.args.kwarg:
        params.append(f"**{fn.args.kwarg.arg}")

    calls: list[str] = []
    refs: list[str] = []
    seen_calls: set[str] = set()
    seen_refs: set[str] = set()

    for arg in (*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs):
        if arg.annotation:
            ann = _expr_name(arg.annotation)
            if ann and ann not in seen_refs:
                seen_refs.add(ann)
                refs.append(ann)
    if fn.returns:
        ret = _expr_name(fn.returns)
        if ret and ret not in seen_refs:
            seen_refs.add(ret)
            refs.append(ret)

    for sub in ast.walk(fn):
        if isinstance(sub, ast.Call):
            callee = _expr_name(sub.func)
            if callee and callee not in seen_calls:
                seen_calls.add(callee)
                calls.append(callee)
    return params, calls[:30], refs[:20]


def _collect_exports(tree: ast.Module) -> list[str]:
    exports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and target.id == "__all__"
                    and isinstance(node.value, (ast.List, ast.Tuple))
                ):
                    for elt in node.value.elts:
                        if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                            exports.append(elt.value)
    return exports


def _collect_symbols(tree: ast.Module) -> list[SymbolInfo]:
    """Extract top-level classes, functions, and class methods from an AST module."""
    symbols: list[SymbolInfo] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = [b for b in (_expr_name(base) for base in node.bases) if b]
            symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind=SymbolKind.CLASS,
                    line=node.lineno,
                    end_line=getattr(node, "end_lineno", None),
                    bases=bases,
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    params, calls, refs = _func_details(item)
                    symbols.append(
                        SymbolInfo(
                            name=item.name,
                            kind=SymbolKind.METHOD,
                            line=item.lineno,
                            end_line=getattr(item, "end_lineno", None),
                            parent=node.name,
                            parameters=params,
                            calls=calls,
                            references=refs,
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            params, calls, refs = _func_details(node)
            symbols.append(
                SymbolInfo(
                    name=node.name,
                    kind=SymbolKind.FUNCTION,
                    line=node.lineno,
                    end_line=getattr(node, "end_lineno", None),
                    parameters=params,
                    calls=calls,
                    references=refs,
                )
            )
    return symbols


def _collect_imports(tree: ast.AST) -> list[_RawImport]:
    raw: list[_RawImport] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            raw.extend(
                _RawImport(ImportKind.IMPORT, alias.name, 0, None, node.lineno, alias=alias.asname)
                for alias in node.names
            )
        elif isinstance(node, ast.ImportFrom):
            raw.extend(
                _RawImport(
                    ImportKind.FROM,
                    node.module or "",
                    node.level or 0,
                    alias.name,
                    node.lineno,
                    alias=alias.asname,
                )
                for alias in node.names
            )
        elif isinstance(node, ast.Call):
            callee = _expr_name(node.func)
            if callee in ("importlib.import_module", "import_module", "__import__") and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    raw.append(
                        _RawImport(
                            ImportKind.IMPORT, arg0.value, 0, None, node.lineno, is_dynamic=True
                        )
                    )
    raw.sort(key=lambda r: (r.line, r.level, r.module, r.name or ""))
    return raw


def _parse_error_text(exc: BaseException) -> str:
    if isinstance(exc, SyntaxError):
        where = f" (line {exc.lineno})" if exc.lineno else ""
        return redact_secrets(f"SyntaxError: {exc.msg}{where}")
    return redact_secrets(f"{type(exc).__name__}: {exc}")


class _Resolver:
    """Resolves raw imports against the set of repository modules."""

    def __init__(self, drafts: list[_ModuleDraft]) -> None:
        self.by_path = {d.path: d for d in drafts}
        self.index: dict[str, list[str]] = {}
        for draft in drafts:
            for alias in draft.aliases:
                self.index.setdefault(alias, []).append(draft.path)
        self.internal_top_levels = {alias.split(".", 1)[0] for alias in self.index}

    def lookup(self, alias: str) -> _Lookup | None:
        candidates = self.index.get(alias)
        if not candidates:
            return None
        if len(candidates) == 1:
            path = candidates[0]
            return _Lookup(path=path, via_primary=self.by_path[path].name == alias)
        primary = [p for p in candidates if self.by_path[p].name == alias]
        if len(primary) == 1:
            return _Lookup(path=primary[0], via_primary=True)
        return _Lookup(ambiguous=True)

    def lookup_longest_prefix(self, dotted: str) -> _Lookup | None:
        parts = dotted.split(".")
        for size in range(len(parts), 0, -1):
            found = self.lookup(".".join(parts[:size]))
            if found is not None:
                return found
        return None

    def path_lookup(self, parts: list[str]) -> str | None:
        """Exact path-based lookup used for relative imports."""
        if not parts:
            return None
        as_file = "/".join(parts) + ".py"
        if as_file in self.by_path:
            return as_file
        as_package = "/".join([*parts, "__init__.py"])
        return as_package if as_package in self.by_path else None

    def resolve(self, importer: _ModuleDraft, raw: _RawImport) -> ImportInfo:
        if raw.level > 0:
            return self._resolve_relative(importer, raw)
        return self._resolve_absolute(raw)

    @staticmethod
    def _info(
        raw: _RawImport,
        resolution: ImportResolution,
        *,
        target_path: str | None = None,
        top_level: str | None = None,
        confidence: Confidence = Confidence.HIGH,
    ) -> ImportInfo:
        return ImportInfo(
            kind=raw.kind,
            module=raw.module,
            level=raw.level,
            name=raw.name,
            line=raw.line,
            resolution=resolution,
            target_path=target_path,
            top_level=top_level,
            alias=raw.alias,
            is_dynamic=raw.is_dynamic,
            confidence=confidence,
        )

    def _internal(self, raw: _RawImport, found: _Lookup) -> ImportInfo:
        if found.ambiguous:
            return self._info(raw, ImportResolution.AMBIGUOUS, confidence=Confidence.LOW)
        return self._info(
            raw,
            ImportResolution.INTERNAL,
            target_path=found.path,
            confidence=Confidence.HIGH if found.via_primary else Confidence.MEDIUM,
        )

    def _resolve_relative(self, importer: _ModuleDraft, raw: _RawImport) -> ImportInfo:
        dir_parts = list(PurePosixPath(importer.path).parts[:-1])
        up = raw.level - 1
        if up > len(dir_parts):
            return self._info(raw, ImportResolution.UNRESOLVED, confidence=Confidence.MEDIUM)
        base = dir_parts[: len(dir_parts) - up]
        mod_parts = raw.module.split(".") if raw.module else []
        target: str | None = None
        if raw.name and raw.name != "*":
            target = self.path_lookup([*base, *mod_parts, raw.name])
        if target is None:
            target = self.path_lookup([*base, *mod_parts])
        if target is None:
            return self._info(raw, ImportResolution.UNRESOLVED, confidence=Confidence.MEDIUM)
        return self._info(
            raw, ImportResolution.INTERNAL, target_path=target, confidence=Confidence.HIGH
        )

    def _resolve_absolute(self, raw: _RawImport) -> ImportInfo:
        found: _Lookup | None = None
        if raw.kind is ImportKind.FROM:
            if raw.name and raw.name != "*":
                found = self.lookup(f"{raw.module}.{raw.name}")
            if found is None:
                found = self.lookup_longest_prefix(raw.module)
        else:
            found = self.lookup_longest_prefix(raw.module)
        if found is not None:
            return self._internal(raw, found)

        top = raw.module.split(".", 1)[0]
        if top in STDLIB:
            return self._info(raw, ImportResolution.STDLIB, top_level=top)
        if top in self.internal_top_levels:
            return self._info(
                raw, ImportResolution.UNRESOLVED, top_level=top, confidence=Confidence.MEDIUM
            )
        return self._info(raw, ImportResolution.EXTERNAL, top_level=top)


class PythonImportAnalyzer(Analyzer):
    """Discovers Python modules and classifies every import."""

    name: ClassVar[str] = "python-imports"

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        py_files = [f for f in context.files if f.language == "python" and f.path.endswith(".py")]
        package_dirs = {
            str(PurePosixPath(f.path).parent)
            for f in py_files
            if PurePosixPath(f.path).name == "__init__.py"
        }
        drafts: list[_ModuleDraft] = []
        for file in py_files:
            if file.skipped_reason is not None:
                continue
            primary, aliases, is_package = module_names(file.path, package_dirs)
            draft = _ModuleDraft(file.path, primary, aliases, is_package, ParseStatus.PARSED)
            try:
                limit = context.config.max_file_size_bytes
                source = read_bytes_safe(context.root / file.path, limit)
            except OSError as exc:
                draft.parse_status = ParseStatus.FAILED
                draft.parse_error = redact_secrets(f"Unreadable: {exc.strerror or exc}")
                result.warnings.append(
                    ScanWarning(code="python-unreadable", message=draft.parse_error, path=file.path)
                )
                drafts.append(draft)
                continue
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    tree = ast.parse(source, filename=file.path)
            except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
                draft.parse_status = ParseStatus.FAILED
                draft.parse_error = _parse_error_text(exc)
                result.warnings.append(
                    ScanWarning(
                        code="python-parse-error", message=draft.parse_error, path=file.path
                    )
                )
                drafts.append(draft)
                continue
            draft.raw_imports = _collect_imports(tree)
            draft.symbols = _collect_symbols(tree)
            draft.exports = _collect_exports(tree)
            if PurePosixPath(file.path).name == "__main__.py":
                draft.entry_reason = "module is named __main__.py"
            elif _has_main_guard(tree):
                draft.entry_reason = "contains an `if __name__ == '__main__'` guard"
            drafts.append(draft)

        resolver = _Resolver(drafts)
        for draft in drafts:
            imports = [resolver.resolve(draft, raw) for raw in draft.raw_imports]
            result.modules.append(
                ModuleInfo(
                    path=draft.path,
                    name=draft.name,
                    aliases=draft.aliases,
                    is_package=draft.is_package,
                    is_entry_point=draft.entry_reason is not None,
                    entry_point_reason=draft.entry_reason,
                    parse_status=draft.parse_status,
                    parse_error=draft.parse_error,
                    imports=imports,
                    symbols=draft.symbols,
                    exports=draft.exports,
                )
            )
        result.modules.sort(key=lambda m: m.path)
        return result
