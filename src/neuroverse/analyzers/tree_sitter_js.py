"""Tree-sitter based JavaScript/TypeScript AST analyzer.

Extracts JS/TS modules, imports (named, default, namespace, relative resolution),
exports, classes (including ``extends``), functions, methods, and parameter lists.
"""

from __future__ import annotations

import logging
import posixpath
from functools import lru_cache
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
from neuroverse.scanner.paths import read_bytes_safe

logger = logging.getLogger(__name__)

_JS_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".mjs", ".cjs")


@lru_cache(maxsize=4)
def _get_parser(lang_key: str):  # type: ignore[no-untyped-def]
    try:
        from tree_sitter import Language, Parser

        if lang_key == "javascript":
            import tree_sitter_javascript as ts_js

            return Parser(Language(ts_js.language()))
        if lang_key == "typescript":
            import tree_sitter_typescript as ts_ts

            return Parser(Language(ts_ts.language_typescript()))
        if lang_key == "tsx":
            import tree_sitter_typescript as ts_ts

            return Parser(Language(ts_ts.language_tsx()))
    except Exception as exc:  # pragma: no cover - optional runtime fallback
        logger.debug("Tree-sitter parser unavailable for %s: %s", lang_key, exc)
    return None


def _language_key(path: str) -> str | None:
    lower = path.lower()
    if lower.endswith(".tsx"):
        return "tsx"
    if lower.endswith((".ts", ".mts", ".cts")):
        return "typescript"
    if lower.endswith((".js", ".jsx", ".mjs", ".cjs")):
        return "javascript"
    return None


def _node_text(node) -> str:  # type: ignore[no-untyped-def]
    return node.text.decode("utf-8", errors="replace") if node and node.text else ""


def _extract_params(fn_node) -> list[str]:  # type: ignore[no-untyped-def]
    params_node = fn_node.child_by_field_name("parameters")
    if params_node is None:
        return []
    params: list[str] = []
    for child in params_node.children:
        if child.type in ("identifier", "required_parameter", "optional_parameter", "rest_pattern"):
            if child.type == "identifier":
                params.append(_node_text(child))
            else:
                pat = child.child_by_field_name("pattern") or child.child_by_field_name("name")
                if pat is not None:
                    params.append(_node_text(pat))
                else:
                    txt = _node_text(child).split(":")[0].split("=")[0].strip()
                    if txt:
                        params.append(txt)
    return params


def _extract_extends(class_node) -> list[str]:  # type: ignore[no-untyped-def]
    bases: list[str] = []

    def collect(n) -> None:  # type: ignore[no-untyped-def]
        if n.type in ("identifier", "type_identifier", "member_expression"):
            bases.append(_node_text(n))
            return
        for ch in n.children:
            collect(ch)

    for child in class_node.children:
        if child.type in ("class_heritage", "extends_clause"):
            collect(child)
    return bases


def _resolve_js_import(
    source_file: str,
    specifier: str,
    all_paths: set[str],
) -> tuple[ImportResolution, str | None, str | None]:
    if not specifier.startswith("."):
        top = specifier.split("/")[0]
        if specifier.startswith("@") and "/" in specifier:
            parts = specifier.split("/")
            top = f"{parts[0]}/{parts[1]}"
        return ImportResolution.EXTERNAL, None, top

    base_dir = posixpath.dirname(source_file)
    joined = posixpath.normpath(posixpath.join(base_dir, specifier))
    if joined in all_paths:
        return ImportResolution.INTERNAL, joined, None
    for ext in _JS_EXTS:
        cand = joined + ext
        if cand in all_paths:
            return ImportResolution.INTERNAL, cand, None
    for ext in _JS_EXTS:
        cand = posixpath.join(joined, f"index{ext}")
        if cand in all_paths:
            return ImportResolution.INTERNAL, cand, None
    return ImportResolution.UNRESOLVED, None, None


def extract_js_symbols(source: bytes, path: str) -> list[SymbolInfo]:
    """Extract classes, functions, and methods from a JS/TS/JSX/TSX file."""
    symbols, _, _ = analyze_js_source(source, path, set())
    return symbols


