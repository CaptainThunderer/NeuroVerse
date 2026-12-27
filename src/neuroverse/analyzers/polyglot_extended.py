"""Extended structural language adapters (Go, Rust, C#, Ruby, Kotlin, Swift, Scala, Shell, SQL).

These adapters perform deterministic, comment- and string-aware structural parsing without
executing repository code or requiring external language SDKs/compilers.
Unsupported complexity metrics remain ``None`` rather than fabricated zeros.
"""

from __future__ import annotations

import posixpath
import re
from pathlib import PurePosixPath

from neuroverse.analyzers.polyglot import (
    _CONTROL_KEYWORDS,
    LanguageAdapter,
    ParsedUnit,
    _extract_calls,
    _line_number,
    extract_scoped_calls,
    strip_comments_and_strings,
    strip_comments_only,
)
from neuroverse.analyzers.stdlib import is_stdlib_import
from neuroverse.models.code import (
    ImportInfo,
    ImportKind,
    ImportResolution,
    SymbolInfo,
    SymbolKind,
)
from neuroverse.models.common import Confidence
from neuroverse.models.files import FileInfo

_RUBY_OPEN_KW = re.compile(r"\b(?:def|class|module|if|unless|case|while|until|for|begin|do)\b")
_RUBY_END_KW = re.compile(r"\bend\b")


def _extract_ruby_scoped_calls(clean_text: str, def_end: int) -> list[str]:
    """Extract calls inside a Ruby ``def ... end`` block without crossing into sibling methods."""
    rest = clean_text[def_end:]
    depth = 1
    body_lines: list[str] = []
    for line in rest.splitlines()[1:]:
        opens = len(_RUBY_OPEN_KW.findall(line))
        closes = len(_RUBY_END_KW.findall(line))
        depth += opens - closes
        if depth <= 0:
            return _extract_calls("\n".join(body_lines))
        body_lines.append(line)
    # Unclosed def (malformed source): withhold calls rather than leaking the file.
    return []


