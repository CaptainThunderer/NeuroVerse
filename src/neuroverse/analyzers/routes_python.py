"""Backend route discovery for Flask, FastAPI and Django using the ``ast`` module.

Static and conservative: only literal paths and prefixes are understood. Anything that
lowers certainty (an unregistered blueprint, a computed ``methods`` list, a regex URL)
lowers the route's confidence and is explained in ``RouteDef.note``.

Objects (``Flask``/``Blueprint``/``FastAPI``/``APIRouter``) are tracked by variable name
per module. A blueprint/router imported from another repository module is followed through
the import analysis produced by ``python-imports``. Not supported (documented): Django REST
framework routers, class-based Flask views, ``add_url_rule``, computed paths.
"""

from __future__ import annotations

import ast
import re
import warnings
from dataclasses import dataclass
from typing import ClassVar

from neuroverse.analyzers.api_matching import join_paths, normalize_path
from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.models.code import ImportResolution, ModuleInfo, ParseStatus
from neuroverse.models.common import Confidence
from neuroverse.models.routes import RouteDef
from neuroverse.scanner.paths import read_bytes_safe

# class name -> (framework, prefix keyword, can be mounted on another object)
_CONSTRUCTORS: dict[str, tuple[str, str | None, bool]] = {
    "Flask": ("flask", None, False),
    "Blueprint": ("flask", "url_prefix", True),
    "FastAPI": ("fastapi", None, False),
    "APIRouter": ("fastapi", "prefix", True),
}
_REGISTER = {"register_blueprint": "url_prefix", "include_router": "prefix"}
_VERBS = frozenset({"get", "post", "put", "delete", "patch", "head", "options"})
_DJANGO_FUNCS = frozenset({"path", "re_path", "url"})
_MAX_DEPTH = 10

ObjKey = tuple[str, str]  # (module path, variable name)


@dataclass(slots=True)
class _Obj:
    framework: str
    prefix: str
    prefix_dynamic: bool
    mountable: bool


@dataclass(slots=True)
class _Registration:
    parent: ObjKey
    child: ObjKey
    prefix: str
    dynamic: bool


@dataclass(slots=True)
class _Mount:
    prefix: str
    dynamic: bool
    attached: bool  # False when a mountable object is never registered in analyzed code


@dataclass(slots=True)
class _UrlEntry:
    route: str
    is_regex: bool
    line: int
    include_target: str | None  # module path of an included urls module
    view: str | None


