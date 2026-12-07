"""Framework route discovery for Express (Node.js) and Next.js App/Pages routers."""

from __future__ import annotations

import hashlib
import re
from pathlib import PurePosixPath
from typing import ClassVar

from neuroverse.analyzers.api_matching import join_paths, normalize_path
from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.polyglot import strip_comments_and_strings
from neuroverse.models.common import Confidence
from neuroverse.models.files import FileRole
from neuroverse.models.routes import RouteDef
from neuroverse.scanner.paths import read_bytes_safe

_EXPRESS_HINT = re.compile(
    r"""\b(?:require\s*\(\s*['"]express['"]\s*\)|from\s+['"]express['"]|express\s*\(\s*\)|express\.Router\s*\(\s*\))"""
)
_EXPRESS_ROUTE = re.compile(
    r"\b([A-Za-z_$][A-Za-z0-9_$]*)\.(get|post|put|delete|patch|options|head|all)\s*\(\s*"
    r"""['"]([^'"]+)['"]\s*,\s*([^)]+)\)""",
    re.MULTILINE,
)
_EXPRESS_USE = re.compile(
    r"""\b([A-Za-z_$][A-Za-z0-9_$]*)\.use\s*\(\s*['"]([^'"]+)['"]\s*,\s*([A-Za-z_$][A-Za-z0-9_$]*)""",
    re.MULTILINE,
)
_NEXT_APP_HANDLER = re.compile(
    r"\bexport\s+(?:async\s+)?function\s+(GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS)\b"
)
_NEXT_PARAM = re.compile(r"\[\.\.\.([^\]]+)\]|\[([^\]]+)\]")


def _route_id(framework: str, method: str, path: str, file: str, line: int) -> str:
    key = f"{framework}:{method}:{path}:{file}:{line}"
    return f"route:{hashlib.sha256(key.encode('utf-8')).hexdigest()[:12]}"


def _to_next_route_path(rel_path: str) -> str | None:
    p = PurePosixPath(rel_path)
    parts = list(p.parts)
    if "api" not in parts:
        return None
    if len(parts) >= 3 and "app" in parts:
        idx = parts.index("app")
        stem = p.stem
        if stem == "route":
            segs = parts[idx + 1 : -1]
            cleaned = [
                _NEXT_PARAM.sub(lambda m: f"<{m.group(1) or m.group(2)}>", s)
                for s in segs
                if not (s.startswith("(") and s.endswith(")"))
            ]
            return "/" + "/".join(cleaned)
    if "pages" in parts:
        idx = parts.index("pages")
        if idx + 1 < len(parts) and parts[idx + 1] == "api":
            segs = list(parts[idx + 1 : -1])
            if p.stem != "index":
                segs.append(p.stem)
            cleaned = [_NEXT_PARAM.sub(lambda m: f"<{m.group(1) or m.group(2)}>", s) for s in segs]
            return "/" + "/".join(cleaned)
    return None


class JsRouteAnalyzer(Analyzer):
    """Discovers Express.js and Next.js HTTP routes."""

    name: ClassVar[str] = "js-routes"
    description: ClassVar[str] = "Discovers Express.js and Next.js API routes."
    capabilities: ClassVar[tuple[str, ...]] = ("routes", "frameworks")
    languages: ClassVar[tuple[str, ...]] = ("javascript", "typescript")
    depends_on: ClassVar[tuple[str, ...]] = ("js-ts-ast",)
    order: ClassVar[int] = 55

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        js_files = [
            f
            for f in context.files
            if f.skipped_reason is None
            and f.language in ("javascript", "typescript")
            and f.role not in (FileRole.TEST, FileRole.GENERATED)
        ]
        if not js_files:
            return result

        # Track router prefixes from `app.use('/prefix', routerVar)` in same file.
        for file in js_files:
            try:
                raw = read_bytes_safe(context.root / file.path, context.config.max_file_size_bytes)
                text = raw.decode("utf-8", errors="replace")
            except OSError:
                continue

            next_path = _to_next_route_path(file.path)
            if next_path is not None:
                methods = [m.group(1) for m in _NEXT_APP_HANDLER.finditer(text)]
                if not methods and "/pages/api/" in f"/{file.path}":
                    methods = ["ANY"]
                for method in methods:
                    norm = normalize_path(next_path)
                    result.routes.append(
                        RouteDef(
                            id=_route_id("nextjs", method, next_path, file.path, 1),
                            framework="nextjs",
                            method=method,
                            path=next_path,
                            normalized_path=norm,
                            handler=method if method != "ANY" else "default",
                            file=file.path,
                            line=1,
                            confidence=Confidence.HIGH,
                        )
                    )

            prefixes: dict[str, str] = {}
            for m in _EXPRESS_USE.finditer(text):
                prefixes[m.group(3)] = m.group(2)

            if not _EXPRESS_HINT.search(text):
                continue

            # Strip comments only for Express call scanning? We need string literals for URLs,
            # so scan line-by-line skipping // comments cleanly.
            clean_lines = strip_comments_and_strings(text)
            for m in _EXPRESS_ROUTE.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                # Ensure match wasn't inside a comment by checking clean_lines at m.start()
                if m.start() < len(clean_lines) and clean_lines[m.start()] == " ":
                    continue
                receiver = m.group(1)
                verb = m.group(2).upper()
                method = "ANY" if verb == "ALL" else verb
                raw_path = m.group(3)
                prefix = prefixes.get(receiver, "")
                full_path = join_paths(prefix, raw_path) if prefix else raw_path
                norm = normalize_path(full_path)
                handler_tail = m.group(4).split(",")[-1].strip()
                handler = (
                    handler_tail if re.match(r"^[A-Za-z_$][A-Za-z0-9_$.]*$", handler_tail) else None
                )
                result.routes.append(
                    RouteDef(
                        id=_route_id("express", method, full_path, file.path, line),
                        framework="express",
                        method=method,
                        path=full_path,
                        normalized_path=norm,
                        handler=handler,
                        file=file.path,
                        line=line,
                        confidence=Confidence.HIGH if handler else Confidence.MEDIUM,
                    )
                )

        result.routes.sort(key=lambda r: (r.file, r.line, r.method, r.path))
        return result
