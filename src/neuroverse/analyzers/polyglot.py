"""Modular structural language adapters for Java, C, C++, and PHP.

These adapters perform comment- and string-aware structural parsing without executing
repository code. Unsupported metrics (such as full-AST cyclomatic complexity when not
computed) remain ``None`` rather than fabricated zeros.
"""

from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import ClassVar, Protocol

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
from neuroverse.models.files import FileInfo
from neuroverse.scanner.paths import read_bytes_safe

_CONTROL_KEYWORDS = frozenset(
    {"if", "else", "for", "while", "switch", "catch", "return", "sizeof", "typeof", "new"}
)


def strip_comments_only(text: str, *, allow_hash_comments: bool = False) -> str:
    """Replace comments with spaces while preserving string literals and line numbers."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if allow_hash_comments and ch == "#":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(ch)
            i += 1
            while i < n:
                c = text[i]
                out.append(c)
                i += 1
                if c == "\\" and i < n:
                    out.append(text[i])
                    i += 1
                    continue
                if c == quote:
                    break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def strip_comments_and_strings(
    text: str,
    *,
    allow_hash_comments: bool = False,
    allow_backtick_strings: bool = False,
    allow_triple_quotes: bool = False,
    ignore_rust_lifetimes: bool = False,
) -> str:
    """Replace string literals and comments with spaces while preserving line numbers."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    out.append("  ")
                    i += 2
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if allow_hash_comments and ch == "#":
            while i < n and text[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if allow_triple_quotes and text[i : i + 3] == '"""':
            out.append("   ")
            i += 3
            while i < n:
                if text[i : i + 3] == '"""':
                    out.append("   ")
                    i += 3
                    break
                out.append("\n" if text[i] == "\n" else " ")
                i += 1
            continue
        if allow_backtick_strings and ch == "`":
            out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == "`":
                    break
            continue
        if (
            ignore_rust_lifetimes
            and ch == "'"
            and nxt
            and (nxt.isalpha() or nxt == "_")
            and (i + 2 >= n or text[i + 2] != "'")
        ):
            # Rust lifetime token (e.g. 'a, 'static), not a char literal ('x')
            out.append("'")
            i += 1
            while i < n and (text[i].isalnum() or text[i] == "_"):
                out.append(text[i])
                i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                if c == "\\":
                    out.append(" ")
                    i += 1
                    if i < n:
                        out.append("\n" if text[i] == "\n" else " ")
                        i += 1
                    continue
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == quote:
                    break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _extract_calls(body_text: str) -> list[str]:
    calls: list[str] = []
    seen: set[str] = set()
    for match in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_.:>-]*)\s*\(", body_text):
        name = match.group(1)
        leaf = name.split(".")[-1].split("::")[-1].split("->")[-1]
        if leaf in _CONTROL_KEYWORDS or name in seen:
            continue
        seen.add(name)
        calls.append(name)
        if len(calls) >= 25:
            break
    return calls


def extract_brace_body(clean_text: str, search_start: int) -> str | None:
    """Return the substring inside the next balanced ``{ ... }`` block starting at/after
    ``search_start``, stopping at ``;`` if a prototype/abstract declaration precedes ``{``.
    """
    n = len(clean_text)
    i = search_start
    while i < n:
        ch = clean_text[i]
        if ch == "{":
            body_start = i + 1
            depth = 1
            j = body_start
            while j < n and depth > 0:
                if clean_text[j] == "{":
                    depth += 1
                elif clean_text[j] == "}":
                    depth -= 1
                j += 1
            if depth == 0:
                return clean_text[body_start : j - 1]
            # Unclosed brace (malformed source): do not guess beyond EOF.
            return None
        if ch == ";":
            return None
        i += 1
    return None


def extract_scoped_calls(
    clean_text: str,
    match_start: int,
    match_end: int,
    *,
    allow_expr_body: bool = False,
) -> list[str]:
    """Extract calls strictly from the enclosing function/method body (never signature/file).

    Returns ``[]`` if no balanced body block or safe expression body can be isolated.
    """
    # If the match itself already ended with '{', start right before it.
    probe = (
        match_end - 1 if match_end > match_start and clean_text[match_end - 1] == "{" else match_end
    )
    if allow_expr_body:
        n = len(clean_text)
        i = probe
        while i < n and clean_text[i] not in ("{", ";", "\n"):
            if clean_text[i] == "=" and (i + 1 < n and clean_text[i + 1] == ">"):
                expr_start = i + 2
                j = expr_start
                while j < n and clean_text[j] in (" ", "\t"):
                    j += 1
                if j < n and clean_text[j] == "{":
                    break
                end = clean_text.find(";", expr_start)
                nl = clean_text.find("\n", expr_start)
                stop = min([x for x in (end, nl, n) if x != -1])
                return _extract_calls(clean_text[expr_start:stop])
            if clean_text[i] == "=" and (i + 1 >= n or clean_text[i + 1] != "="):
                expr_start = i + 1
                j = expr_start
                while j < n and clean_text[j] in (" ", "\t"):
                    j += 1
                if j < n and clean_text[j] == "{":
                    break
                end = clean_text.find(";", expr_start)
                nl = clean_text.find("\n", expr_start)
                stop = min([x for x in (end, nl, n) if x != -1])
                return _extract_calls(clean_text[expr_start:stop])
            i += 1
    body = extract_brace_body(clean_text, probe)
    if body is None:
        return []
    return _extract_calls(body)


@dataclass(slots=True)
class ParsedUnit:
    path: str
    language: str
    name: str
    aliases: list[str] = field(default_factory=list)
    symbols: list[SymbolInfo] = field(default_factory=list)
    raw_imports: list[tuple[str, int, bool]] = field(default_factory=list)
    entry_reason: str | None = None
    line_count: int = 1


class LanguageAdapter(Protocol):
    """Protocol for modular structural language adapters."""

    language: str

    def parse(self, file: FileInfo, text: str) -> ParsedUnit: ...

    def resolve_import(
        self,
        unit: ParsedUnit,
        raw_target: str,
        line: int,
        is_relative: bool,
        index: dict[str, str],
        path_set: set[str],
    ) -> ImportInfo: ...


class JavaAdapter:
    language = "java"
    _PKG = re.compile(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_.]*)\s*;", re.MULTILINE)
    _IMP = re.compile(r"^\s*import\s+(?:static\s+)?([A-Za-z_][A-Za-z0-9_.*]*)\s*;", re.MULTILINE)
    _CLS = re.compile(
        r"\b(?:public|protected|private|abstract|final|static|\s)*"
        r"(class|interface|enum|record)\s+([A-Za-z_][A-Za-z0-9_]*)"
        r"(?:\s+extends\s+([A-Za-z0-9_.,\s<>]+))?"
        r"(?:\s+implements\s+([A-Za-z0-9_.,\s<>]+))?\s*\{",
        re.MULTILINE,
    )
    _METH = re.compile(
        r"^[ \t]*(?:(?:public|protected|private|static|final|abstract|synchronized|"
        r"native|override)\s+)+[A-Za-z_][A-Za-z0-9_<>\[\],\s]*\s+"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)\s*(?:throws\s+[^{;]+)?\{",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text)
        pkg_m = self._PKG.search(clean)
        stem = PurePosixPath(file.path).stem
        pkg = pkg_m.group(1) if pkg_m else ""
        name = f"{pkg}.{stem}" if pkg else stem
        aliases = [name, stem]

        imports = [
            (m.group(1), _line_number(clean, m.start()), False) for m in self._IMP.finditer(clean)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases: list[str] = []
            for grp in (m.group(3), m.group(4)):
                if grp:
                    bases.extend(b.strip().split("<")[0] for b in grp.split(",") if b.strip())
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        for m in self._METH.finditer(clean):
            m_name = m.group(1)
            if m_name in _CONTROL_KEYWORDS:
                continue
            params = [p.strip().split()[-1] for p in m.group(2).split(",") if p.strip()]
            symbols.append(
                SymbolInfo(
                    name=m_name,
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end()),
                )
            )
        entry = "contains Java main(String[] args)" if "static void main" in clean else None
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=aliases,
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry,
            line_count=max(1, len(text.splitlines())),
        )

    def resolve_import(
        self,
        unit: ParsedUnit,
        raw_target: str,
        line: int,
        is_relative: bool,
        index: dict[str, str],
        path_set: set[str],
    ) -> ImportInfo:
        top = raw_target.split(".", 1)[0]
        if raw_target in index:
            return ImportInfo(
                kind=ImportKind.IMPORT,
                module=raw_target,
                line=line,
                resolution=ImportResolution.INTERNAL,
                target_path=index[raw_target],
                confidence=Confidence.HIGH,
            )
        if top in ("java", "javax", "sun", "jdk"):
            return ImportInfo(
                kind=ImportKind.IMPORT,
                module=raw_target,
                line=line,
                resolution=ImportResolution.STDLIB,
                top_level=top,
                confidence=Confidence.HIGH,
            )
        return ImportInfo(
            kind=ImportKind.IMPORT,
            module=raw_target,
            line=line,
            resolution=ImportResolution.EXTERNAL,
            top_level=top,
            confidence=Confidence.MEDIUM,
        )


class _CStyleAdapter:
    language = "c"
    _INC = re.compile(r'^\s*#\s*include\s*(?:"([^"]+)"|<([^>]+)>)', re.MULTILINE)
    _STRUCT = re.compile(r"\b(?:struct|class|enum)\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?::\s*([^{]+))?\{")
    _FN = re.compile(
        r"^[ \t]*(?:[A-Za-z_][A-Za-z0-9_:*&<>\s]*?\s+)?"
        r"([A-Za-z_][A-Za-z0-9_:]*)\s*\(([^;{}]*)\)\s*(?:const\s*)?\{",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        no_comments = strip_comments_only(text)
        clean = strip_comments_and_strings(text)
        imports: list[tuple[str, int, bool]] = []
        for m in self._INC.finditer(no_comments):
            if m.group(1):
                imports.append((m.group(1), _line_number(text, m.start()), True))
            elif m.group(2):
                imports.append((m.group(2), _line_number(text, m.start()), False))

        symbols: list[SymbolInfo] = []
        for m in self._STRUCT.finditer(clean):
            bases: list[str] = []
            if m.group(2):
                bases = [
                    b.replace("public", "").replace("private", "").replace("protected", "").strip()
                    for b in m.group(2).split(",")
                    if b.strip()
                ]
            symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        entry: str | None = None
        for m in self._FN.finditer(clean):
            fn_name = m.group(1)
            leaf = fn_name.split("::")[-1]
            if leaf in _CONTROL_KEYWORDS:
                continue
            if leaf == "main":
                entry = f"contains {self.language.upper()} main() entry point"
            params = [
                p.strip().split()[-1].lstrip("*&")
                for p in m.group(2).split(",")
                if p.strip() and p.strip() != "void"
            ]
            symbols.append(
                SymbolInfo(
                    name=leaf,
                    kind=SymbolKind.FUNCTION,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end()),
                )
            )
        stem = PurePosixPath(file.path).stem
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=file.path.replace("/", ".").rsplit(".", 1)[0],
            aliases=[file.path, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry,
            line_count=max(1, len(text.splitlines())),
        )

    def resolve_import(
        self,
        unit: ParsedUnit,
        raw_target: str,
        line: int,
        is_relative: bool,
        index: dict[str, str],
        path_set: set[str],
    ) -> ImportInfo:
        if is_relative:
            parent = PurePosixPath(unit.path).parent
            rel_candidate = posixpath.normpath(
                f"{parent.as_posix()}/{raw_target}" if str(parent) != "." else raw_target
            )
            if rel_candidate in path_set:
                return ImportInfo(
                    kind=ImportKind.IMPORT,
                    module=raw_target,
                    level=1,
                    line=line,
                    resolution=ImportResolution.INTERNAL,
                    target_path=rel_candidate,
                    confidence=Confidence.HIGH,
                )
            if raw_target in path_set:
                return ImportInfo(
                    kind=ImportKind.IMPORT,
                    module=raw_target,
                    line=line,
                    resolution=ImportResolution.INTERNAL,
                    target_path=raw_target,
                    confidence=Confidence.MEDIUM,
                )
            return ImportInfo(
                kind=ImportKind.IMPORT,
                module=raw_target,
                level=1,
                line=line,
                resolution=ImportResolution.UNRESOLVED,
                confidence=Confidence.MEDIUM,
            )
        top = raw_target.split("/", 1)[0]
        return ImportInfo(
            kind=ImportKind.IMPORT,
            module=raw_target,
            line=line,
            resolution=ImportResolution.STDLIB
            if "." not in raw_target or raw_target.endswith(".h")
            else ImportResolution.EXTERNAL,
            top_level=top,
            confidence=Confidence.MEDIUM,
        )


class CAdapter(_CStyleAdapter):
    language = "c"


class CppAdapter(_CStyleAdapter):
    language = "cpp"


class PhpAdapter:
    language = "php"
    _NS = re.compile(r"^\s*namespace\s+([A-Za-z_\\][A-Za-z0-9_\\]*)\s*;", re.MULTILINE)
    _USE = re.compile(r"^\s*use\s+([A-Za-z_\\][A-Za-z0-9_\\]*)\s*(?:as\s+(\w+))?\s*;", re.MULTILINE)
    _REQ = re.compile(
        r"""\b(?:require|require_once|include|include_once)\s*\(?\s*['"]([^'"]+)['"]""",
        re.MULTILINE,
    )
    _CLS = re.compile(
        r"\b(?:abstract\s+|final\s+)?(class|interface|trait)\s+([A-Za-z_][A-Za-z0-9_]*)"
        r"(?:\s+extends\s+([A-Za-z0-9_\\,\s]+))?"
        r"(?:\s+implements\s+([A-Za-z0-9_\\,\s]+))?",
        re.MULTILINE,
    )
    _FN = re.compile(
        r"\bfunction\s+&?\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        no_comments = strip_comments_only(text, allow_hash_comments=True)
        clean = strip_comments_and_strings(text, allow_hash_comments=True)
        ns_m = self._NS.search(clean)
        ns = ns_m.group(1).replace("\\", ".") if ns_m else ""
        stem = PurePosixPath(file.path).stem
        name = f"{ns}.{stem}" if ns else stem

        imports: list[tuple[str, int, bool]] = [
            (m.group(1).replace("\\", "."), _line_number(clean, m.start()), False)
            for m in self._USE.finditer(clean)
        ]
        imports.extend(
            (m.group(1), _line_number(no_comments, m.start()), True)
            for m in self._REQ.finditer(no_comments)
        )

        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases: list[str] = []
            for grp in (m.group(3), m.group(4)):
                if grp:
                    bases.extend(b.strip() for b in grp.split(",") if b.strip())
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        for m in self._FN.finditer(clean):
            fn_name = m.group(1)
            params = [
                p.strip().split("=")[0].strip().split()[-1]
                for p in m.group(2).split(",")
                if p.strip()
            ]
            symbols.append(
                SymbolInfo(
                    name=fn_name,
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end()),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=[name, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason="PHP index entry point" if stem.lower() == "index" else None,
            line_count=max(1, len(text.splitlines())),
        )

    def resolve_import(
        self,
        unit: ParsedUnit,
        raw_target: str,
        line: int,
        is_relative: bool,
        index: dict[str, str],
        path_set: set[str],
    ) -> ImportInfo:
        if is_relative:
            parent = PurePosixPath(unit.path).parent
            cand = posixpath.normpath(
                f"{parent.as_posix()}/{raw_target}" if str(parent) != "." else raw_target
            )
            if cand in path_set:
                return ImportInfo(
                    kind=ImportKind.IMPORT,
                    module=raw_target,
                    level=1,
                    line=line,
                    resolution=ImportResolution.INTERNAL,
                    target_path=cand,
                    confidence=Confidence.HIGH,
                )
            return ImportInfo(
                kind=ImportKind.IMPORT,
                module=raw_target,
                level=1,
                line=line,
                resolution=ImportResolution.UNRESOLVED,
                confidence=Confidence.MEDIUM,
            )
        if raw_target in index:
            return ImportInfo(
                kind=ImportKind.FROM,
                module=raw_target,
                line=line,
                resolution=ImportResolution.INTERNAL,
                target_path=index[raw_target],
                confidence=Confidence.HIGH,
            )
        top = raw_target.split(".", 1)[0]
        return ImportInfo(
            kind=ImportKind.FROM,
            module=raw_target,
            line=line,
            resolution=ImportResolution.EXTERNAL,
            top_level=top,
            confidence=Confidence.MEDIUM,
        )


ADAPTERS: dict[str, LanguageAdapter] = {
    "java": JavaAdapter(),
    "c": CAdapter(),
    "cpp": CppAdapter(),
    "php": PhpAdapter(),
}


def get_all_adapters() -> dict[str, LanguageAdapter]:
    """Return core + extended structural language adapters."""
    if len(ADAPTERS) <= 4:
        from neuroverse.analyzers.polyglot_extended import EXTENDED_ADAPTERS

        ADAPTERS.update(EXTENDED_ADAPTERS)
    return ADAPTERS


class PolyglotAnalyzer(Analyzer):
    """Structural analyzer for 13 compiled, scripting, shell, and SQL languages."""

    name: ClassVar[str] = "polyglot-structural"
    description: ClassVar[str] = (
        "Structural analysis for Java, C, C++, PHP, Go, Rust, C#, Ruby, Kotlin, "
        "Swift, Scala, Shell, and SQL source files."
    )
    capabilities: ClassVar[tuple[str, ...]] = ("structural", "imports", "symbols", "calls")
    languages: ClassVar[tuple[str, ...]] = (
        "java",
        "c",
        "cpp",
        "php",
        "go",
        "rust",
        "csharp",
        "ruby",
        "kotlin",
        "swift",
        "scala",
        "shell",
        "sql",
    )
    order: ClassVar[int] = 45

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        adapters = get_all_adapters()
        target_files = [
            f for f in context.files if f.skipped_reason is None and f.language in adapters
        ]
        if not target_files:
            return result

        units: list[ParsedUnit] = []
        path_set = {f.path for f in context.files}
        index: dict[str, str] = {}
        for file in target_files:
            assert file.language is not None
            adapter = adapters[file.language]
            try:
                raw = read_bytes_safe(context.root / file.path, context.config.max_file_size_bytes)
                text = raw.decode("utf-8", errors="replace")
            except OSError:
                continue
            unit = adapter.parse(file, text)
            units.append(unit)
            for alias in unit.aliases:
                index.setdefault(alias, unit.path)

        for unit in units:
            adapter = adapters[unit.language]
            imports = [
                adapter.resolve_import(unit, raw_t, line, is_rel, index, path_set)
                for raw_t, line, is_rel in unit.raw_imports
            ]
            result.modules.append(
                ModuleInfo(
                    path=unit.path,
                    name=unit.name,
                    language=unit.language,
                    aliases=unit.aliases,
                    is_entry_point=unit.entry_reason is not None,
                    entry_point_reason=unit.entry_reason,
                    parse_status=ParseStatus.PARSED,
                    line_count=unit.line_count,
                    imports=imports,
                    symbols=unit.symbols,
                )
            )
        result.modules.sort(key=lambda m: m.path)
        return result