def _call_name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _const_str(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _kw(call: ast.Call, name: str) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == name:
            return keyword.value
    return None


def _parse(context: AnalyzerContext, module: ModuleInfo) -> ast.Module | None:
    try:
        source = read_bytes_safe(context.root / module.path, context.config.max_file_size_bytes)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return ast.parse(source, filename=module.path)
    except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
        return None


class _FlaskFastApiModel:
    """Tracks app/blueprint/router objects and how they are mounted on each other."""

    def __init__(self, by_path: dict[str, ModuleInfo], trees: dict[str, ast.Module]) -> None:
        self.by_path = by_path
        self.objects: dict[ObjKey, _Obj] = {}
        self.registrations: list[_Registration] = []
        self._collect_objects(trees)
        self._collect_registrations(trees)

    def resolve(self, module: ModuleInfo, expr: ast.expr) -> ObjKey | None:
        """Resolve a ``name`` or ``module.name`` expression to a tracked object."""
        if isinstance(expr, ast.Name):
            if (module.path, expr.id) in self.objects:
                return (module.path, expr.id)
            for imp in module.imports:
                if (
                    imp.name == expr.id
                    and imp.resolution is ImportResolution.INTERNAL
                    and imp.target_path
                    and (imp.target_path, expr.id) in self.objects
                ):
                    return (imp.target_path, expr.id)
        elif isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
            for imp in module.imports:
                if (
                    imp.name == expr.value.id
                    and imp.resolution is ImportResolution.INTERNAL
                    and imp.target_path
                    and (imp.target_path, expr.attr) in self.objects
                ):
                    return (imp.target_path, expr.attr)
        return None

    def _collect_objects(self, trees: dict[str, ast.Module]) -> None:
        for path, tree in trees.items():
            for node in ast.walk(tree):
                target: ast.expr | None = None
                value: ast.expr | None = None
                if isinstance(node, ast.Assign) and len(node.targets) == 1:
                    target, value = node.targets[0], node.value
                elif isinstance(node, ast.AnnAssign):
                    target, value = node.target, node.value
                if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
                    continue
                ctor = _CONSTRUCTORS.get(_call_name(value.func) or "")
                if ctor is None:
                    continue
                framework, prefix_kw, mountable = ctor
                prefix, dynamic = "", False
                expr = _kw(value, prefix_kw) if prefix_kw else None
                if expr is not None:
                    literal = _const_str(expr)
                    prefix, dynamic = (literal, False) if literal is not None else ("", True)
                self.objects[(path, target.id)] = _Obj(framework, prefix, dynamic, mountable)

    def _collect_registrations(self, trees: dict[str, ast.Module]) -> None:
        for path, tree in trees.items():
            module = self.by_path[path]
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                prefix_kw = _REGISTER.get(node.func.attr)
                if prefix_kw is None or not node.args:
                    continue
                parent = self.resolve(module, node.func.value)
                child = self.resolve(module, node.args[0])
                if parent is None or child is None:
                    continue
                expr = _kw(node, prefix_kw)
                literal = _const_str(expr) if expr is not None else ""
                self.registrations.append(
                    _Registration(
                        parent, child, literal or "", expr is not None and literal is None
                    )
                )

    def mounts(self, key: ObjKey, depth: int = 0) -> list[_Mount]:
        """Every way ``key`` is mounted, with the composed URL prefix of each."""
        obj = self.objects[key]
        parents = [r for r in self.registrations if r.child == key]
        if depth >= _MAX_DEPTH:
            return [_Mount(obj.prefix, True, False)]
        if not parents:
            return [_Mount(obj.prefix, obj.prefix_dynamic, attached=not obj.mountable)]
        out: list[_Mount] = []
        for reg in parents:
            for parent_mount in self.mounts(reg.parent, depth + 1):
                out.append(
                    _Mount(
                        join_paths(parent_mount.prefix, reg.prefix, obj.prefix),
                        parent_mount.dynamic or reg.dynamic or obj.prefix_dynamic,
                        parent_mount.attached,
                    )
                )
        return out

    def routes(self, trees: dict[str, ast.Module]) -> list[RouteDef]:
        found: list[RouteDef] = []
        for path, tree in trees.items():
            module = self.by_path[path]
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                    for decorator in node.decorator_list:
                        found.extend(self._from_decorator(module, node, decorator))
        return found

    def _from_decorator(
        self,
        module: ModuleInfo,
        func: ast.FunctionDef | ast.AsyncFunctionDef,
        decorator: ast.expr,
    ) -> list[RouteDef]:
        if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)):
            return []
        verb = decorator.func.attr
        if verb not in _VERBS | {"route", "api_route"}:
            return []
        key = self.resolve(module, decorator.func.value)
        if key is None:
            return []
        route_expr = (
            decorator.args[0]
            if decorator.args
            else (_kw(decorator, "rule") or _kw(decorator, "path"))
        )
        route_path = _const_str(route_expr)
        if route_path is None:
            return []  # non-literal path: never guessed
        methods, method_note = self._methods(verb, decorator)
        obj = self.objects[key]
        routes: list[RouteDef] = []
        for mount in self.mounts(key):
            notes = [method_note] if method_note else []
            if mount.dynamic:
                notes.append("a URL prefix is not a literal and was ignored")
            if not mount.attached:
                notes.append("blueprint/router is never registered in analyzed code")
            full = join_paths(mount.prefix, route_path)
            normalized = normalize_path(full)
            for method in methods:
                routes.append(
                    RouteDef(
                        id=f"route:{method}:{normalized}@{module.path}",
                        framework=obj.framework,
                        method=method,
                        path=full,
                        normalized_path=normalized,
                        handler=func.name,
                        file=module.path,
                        line=decorator.lineno,
                        confidence=Confidence.MEDIUM if notes else Confidence.HIGH,
                        note="; ".join(notes) or None,
                    )
                )
        return routes

    @staticmethod
    def _methods(verb: str, decorator: ast.Call) -> tuple[list[str], str | None]:
        if verb in _VERBS:
            return [verb.upper()], None
        expr = _kw(decorator, "methods")
        if expr is None:
            return ["GET"], None
        if isinstance(expr, ast.List | ast.Tuple | ast.Set):
            literals = [_const_str(e) for e in expr.elts]
            if all(item is not None for item in literals):
                return [str(item).upper() for item in literals], None
        return ["ANY"], "methods list is not a literal"


_GROUP = re.compile(r"\(\?P<[^>]+>[^)]*\)|\([^)]*\)")
_REGEX_META = re.compile(r"[\[\]*+?|\\(){}]")


def _regex_to_path(pattern: str) -> tuple[str, bool]:
    """Approximate a Django regex route as a path; returns ``(path, exact)``."""
    text = pattern.removeprefix("^").removesuffix("$")
    text = _GROUP.sub("{}", text.replace("{}", "\x00"))
    text = text.replace("\x00", "{}")
    return text, _REGEX_META.search(text.replace("{}", "")) is None


def _flatten_lists(value: ast.expr) -> list[ast.expr]:
    if isinstance(value, ast.List):
        return list(value.elts)
    if isinstance(value, ast.BinOp) and isinstance(value.op, ast.Add):
        return _flatten_lists(value.left) + _flatten_lists(value.right)
    return []