def analyze_js_source(
    source: bytes, path: str, all_paths: set[str]
) -> tuple[list[SymbolInfo], list[ImportInfo], list[str]]:
    """Parse JS/TS source with Tree-sitter to extract symbols, imports, and exports."""
    lang_key = _language_key(path)
    if lang_key is None:
        return [], [], []
    parser = _get_parser(lang_key)
    if parser is None:
        return [], [], []

    tree = parser.parse(source)
    symbols: list[SymbolInfo] = []
    imports: list[ImportInfo] = []
    exports: list[str] = []

    def walk(node, current_class: str | None = None) -> None:  # type: ignore[no-untyped-def]
        ntype = node.type
        if ntype == "import_statement":
            src_node = node.child_by_field_name("source")
            spec = _node_text(src_node).strip("'\"") if src_node else ""
            if spec:
                res, target_path, top = _resolve_js_import(path, spec, all_paths)
                line = node.start_point[0] + 1
                conf = Confidence.HIGH if res is ImportResolution.INTERNAL else Confidence.MEDIUM
                imports.append(
                    ImportInfo(
                        kind=ImportKind.FROM,
                        module=spec,
                        level=0,
                        name=None,
                        line=line,
                        resolution=res,
                        target_path=target_path,
                        top_level=top,
                        confidence=conf,
                    )
                )
            return

        if ntype == "export_statement":
            decl = node.child_by_field_name("declaration")
            if decl is not None:
                name_node = decl.child_by_field_name("name")
                if name_node is not None:
                    exports.append(_node_text(name_node))
            for child in node.children:
                walk(child, current_class)
            return

        if ntype == "class_declaration":
            name_node = node.child_by_field_name("name")
            cls_name = _node_text(name_node) if name_node else None
            if cls_name:
                symbols.append(
                    SymbolInfo(
                        name=cls_name,
                        kind=SymbolKind.CLASS,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        bases=_extract_extends(node),
                    )
                )
            for child in node.children:
                walk(child, cls_name or current_class)
            return

        if ntype == "function_declaration":
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(
                    SymbolInfo(
                        name=_node_text(name_node),
                        kind=SymbolKind.FUNCTION,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        parameters=_extract_params(node),
                    )
                )
        elif ntype == "method_definition" and current_class:
            name_node = node.child_by_field_name("name")
            if name_node:
                symbols.append(
                    SymbolInfo(
                        name=_node_text(name_node),
                        kind=SymbolKind.METHOD,
                        line=node.start_point[0] + 1,
                        end_line=node.end_point[0] + 1,
                        parent=current_class,
                        parameters=_extract_params(node),
                    )
                )
        elif ntype == "variable_declarator":
            name_node = node.child_by_field_name("name")
            val_node = node.child_by_field_name("value")
            if (
                name_node
                and val_node
                and val_node.type in ("arrow_function", "function_expression")
            ):
                symbols.append(
                    SymbolInfo(
                        name=_node_text(name_node),
                        kind=SymbolKind.FUNCTION,
                        line=node.start_point[0] + 1,
                        end_line=val_node.end_point[0] + 1,
                        parameters=_extract_params(val_node),
                    )
                )

        for child in node.children:
            walk(child, current_class)

    walk(tree.root_node)
    return symbols, imports, exports


class JsTsAnalyzer(Analyzer):
    """Discovers JS/TS modules, imports, exports, classes, and functions using Tree-sitter."""

    name: ClassVar[str] = "js-ts-ast"

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        js_files = [
            f
            for f in context.files
            if f.skipped_reason is None and _language_key(f.path) is not None
        ]
        if not js_files:
            return result

        all_paths = {f.path for f in context.files}
        for f in js_files:
            try:
                source = read_bytes_safe(context.root / f.path, context.config.max_file_size_bytes)
            except OSError:
                continue
            symbols, imports, exports = analyze_js_source(source, f.path, all_paths)
            stem = PurePosixPath(f.path).with_suffix("").as_posix().replace("/", ".")
            result.modules.append(
                ModuleInfo(
                    path=f.path,
                    name=stem,
                    language=f.language or "javascript",
                    aliases=[stem],
                    is_package=PurePosixPath(f.path).stem == "index",
                    parse_status=ParseStatus.PARSED,
                    imports=imports,
                    symbols=symbols,
                    exports=exports,
                )
            )
        return result
