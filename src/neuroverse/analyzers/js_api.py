"""Frontend API call discovery for JavaScript/TypeScript (``fetch`` and ``axios``).

This is a *lexical* analyzer, not a full parser (tree-sitter is not a dependency yet):
comments and string contents are separated from code by a small lexer, then call sites
are located with patterns and their arguments are split with bracket/string awareness.

Understood: ``fetch(url, {method})``; ``axios.<verb>(url)``; ``axios(config)`` /
``axios.request(config)``; instances from ``axios.create({baseURL})``; string constants,
template literals and ``+`` concatenation; ``import.meta.env`` / ``process.env`` bases
(reported as unresolved, never guessed). Everything else is reported as dynamic.
Evidence from this analyzer is ``pattern`` evidence with MEDIUM confidence at best when
anything was unresolved.
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass
from typing import ClassVar
from urllib.parse import urlsplit

from neuroverse.analyzers.api_matching import normalize_path
from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.models.common import Confidence
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.routes import ApiBaseUrl, ApiCall
from neuroverse.scanner.paths import read_bytes_safe

BASE = "\x00"  # marker: the URL starts with something we could not resolve
ENV = "\x01"  # marker stored in constants whose value is an environment variable
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "0.0.0.0", "::1"}  # noqa: S104 - comparison only
_LANGS = {"javascript", "typescript", "vue", "svelte"}
_VERBS = ("get", "post", "put", "delete", "patch", "head", "options")
_MAX_SCAN = 8000


# --- lexing ----------------------------------------------------------------------------


def _blank(buf: list[str], start: int, end: int) -> None:
    for k in range(start, min(end, len(buf))):
        if buf[k] != "\n":
            buf[k] = " "


def lex(text: str) -> tuple[str, str]:
    """Return ``(code, masked)``.

    ``code`` has comments blanked; ``masked`` also has string and template *text* blanked,
    so patterns in ``masked`` can only match real code. Offsets and newlines are preserved.
    """
    n = len(text)
    code, masked = list(text), list(text)
    stack: list[list[int | str]] = []  # ["tpl"] or ["expr", brace_depth]
    i = 0
    while i < n:
        ch = text[i]
        top = stack[-1] if stack else None
        if top is not None and top[0] == "tpl":
            if ch == "\\":
                _blank(masked, i, i + 2)
                i += 2
            elif ch == "`":
                stack.pop()
                i += 1
            elif ch == "$" and text[i + 1 : i + 2] == "{":
                stack.append(["expr", 0])
                i += 2
            else:
                _blank(masked, i, i + 1)
                i += 1
            continue
        if ch == "/" and text[i + 1 : i + 2] == "/":
            j = text.find("\n", i)
            j = n if j == -1 else j
            _blank(code, i, j)
            _blank(masked, i, j)
            i = j
        elif ch == "/" and text[i + 1 : i + 2] == "*":
            j = text.find("*/", i + 2)
            j = n if j == -1 else j + 2
            _blank(code, i, j)
            _blank(masked, i, j)
            i = j
        elif ch in "'\"":
            j = i + 1
            while j < n and text[j] != ch and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            j = min(j + 1, n)
            _blank(masked, i + 1, j - 1)
            i = j
        elif ch == "`":
            stack.append(["tpl"])
            i += 1
        else:
            if top is not None:  # inside a ${ ... } expression
                if ch == "{":
                    top[1] = int(top[1]) + 1
                elif ch == "}":
                    if top[1] == 0:
                        stack.pop()
                    else:
                        top[1] = int(top[1]) - 1
            i += 1
    return "".join(code), "".join(masked)


def _skip_string(text: str, i: int) -> int:
    quote = text[i]
    n = len(text)
    j = i + 1
    if quote in "'\"":
        while j < n and text[j] != quote and text[j] != "\n":
            j += 2 if text[j] == "\\" else 1
        return min(j + 1, n)
    while j < n:  # template literal
        c = text[j]
        if c == "\\":
            j += 2
        elif c == "`":
            return j + 1
        elif c == "$" and text[j + 1 : j + 2] == "{":
            j = _skip_braces(text, j + 1)
        else:
            j += 1
    return n


def _skip_braces(text: str, i: int) -> int:
    depth, n, j = 0, len(text), i
    while j < n:
        c = text[j]
        if c in "'\"`":
            j = _skip_string(text, j)
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def split_top_level(text: str, sep: str) -> list[str]:
    """Split ``text`` on ``sep`` outside strings and brackets."""
    parts: list[str] = []
    depth, start, j, n = 0, 0, 0, len(text)
    while j < n:
        c = text[j]
        if c in "'\"`":
            j = _skip_string(text, j)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == sep and depth == 0:
            parts.append(text[start:j])
            start = j + 1
        j += 1
    parts.append(text[start:])
    return parts


def read_call_args(code: str, open_index: int) -> list[str] | None:
    """Return the top-level arguments of the call whose ``(`` is at ``open_index``."""
    depth, j = 0, open_index
    end = min(len(code), open_index + _MAX_SCAN)
    while j < end:
        c = code[j]
        if c in "'\"`":
            j = _skip_string(code, j)
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                inner = code[open_index + 1 : j]
                args = [a.strip() for a in split_top_level(inner, ",")]
                return [a for a in args if a] if any(args) else []
        j += 1
    return None


def parse_object(text: str) -> dict[str, str] | None:
    """Parse ``{ key: value, ... }`` into ``{key: value-text}``; ``...`` marks a spread."""
    text = text.strip()
    if not (text.startswith("{") and text.endswith("}")):
        return None
    result: dict[str, str] = {}
    for item in split_top_level(text[1:-1], ","):
        item = item.strip()
        if not item:
            continue
        if item.startswith("..."):
            result["..."] = item[3:].strip()
            continue
        match = re.match(r"""^['"]?([\w$]+)['"]?\s*:\s*(.*)$""", item, re.DOTALL)
        if match:
            result[match.group(1)] = match.group(2).strip()
        elif re.fullmatch(r"[\w$]+", item):
            result[item] = item
    return result


# --- expression evaluation ---------------------------------------------------------------

_STRING = re.compile(r"""^(['"])(.*)\1$""", re.DOTALL)
_IDENT = re.compile(r"^[A-Za-z_$][\w$]*$")


def _eval_template(inner: str, consts: dict[str, str], first: bool) -> str:
    out: list[str] = []
    j, n = 0, len(inner)
    while j < n:
        if inner[j] == "$" and inner[j + 1 : j + 2] == "{":
            end = _skip_braces(inner, j + 1)
            expr = inner[j + 2 : end - 1].strip()
            value = consts.get(expr) if _IDENT.match(expr) else None
            if value is not None and not value.startswith(ENV):
                out.append(value)
            else:
                out.append(BASE if (first and not out) else "{}")
            j = end
        else:
            out.append(inner[j])
            j += 1
    return "".join(out)


def eval_expr(expr: str, consts: dict[str, str]) -> str:
    """Evaluate a URL expression to text. ``BASE`` marks an unresolved start, ``{}`` a hole."""
    out: list[str] = []
    for index, part in enumerate(split_top_level(expr.strip(), "+")):
        atom = part.strip()
        first = index == 0 and not out
        string = _STRING.match(atom)
        if string:
            out.append(string.group(2))
        elif atom.startswith("`") and atom.endswith("`") and len(atom) >= 2:
            out.append(_eval_template(atom[1:-1], consts, first))
        elif _IDENT.match(atom) and atom in consts and not consts[atom].startswith(ENV):
            out.append(consts[atom])
        else:
            out.append(BASE if first else "{}")
    return "".join(out)


@dataclass(slots=True)
class _Url:
    path: str | None
    base_unknown: bool
    external: bool
    dynamic: bool
    relative: bool


def finalize_url(text: str) -> _Url:
    """Turn evaluated URL text into a normalized path plus flags."""
    base_unknown = text.startswith(BASE)
    text = text.lstrip(BASE)
    if not text.strip("{}/ "):
        return _Url(None, base_unknown, False, True, False)
    external, relative = False, False
    if "://" in text:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
        external = host not in _LOCAL_HOSTS
        text = parts.path or "/"
    elif not text.startswith("/"):
        relative = True
        text = "/" + text
    return _Url(normalize_path(text), base_unknown, external, False, relative)


def _join_base(base: str, url: str) -> str:
    unknown = base.startswith(BASE)
    core = base.lstrip(BASE).rstrip("/")
    joined = core + "/" + url.lstrip("/")
    return (BASE if unknown else "") + joined


# --- discovery -----------------------------------------------------------------------------

_CONST = re.compile(
    r"""\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;\n]+)?=\s*"""
    r"""(?P<v>'[^'\n]*'|"[^"\n]*"|`[^`$\n]*`)"""
)
_ENV_CONST = re.compile(
    r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=;\n]+)?=\s*"
    r"(?:import\.meta\.env|process\.env)\.([A-Za-z_]\w*)"
)
_INSTANCE = re.compile(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*axios\s*\.\s*create\s*\(")
_DEFAULT_BASE = re.compile(r"\baxios\.defaults\.baseURL\s*=\s*([^;\n]+)")
_BASE_NAME = re.compile(r"(?i)(api|base|backend|server).*(url|base|host|origin|endpoint)")
_FETCH = re.compile(r"(?<![\w$.])(?:window\.|globalThis\.)?fetch\s*\(")
_AXIOS_CALL = re.compile(r"(?<![\w$.])axios\s*(?:<[^()]*>)?\s*\(")
_RECEIVER_CALL = re.compile(
    r"(?<![\w$.])([A-Za-z_$][\w$]*)\.(" + "|".join(_VERBS) + r"|request)\s*(?:<[^()]*>)?\s*\("
)


@dataclass(slots=True)
class _FileScan:
    file: FileInfo
    code: str
    masked: str
    line_starts: list[int]
    consts: dict[str, str]

    def line(self, index: int) -> int:
        return bisect.bisect_right(self.line_starts, index)


class JsApiAnalyzer(Analyzer):
    """Finds ``fetch`` / ``axios`` calls in JavaScript and TypeScript sources."""

    name: ClassVar[str] = "js-api"
    description: ClassVar[str] = "Discovers frontend fetch/axios API calls in JS/TS sources."
    capabilities: ClassVar[tuple[str, ...]] = ("api-calls",)
    languages: ClassVar[tuple[str, ...]] = ("javascript", "typescript", "vue", "svelte")
    order: ClassVar[int] = 50

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        scans: list[_FileScan] = []
        for file in context.files:
            if (
                file.language not in _LANGS
                or file.skipped_reason is not None
                or file.role in (FileRole.TEST, FileRole.GENERATED)
                or file.path.endswith(".d.ts")
            ):
                continue
            try:
                raw = read_bytes_safe(context.root / file.path, context.config.max_file_size_bytes)
            except OSError:
                continue
            text = raw.decode("utf-8-sig", errors="replace")
            code, masked = lex(text)
            starts = [0] + [m.end() for m in re.finditer("\n", text)]
            consts = {m.group(1): m.group("v")[1:-1] for m in _CONST.finditer(code)}
            consts.update({m.group(1): ENV + m.group(2) for m in _ENV_CONST.finditer(code)})
            scans.append(_FileScan(file, code, masked, starts, consts))

        global_consts = self._global_consts(scans)
        instances = self._instances(scans, global_consts, result)
        default_base = self._default_base(scans, global_consts, result)
        self._base_constants(scans, result)

        counter: dict[str, int] = {}
        for scan in scans:
            consts = {**global_consts, **scan.consts}
            for call in self._calls(scan, consts, instances, default_base):
                count = counter.get(call.id, 0) + 1
                counter[call.id] = count
                result.api_calls.append(
                    call if count == 1 else call.model_copy(update={"id": f"{call.id}#{count}"})
                )
        result.api_calls.sort(key=lambda c: (c.file, c.line, c.id))
        result.api_bases.sort(key=lambda b: (b.file, b.line, b.source))
        return result

    # --- pass 1: constants, instances, bases ---------------------------------------------

    @staticmethod
    def _global_consts(scans: list[_FileScan]) -> dict[str, str]:
        seen: dict[str, set[str]] = {}
        for scan in scans:
            for name, value in scan.consts.items():
                seen.setdefault(name, set()).add(value)
        return {name: next(iter(v)) for name, v in seen.items() if len(v) == 1}

    def _instances(
        self, scans: list[_FileScan], global_consts: dict[str, str], result: AnalyzerResult
    ) -> dict[str, list[tuple[str, str | None]]]:
        """Map instance name -> list of (defining file, base text or None)."""
        found: dict[str, list[tuple[str, str | None]]] = {}
        for scan in scans:
            consts = {**global_consts, **scan.consts}
            for match in _INSTANCE.finditer(scan.masked):
                args = read_call_args(scan.code, match.end() - 1)
                obj = parse_object(args[0]) if args else None
                base_expr = obj.get("baseURL") if obj else None
                base = eval_expr(base_expr, consts) if base_expr else ""
                found.setdefault(match.group(1), []).append((scan.file.path, base))
                if base_expr:
                    self._record_base(
                        result, scan, match.start(), "axios.create baseURL", base_expr, consts
                    )
        return found

    def _default_base(
        self, scans: list[_FileScan], global_consts: dict[str, str], result: AnalyzerResult
    ) -> str | None:
        bases: list[str] = []
        for scan in scans:
            consts = {**global_consts, **scan.consts}
            for match in _DEFAULT_BASE.finditer(scan.masked):
                expr = scan.code[match.start(1) : match.end(1)].strip()
                bases.append(eval_expr(expr, consts))
                self._record_base(
                    result, scan, match.start(), "axios.defaults.baseURL", expr, consts
                )
        return bases[0] if len(bases) == 1 else None

    @staticmethod
    def _record_base(
        result: AnalyzerResult,
        scan: _FileScan,
        index: int,
        source: str,
        expr: str,
        consts: dict[str, str],
    ) -> None:
        text = eval_expr(expr, consts)
        is_env = text.startswith(BASE) and not text.lstrip(BASE).strip("{}/ ")
        result.api_bases.append(
            ApiBaseUrl(
                value=None if is_env else text.replace(BASE, ""),
                source=source,
                kind="env" if is_env else "literal",
                file=scan.file.path,
                line=scan.line(index),
            )
        )

    @staticmethod
    def _base_constants(scans: list[_FileScan], result: AnalyzerResult) -> None:
        for scan in scans:
            for name, value in scan.consts.items():
                if not _BASE_NAME.search(name):
                    continue
                index = scan.code.find(name)
                if value.startswith(ENV):
                    result.api_bases.append(
                        ApiBaseUrl(value=None, source=f"{name} = env.{value[1:]}", kind="env",
                                   file=scan.file.path, line=scan.line(max(index, 0)))
                    )  # fmt: skip
                elif value.startswith(("http", "/")):
                    result.api_bases.append(
                        ApiBaseUrl(value=value, source=name, kind="literal",
                                   file=scan.file.path, line=scan.line(max(index, 0)))
                    )  # fmt: skip

    # --- pass 2: calls ---------------------------------------------------------------------

    def _calls(
        self,
        scan: _FileScan,
        consts: dict[str, str],
        instances: dict[str, list[tuple[str, str | None]]],
        default_base: str | None,
    ) -> list[ApiCall]:
        calls: list[ApiCall] = []
        path = scan.file.path

        def emit(
            index: int,
            library: str,
            method: str | None,
            url_expr: str,
            base: str | None,
            cross_file: bool = False,
        ) -> None:
            text = eval_expr(url_expr, consts)
            if base and "://" not in text.lstrip(BASE) and not text.startswith(("http:", "https:")):
                text = _join_base(base, text.lstrip(BASE))
            url = finalize_url(text)
            if url.dynamic:
                confidence = Confidence.LOW
            elif url.base_unknown or url.relative or method is None or cross_file:
                confidence = Confidence.MEDIUM
            else:
                confidence = Confidence.HIGH
            line = scan.line(index)
            calls.append(
                ApiCall(
                    id=f"call:{path}:{line}",
                    library=library,
                    method=method,
                    raw=" ".join(url_expr.split())[:80],
                    path=url.path,
                    base_unknown=url.base_unknown,
                    external=url.external,
                    dynamic=url.dynamic,
                    file=path,
                    line=line,
                    confidence=confidence,
                )
            )

        def emit_axios(
            args: list[str], index: int, base: str | None, cross_file: bool = False
        ) -> None:
            """Handle ``axios(config)``, ``axios(url, config)`` and ``.request(config)``."""
            first = args[0].strip()
            if _STRING.match(first) or first.startswith("`"):
                emit(index, "axios", self._method_after_url(args), first, base, cross_file)
                return
            config = parse_object(first)
            if config and "url" in config:
                method = self._method_from_object(config)
                emit(index, "axios", method, config["url"], base, cross_file)

        for match in _FETCH.finditer(scan.masked):
            args = read_call_args(scan.code, match.end() - 1)
            if args:
                emit(match.start(), "fetch", self._method_after_url(args), args[0], None)

        for match in _AXIOS_CALL.finditer(scan.masked):
            args = read_call_args(scan.code, match.end() - 1)
            if args:
                emit_axios(args, match.start(), default_base)

        for match in _RECEIVER_CALL.finditer(scan.masked):
            receiver, verb = match.group(1), match.group(2)
            args = read_call_args(scan.code, match.end() - 1)
            if not args:
                continue
            if receiver == "axios":
                base, cross = default_base, False
            elif receiver in instances:
                defs = instances[receiver]
                local = [d for d in defs if d[0] == path]
                chosen = local or (defs if len(defs) == 1 else [])
                if not chosen:
                    continue
                base, cross = chosen[0][1], not local
            else:
                continue
            if verb == "request":
                emit_axios(args, match.start(), base, cross)
            else:
                emit(match.start(), "axios", verb.upper(), args[0], base, cross)
        return calls

    @staticmethod
    def _method_from_object(obj: dict[str, str]) -> str | None:
        """HTTP method from an options/config object; default GET, None if not literal."""
        if "..." in obj:
            return None
        if "method" not in obj:
            return "GET"
        literal = _STRING.match(obj["method"].strip())
        return literal.group(2).upper() if literal else None

    def _method_after_url(self, args: list[str]) -> str | None:
        """Method for ``f(url, options?)`` call shapes (fetch, axios(url, config))."""
        if len(args) < 2:
            return "GET"
        options = parse_object(args[1])
        return None if options is None else self._method_from_object(options)