_WEB_FRAMEWORKS = frozenset({"flask", "fastapi", "django", "starlette"})


class PythonRouteAnalyzer(Analyzer):
    """Discovers Flask, FastAPI and Django routes."""

    name: ClassVar[str] = "python-routes"
    description: ClassVar[str] = "Discovers Flask, FastAPI, and Django routes from Python AST."
    capabilities: ClassVar[tuple[str, ...]] = ("routes", "frameworks")
    languages: ClassVar[tuple[str, ...]] = ("python",)
    depends_on: ClassVar[tuple[str, ...]] = ("python-imports",)
    order: ClassVar[int] = 30

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        modules = [
            m
            for m in (context.prior.modules if context.prior else [])
            if m.parse_status is ParseStatus.PARSED
        ]
        has_web = any(
            m.path.endswith("urls.py") or (imp.top_level or "").lower() in _WEB_FRAMEWORKS
            for m in modules
            for imp in m.imports
        ) or any(m.path.endswith("urls.py") for m in modules)
        if not has_web:
            return result
        by_path = {m.path: m for m in modules}
        trees = {m.path: t for m in modules if (t := _parse(context, m)) is not None}
        routes = _FlaskFastApiModel(by_path, trees).routes(trees)
        routes += self._django(by_path, trees)

        seen: dict[str, int] = {}
        for route in sorted(routes, key=lambda r: (r.file, r.line, r.method, r.path)):
            count = seen.get(route.id, 0) + 1
            seen[route.id] = count
            result.routes.append(
                route if count == 1 else route.model_copy(update={"id": f"{route.id}#{count}"})
            )
        return result

    # --- Django ------------------------------------------------------------------------

    def _django(
        self, by_path: dict[str, ModuleInfo], trees: dict[str, ast.Module]
    ) -> list[RouteDef]:
        alias_map: dict[str, list[str]] = {}
        for module in by_path.values():
            for alias in module.aliases:
                alias_map.setdefault(alias, []).append(module.path)

        entries: dict[str, list[_UrlEntry]] = {}
        for path, tree in trees.items():
            if not path.endswith("urls.py"):
                continue
            found = self._url_entries(tree, alias_map)
            if found:
                entries[path] = found
        if not entries:
            return []

        included = {
            e.include_target for items in entries.values() for e in items if e.include_target
        }
        roots = [p for p in entries if p not in included] or list(entries)
        routes: list[RouteDef] = []

        def walk(module_path: str, prefix: str, stack: tuple[str, ...]) -> None:
            for entry in entries.get(module_path, []):
                piece, exact = (
                    _regex_to_path(entry.route) if entry.is_regex else (entry.route, True)
                )
                if entry.include_target:
                    if entry.include_target not in stack and len(stack) < _MAX_DEPTH:
                        walk(entry.include_target, join_paths(prefix, piece), (*stack, module_path))
                    continue
                full = join_paths(prefix, piece)
                normalized = normalize_path(full)
                if entry.is_regex:
                    confidence = Confidence.MEDIUM if exact else Confidence.LOW
                    note = "route is a regular expression"
                    note += "" if exact else "; path is approximate"
                else:
                    confidence, note = Confidence.HIGH, None
                routes.append(
                    RouteDef(
                        id=f"route:ANY:{normalized}@{module_path}",
                        framework="django",
                        method="ANY",
                        path=full,
                        normalized_path=normalized,
                        handler=entry.view,
                        file=module_path,
                        line=entry.line,
                        confidence=confidence,
                        note=note,
                    )
                )

        for root in sorted(roots):
            walk(root, "", ())
        return routes

    @staticmethod
    def _url_entries(tree: ast.Module, alias_map: dict[str, list[str]]) -> list[_UrlEntry]:
        out: list[_UrlEntry] = []
        for node in tree.body:
            value: ast.expr | None = None
            if (
                isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "urlpatterns" for t in node.targets)
            ) or (
                isinstance(node, ast.AugAssign)
                and isinstance(node.target, ast.Name)
                and node.target.id == "urlpatterns"
            ):
                value = node.value
            if value is None:
                continue
            for element in _flatten_lists(value):
                if not isinstance(element, ast.Call):
                    continue
                if _call_name(element.func) not in _DJANGO_FUNCS:
                    continue
                route = _const_str(element.args[0]) if element.args else None
                if route is None or len(element.args) < 2:
                    continue
                is_regex = _call_name(element.func) in {"re_path", "url"}
                second = element.args[1]
                if isinstance(second, ast.Call) and _call_name(second.func) == "include":
                    dotted = _const_str(second.args[0]) if second.args else None
                    candidates = alias_map.get(dotted, []) if dotted is not None else []
                    if len(candidates) == 1:
                        out.append(_UrlEntry(route, is_regex, element.lineno, candidates[0], None))
                    continue
                view = ast.unparse(second)[:60]
                out.append(_UrlEntry(route, is_regex, element.lineno, None, view))
        return out