def strip_sql_comments_and_strings(text: str) -> str:
    """Replace SQL ``--`` / ``/* */`` comments and single-quoted strings with spaces."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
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
        if ch == "'":
            out.append(" ")
            i += 1
            while i < n:
                c = text[i]
                out.append("\n" if c == "\n" else " ")
                i += 1
                if c == "'":
                    if i < n and text[i] == "'":
                        out.append(" ")
                        i += 1
                        continue
                    break
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _resolve_generic_import(
    unit: ParsedUnit,
    raw_target: str,
    line: int,
    is_relative: bool,
    index: dict[str, str],
    path_set: set[str],
    sep: str = ".",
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
    tail = raw_target.rsplit(sep, 1)[-1]
    if tail in index:
        return ImportInfo(
            kind=ImportKind.FROM,
            module=raw_target,
            line=line,
            resolution=ImportResolution.INTERNAL,
            target_path=index[tail],
            confidence=Confidence.MEDIUM,
        )
    top = raw_target.split(sep, 1)[0]
    if is_stdlib_import(unit.language, raw_target):
        return ImportInfo(
            kind=ImportKind.FROM,
            module=raw_target,
            line=line,
            resolution=ImportResolution.STDLIB,
            top_level=top,
            confidence=Confidence.HIGH,
        )
    return ImportInfo(
        kind=ImportKind.FROM,
        module=raw_target,
        line=line,
        resolution=ImportResolution.EXTERNAL,
        top_level=top,
        confidence=Confidence.MEDIUM,
    )


class GoAdapter:
    language = "go"
    _PKG = re.compile(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE)
    _IMP_SINGLE = re.compile(r'^\s*import\s+(?:[A-Za-z_.]+\s+)?"([^"]+)"', re.MULTILINE)
    _IMP_BLOCK = re.compile(r"import\s*\((.*?)\)", re.DOTALL)
    _IMP_ENTRY = re.compile(r'(?:[A-Za-z_.]+\s+)?"([^"]+)"')
    _TYPE = re.compile(r"^\s*type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(struct|interface)\b", re.MULTILINE)
    _FUNC = re.compile(
        r"^\s*func\s+(?:\(\s*[A-Za-z_][A-Za-z0-9_]*\s+\*?([A-Za-z_][A-Za-z0-9_]*)\s*\)\s+)?"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        no_comments = strip_comments_only(text)
        clean = strip_comments_and_strings(text, allow_backtick_strings=True)
        pkg_m = self._PKG.search(clean)
        stem = PurePosixPath(file.path).stem
        pkg = pkg_m.group(1) if pkg_m else ""
        name = f"{pkg}.{stem}" if pkg else stem

        imports: list[tuple[str, int, bool]] = [
            (m.group(1), _line_number(no_comments, m.start()), False)
            for m in self._IMP_SINGLE.finditer(no_comments)
        ]
        for blk in self._IMP_BLOCK.finditer(no_comments):
            base_line = _line_number(no_comments, blk.start())
            for em in self._IMP_ENTRY.finditer(blk.group(1)):
                rel_line = blk.group(1).count("\n", 0, em.start())
                imports.append((em.group(1), base_line + rel_line, False))

        symbols: list[SymbolInfo] = []
        for m in self._TYPE.finditer(clean):
            symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                )
            )
        entry_reason: str | None = None
        for m in self._FUNC.finditer(clean):
            recv, fn_name, raw_params = m.group(1), m.group(2), m.group(3)
            if fn_name == "main" and pkg == "main" and not recv:
                entry_reason = "Go main() entry point"
            params = [p.strip().split()[0] for p in raw_params.split(",") if p.strip()]
            symbols.append(
                SymbolInfo(
                    name=fn_name,
                    kind=SymbolKind.METHOD if recv else SymbolKind.FUNCTION,
                    parent=recv,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end()),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=[name, pkg, stem] if pkg else [name, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry_reason,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, "/")


class RustAdapter:
    language = "rust"
    _MOD = re.compile(r"^\s*(?:pub\s+)?mod\s+([A-Za-z_][A-Za-z0-9_]*)\s*;", re.MULTILINE)
    _USE = re.compile(r"^\s*(?:pub\s+)?use\s+([A-Za-z0-9_:{}*,\s]+)\s*;", re.MULTILINE)
    _TYPE = re.compile(
        r"^\s*(?:pub(?:\([^)]*\))?\s+)?(struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)",
        re.MULTILINE,
    )
    _IMPL = re.compile(
        r"^\s*impl(?:<[^>]*>)?\s+(?:([A-Za-z_][A-Za-z0-9_:]*)\s+for\s+)?([A-Za-z_][A-Za-z0-9_:]*)",
        re.MULTILINE,
    )
    _FN = re.compile(
        r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]*>)?\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text, ignore_rust_lifetimes=True)
        stem = PurePosixPath(file.path).stem
        imports: list[tuple[str, int, bool]] = []
        for m in self._MOD.finditer(clean):
            imports.append((m.group(1), _line_number(clean, m.start()), False))
        for m in self._USE.finditer(clean):
            raw = m.group(1).split("{", 1)[0].strip().rstrip(":")
            if raw:
                imports.append((raw, _line_number(clean, m.start()), False))

        symbols: list[SymbolInfo] = []
        type_index: dict[str, SymbolInfo] = {}
        for m in self._TYPE.finditer(clean):
            sym = SymbolInfo(
                name=m.group(2),
                kind=SymbolKind.CLASS,
                line=_line_number(clean, m.start()),
            )
            symbols.append(sym)
            type_index[sym.name] = sym
        for m in self._IMPL.finditer(clean):
            trait_name, target_type = m.group(1), m.group(2)
            if not trait_name:
                continue
            existing = type_index.get(target_type)
            if existing is not None:
                if trait_name not in existing.bases:
                    existing.bases.append(trait_name)
            else:
                sym = SymbolInfo(
                    name=target_type,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=[trait_name],
                )
                symbols.append(sym)
                type_index[target_type] = sym
        entry_reason: str | None = None
        for m in self._FN.finditer(clean):
            fn_name = m.group(1)
            if fn_name == "main":
                entry_reason = "Rust fn main() entry point"
            params = [
                p.strip().split(":", 1)[0].strip() for p in m.group(2).split(",") if p.strip()
            ]
            symbols.append(
                SymbolInfo(
                    name=fn_name,
                    kind=SymbolKind.FUNCTION,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end()),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=stem,
            aliases=[stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry_reason,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, "::")


class CSharpAdapter:
    language = "csharp"
    _NS = re.compile(r"^\s*namespace\s+([A-Za-z_][A-Za-z0-9_.]*)", re.MULTILINE)
    _USING = re.compile(r"^\s*using\s+(?:static\s+)?([A-Za-z_][A-Za-z0-9_.]*)\s*;", re.MULTILINE)
    _CLS = re.compile(
        r"\b(?:public|internal|private|protected|abstract|sealed|static|partial|\s)*"
        r"(class|interface|struct|record)\s+([A-Za-z_][A-Za-z0-9_]*)"
        r"(?:\s*:\s*([A-Za-z0-9_.,\s<>]+))?\s*\{",
        re.MULTILINE,
    )
    _METH = re.compile(
        r"^[ \t]*(?:(?:public|private|protected|internal|static|virtual|override|"
        r"async|abstract)\s+)+"
        r"[A-Za-z_][A-Za-z0-9_<>\[\]?,.\s]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text)
        ns_m = self._NS.search(clean)
        stem = PurePosixPath(file.path).stem
        ns = ns_m.group(1) if ns_m else ""
        name = f"{ns}.{stem}" if ns else stem
        imports = [
            (m.group(1), _line_number(clean, m.start()), False) for m in self._USING.finditer(clean)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases = (
                [b.strip().split("<")[0] for b in m.group(3).split(",") if b.strip()]
                if m.group(3)
                else []
            )
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        entry_reason: str | None = None
        for m in self._METH.finditer(clean):
            m_name = m.group(1)
            if m_name in _CONTROL_KEYWORDS:
                continue
            if m_name == "Main":
                entry_reason = "C# Main() entry point"
            params = [p.strip().split()[-1] for p in m.group(2).split(",") if p.strip()]
            symbols.append(
                SymbolInfo(
                    name=m_name,
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end(), allow_expr_body=True),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=[name, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry_reason,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, ".")


class RubyAdapter:
    language = "ruby"
    _REQ = re.compile(r"""^\s*(require_relative|require)\s+['"]([^'"]+)['"]""", re.MULTILINE)
    _CLS = re.compile(
        r"^\s*(class|module)\s+([A-Za-z_][A-Za-z0-9_:]*)(?:\s*<\s*([A-Za-z_][A-Za-z0-9_:]*))?",
        re.MULTILINE,
    )
    _DEF = re.compile(
        r"^\s*def\s+(?:self\.)?([A-Za-z_][A-Za-z0-9_?!]*)(?:\(([^)]*)\))?", re.MULTILINE
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        no_comments = strip_comments_only(text, allow_hash_comments=True)
        clean = strip_comments_and_strings(text, allow_hash_comments=True)
        stem = PurePosixPath(file.path).stem
        imports = [
            (m.group(2), _line_number(no_comments, m.start()), m.group(1) == "require_relative")
            for m in self._REQ.finditer(no_comments)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases = [m.group(3)] if m.group(3) else []
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        for m in self._DEF.finditer(clean):
            raw_params = m.group(2) or ""
            params = [p.strip().split("=")[0].strip() for p in raw_params.split(",") if p.strip()]
            symbols.append(
                SymbolInfo(
                    name=m.group(1),
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=_extract_ruby_scoped_calls(clean, m.end()),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=stem,
            aliases=[stem],
            symbols=symbols,
            raw_imports=imports,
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
        target = raw_target if raw_target.endswith(".rb") or not is_relative else f"{raw_target}.rb"
        return _resolve_generic_import(unit, target, line, is_relative, index, path_set, "/")


class KotlinAdapter:
    language = "kotlin"
    _PKG = re.compile(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_.]*)", re.MULTILINE)
    _IMP = re.compile(r"^\s*import\s+([A-Za-z_][A-Za-z0-9_.*]*)", re.MULTILINE)
    _CLS = re.compile(
        r"\b(?:data\s+|sealed\s+|open\s+|abstract\s+|private\s+|internal\s+)*"
        r"(class|interface|object)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([A-Za-z0-9_.,\s<>()]+))?",
        re.MULTILINE,
    )
    _FUN = re.compile(
        r"^\s*(?:override\s+|suspend\s+|private\s+|internal\s+)*fun\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text, allow_triple_quotes=True)
        pkg_m = self._PKG.search(clean)
        stem = PurePosixPath(file.path).stem
        pkg = pkg_m.group(1) if pkg_m else ""
        name = f"{pkg}.{stem}" if pkg else stem
        imports = [
            (m.group(1), _line_number(clean, m.start()), False) for m in self._IMP.finditer(clean)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases = (
                [
                    b.strip().split("(")[0].split("<")[0].strip()
                    for b in m.group(3).split(",")
                    if b.strip()
                ]
                if m.group(3)
                else []
            )
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        entry_reason: str | None = None
        for m in self._FUN.finditer(clean):
            fn_name = m.group(1)
            if fn_name == "main":
                entry_reason = "Kotlin fun main() entry point"
            params = [
                p.strip().split(":", 1)[0].strip() for p in m.group(2).split(",") if p.strip()
            ]
            symbols.append(
                SymbolInfo(
                    name=fn_name,
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end(), allow_expr_body=True),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=[name, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry_reason,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, ".")


class SwiftAdapter:
    language = "swift"
    _IMP = re.compile(r"^\s*import\s+([A-Za-z_][A-Za-z0-9_.]*)", re.MULTILINE)
    _CLS = re.compile(
        r"\b(class|struct|protocol|enum)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*:\s*([A-Za-z0-9_.,\s<>]+))?\s*\{",
        re.MULTILINE,
    )
    _FUNC = re.compile(
        r"^\s*(?:public|private|internal|fileprivate|open|static|override|\s)*func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text, allow_triple_quotes=True)
        stem = PurePosixPath(file.path).stem
        imports = [
            (m.group(1), _line_number(clean, m.start()), False) for m in self._IMP.finditer(clean)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases = (
                [b.strip().split("<")[0] for b in m.group(3).split(",") if b.strip()]
                if m.group(3)
                else []
            )
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        for m in self._FUNC.finditer(clean):
            params = [
                p.strip().split(":", 1)[0].strip() for p in m.group(2).split(",") if p.strip()
            ]
            symbols.append(
                SymbolInfo(
                    name=m.group(1),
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
            name=stem,
            aliases=[stem],
            symbols=symbols,
            raw_imports=imports,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, ".")


class ScalaAdapter:
    language = "scala"
    _PKG = re.compile(r"^\s*package\s+([A-Za-z_][A-Za-z0-9_.]*)", re.MULTILINE)
    _IMP = re.compile(r"^\s*import\s+([A-Za-z_][A-Za-z0-9_.*]*)", re.MULTILINE)
    _CLS = re.compile(
        r"\b(?:case\s+|sealed\s+|abstract\s+)*(class|trait|object)\s+([A-Za-z_][A-Za-z0-9_]*)"
        r"(?:\s+extends\s+([A-Za-z0-9_.,\s<>]+))?",
        re.MULTILINE,
    )
    _DEF = re.compile(
        r"^\s*(?:override\s+|private\s+|protected\s+)*def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(([^)]*)\)",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_comments_and_strings(text, allow_triple_quotes=True)
        pkg_m = self._PKG.search(clean)
        stem = PurePosixPath(file.path).stem
        pkg = pkg_m.group(1) if pkg_m else ""
        name = f"{pkg}.{stem}" if pkg else stem
        imports = [
            (m.group(1), _line_number(clean, m.start()), False) for m in self._IMP.finditer(clean)
        ]
        symbols: list[SymbolInfo] = []
        current_class: str | None = None
        for m in self._CLS.finditer(clean):
            cls_name = m.group(2)
            current_class = cls_name
            bases = (
                [b.strip().split("<")[0] for b in m.group(3).split("with") if b.strip()]
                if m.group(3)
                else []
            )
            symbols.append(
                SymbolInfo(
                    name=cls_name,
                    kind=SymbolKind.CLASS,
                    line=_line_number(clean, m.start()),
                    bases=bases,
                )
            )
        entry_reason: str | None = None
        for m in self._DEF.finditer(clean):
            fn_name = m.group(1)
            if fn_name == "main":
                entry_reason = "Scala def main() entry point"
            params = [
                p.strip().split(":", 1)[0].strip() for p in m.group(2).split(",") if p.strip()
            ]
            symbols.append(
                SymbolInfo(
                    name=fn_name,
                    kind=SymbolKind.METHOD if current_class else SymbolKind.FUNCTION,
                    parent=current_class,
                    line=_line_number(clean, m.start()),
                    parameters=params,
                    calls=extract_scoped_calls(clean, m.start(), m.end(), allow_expr_body=True),
                )
            )
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=name,
            aliases=[name, stem],
            symbols=symbols,
            raw_imports=imports,
            entry_reason=entry_reason,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, ".")


class ShellAdapter:
    language = "shell"
    _SRC = re.compile(r"""^\s*(?:source|\.)\s+['"]?([^\s'"#]+)['"]?""", re.MULTILINE)
    _FN = re.compile(
        r"^\s*(?:function\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\(\s*\))?|"
        r"([A-Za-z_][A-Za-z0-9_]*)\s*\(\s*\))\s*\{",
        re.MULTILINE,
    )

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        no_comments = strip_comments_only(text, allow_hash_comments=True)
        clean = strip_comments_and_strings(text, allow_hash_comments=True)
        stem = PurePosixPath(file.path).stem
        imports = [
            (m.group(1), _line_number(no_comments, m.start()), True)
            for m in self._SRC.finditer(no_comments)
        ]
        symbols = [
            SymbolInfo(
                name=m.group(1) or m.group(2),
                kind=SymbolKind.FUNCTION,
                line=_line_number(clean, m.start()),
            )
            for m in self._FN.finditer(clean)
        ]
        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=stem,
            aliases=[stem],
            symbols=symbols,
            raw_imports=imports,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, "/")


class SqlAdapter:
    language = "sql"
    _CREATE = re.compile(
        r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?(TABLE|VIEW|FUNCTION|PROCEDURE)\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_.]*)",
        re.IGNORECASE,
    )
    _REF = re.compile(r"\b(?:REFERENCES|JOIN|FROM)\s+([A-Za-z_][A-Za-z0-9_.]*)", re.IGNORECASE)

    def parse(self, file: FileInfo, text: str) -> ParsedUnit:
        clean = strip_sql_comments_and_strings(text)
        stem = PurePosixPath(file.path).stem
        symbols: list[SymbolInfo] = []
        created_names: set[str] = set()
        for m in self._CREATE.finditer(clean):
            obj_kind, obj_name = m.group(1).upper(), m.group(2)
            created_names.add(obj_name.lower())
            sym_kind = (
                SymbolKind.FUNCTION if obj_kind in ("FUNCTION", "PROCEDURE") else SymbolKind.CLASS
            )
            symbols.append(
                SymbolInfo(name=obj_name, kind=sym_kind, line=_line_number(clean, m.start()))
            )

        imports: list[tuple[str, int, bool]] = []
        seen_refs: set[str] = set()
        for m in self._REF.finditer(clean):
            ref = m.group(1)
            low = ref.lower()
            if low in created_names or low in seen_refs or low in ("select", "lateral"):
                continue
            seen_refs.add(low)
            imports.append((ref, _line_number(clean, m.start()), False))

        return ParsedUnit(
            path=file.path,
            language=self.language,
            name=stem,
            aliases=[stem, *sorted(created_names)],
            symbols=symbols,
            raw_imports=imports,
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
        return _resolve_generic_import(unit, raw_target, line, is_relative, index, path_set, ".")


EXTENDED_ADAPTERS: dict[str, LanguageAdapter] = {
    "go": GoAdapter(),
    "rust": RustAdapter(),
    "csharp": CSharpAdapter(),
    "ruby": RubyAdapter(),
    "kotlin": KotlinAdapter(),
    "swift": SwiftAdapter(),
    "scala": ScalaAdapter(),
    "shell": ShellAdapter(),
    "sql": SqlAdapter(),
}
