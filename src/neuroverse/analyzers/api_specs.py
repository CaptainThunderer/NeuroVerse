"""Offline static parsers for OpenAPI/Swagger JSON, GraphQL SDL, and Protocol Buffers.

Extracts declared API operations with source evidence and zero network requests.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

_HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options"})


@dataclass(frozen=True, slots=True)
class ApiSpecOperation:
    spec_format: str  # "openapi" | "graphql" | "proto"
    kind: str  # HTTP method, "Query"/"Mutation"/"Subscription", or "rpc"
    name: str  # path, field name, or "Service.Rpc"
    source_path: str
    line: int | None = None


def parse_openapi_json(text: str, source: str) -> list[ApiSpecOperation]:
    """Parse paths and HTTP methods from an OpenAPI 3.x or Swagger 2.x JSON document."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    if "openapi" not in data and "swagger" not in data:
        return []
    paths = data.get("paths")
    if not isinstance(paths, dict):
        return []
    ops: list[ApiSpecOperation] = []
    for route_path, methods in paths.items():
        if not isinstance(methods, dict):
            continue
        for method in methods:
            low = str(method).lower()
            if low in _HTTP_METHODS:
                ops.append(
                    ApiSpecOperation(
                        spec_format="openapi",
                        kind=low.upper(),
                        name=str(route_path),
                        source_path=source,
                    )
                )
    return ops


_GQL_TYPE_RE = re.compile(r"\btype\s+(Query|Mutation|Subscription)\s*\{([^}]*)\}", re.DOTALL)
_GQL_FIELD_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*(?:\(|:)", re.MULTILINE)


def parse_graphql_sdl(text: str, source: str) -> list[ApiSpecOperation]:
    """Parse Query, Mutation, and Subscription fields from a GraphQL SDL schema."""
    ops: list[ApiSpecOperation] = []
    for m in _GQL_TYPE_RE.finditer(text):
        root_kind = m.group(1)
        block_start = m.start(2)
        for fm in _GQL_FIELD_RE.finditer(m.group(2)):
            line = text.count("\n", 0, block_start + fm.start()) + 1
            ops.append(
                ApiSpecOperation(
                    spec_format="graphql",
                    kind=root_kind,
                    name=fm.group(1),
                    source_path=source,
                    line=line,
                )
            )
    return ops


_PROTO_SVC_RE = re.compile(r"\bservice\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{([^}]*)\}", re.DOTALL)
_PROTO_RPC_RE = re.compile(r"\brpc\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", re.MULTILINE)


def parse_proto_services(text: str, source: str) -> list[ApiSpecOperation]:
    """Parse ``service`` / ``rpc`` declarations from a ``.proto`` file."""
    ops: list[ApiSpecOperation] = []
    for m in _PROTO_SVC_RE.finditer(text):
        svc = m.group(1)
        block_start = m.start(2)
        for rm in _PROTO_RPC_RE.finditer(m.group(2)):
            line = text.count("\n", 0, block_start + rm.start()) + 1
            ops.append(
                ApiSpecOperation(
                    spec_format="proto",
                    kind="rpc",
                    name=f"{svc}.{rm.group(1)}",
                    source_path=source,
                    line=line,
                )
            )
    return ops


@dataclass(frozen=True, slots=True)
class ApiSpecMatch:
    spec_format: str
    spec_path: str
    method: str
    path: str
    status: str  # "confirmed" | "method_mismatch" | "unresolved"
    route_id: str | None = None
    route_file: str | None = None
    route_line: int | None = None


def _norm_spec_path(raw: str) -> str:
    # Normalize OpenAPI {id} and Flask <id> / FastAPI {id} to {}
    norm = re.sub(r"\{[^}]+\}|<[^>]+>", "{}", raw.strip())
    if not norm.startswith("/"):
        norm = "/" + norm
    return norm.rstrip("/") or "/"


def match_openapi_to_routes(
    ops: list[ApiSpecOperation], routes: list[tuple[str, str, str, str, int]]
) -> list[ApiSpecMatch]:
    """Match OpenAPI operations to discovered backend routes ``(id, method, path, file, line)``.

    Requires exact normalized path matching; emits ``confirmed`` only when both path and HTTP
    method match, ``method_mismatch`` when only path matches, and ``unresolved`` otherwise.
    """
    by_path: dict[str, list[tuple[str, str, str, str, int]]] = {}
    for route in routes:
        by_path.setdefault(_norm_spec_path(route[2]), []).append(route)

    matches: list[ApiSpecMatch] = []
    for op in ops:
        if op.spec_format != "openapi":
            continue
        np = _norm_spec_path(op.name)
        cands = by_path.get(np, [])
        exact = next((c for c in cands if c[1].upper() == op.kind.upper()), None)
        if exact is not None:
            matches.append(
                ApiSpecMatch(
                    spec_format="openapi",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=np,
                    status="confirmed",
                    route_id=exact[0],
                    route_file=exact[3],
                    route_line=exact[4],
                )
            )
        elif cands:
            first = cands[0]
            matches.append(
                ApiSpecMatch(
                    spec_format="openapi",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=np,
                    status="method_mismatch",
                    route_id=first[0],
                    route_file=first[3],
                    route_line=first[4],
                )
            )
        else:
            matches.append(
                ApiSpecMatch(
                    spec_format="openapi",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=np,
                    status="unresolved",
                )
            )
    return matches


def match_graphql_to_symbols(
    ops: list[ApiSpecOperation], symbols: list[tuple[str, str | None, str, int]]
) -> list[ApiSpecMatch]:
    """Conservatively match GraphQL fields to discovered symbols ``(name, parent, file, line)``.

    Never emits ``confirmed`` from name similarity alone: unique exact matches are
    ``resolved_structural``, multiple matches are ``ambiguous``, and missing ones ``unresolved``.
    """
    by_name: dict[str, list[tuple[str, str | None, str, int]]] = {}
    for sym in symbols:
        by_name.setdefault(sym[0], []).append(sym)
    out: list[ApiSpecMatch] = []
    for op in ops:
        if op.spec_format != "graphql":
            continue
        cands = by_name.get(op.name, [])
        if len(cands) == 1:
            s = cands[0]
            out.append(
                ApiSpecMatch(
                    spec_format="graphql",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=op.name,
                    status="resolved_structural",
                    route_file=s[2],
                    route_line=s[3],
                )
            )
        elif len(cands) > 1:
            out.append(
                ApiSpecMatch(
                    spec_format="graphql",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=op.name,
                    status="ambiguous",
                )
            )
        else:
            out.append(
                ApiSpecMatch(
                    spec_format="graphql",
                    spec_path=op.source_path,
                    method=op.kind,
                    path=op.name,
                    status="unresolved",
                )
            )
    return out


def match_proto_to_symbols(
    ops: list[ApiSpecOperation], symbols: list[tuple[str, str | None, str, int]]
) -> list[ApiSpecMatch]:
    """Conservatively match Proto ``Service.Rpc`` declarations to ``(name, parent, file, line)``.

    Matches only when both the enclosing ``Service`` parent name and ``Rpc`` method name match.
    """
    by_key: dict[tuple[str, str], list[tuple[str, str | None, str, int]]] = {}
    for sym in symbols:
        if sym[1]:
            by_key.setdefault((sym[1], sym[0]), []).append(sym)
    out: list[ApiSpecMatch] = []
    for op in ops:
        if op.spec_format != "proto" or "." not in op.name:
            continue
        svc, rpc = op.name.split(".", 1)
        cands = by_key.get((svc, rpc), [])
        if len(cands) == 1:
            s = cands[0]
            out.append(
                ApiSpecMatch(
                    spec_format="proto",
                    spec_path=op.source_path,
                    method="RPC",
                    path=op.name,
                    status="resolved_structural",
                    route_file=s[2],
                    route_line=s[3],
                )
            )
        elif len(cands) > 1:
            out.append(
                ApiSpecMatch(
                    spec_format="proto",
                    spec_path=op.source_path,
                    method="RPC",
                    path=op.name,
                    status="ambiguous",
                )
            )
        else:
            out.append(
                ApiSpecMatch(
                    spec_format="proto",
                    spec_path=op.source_path,
                    method="RPC",
                    path=op.name,
                    status="unresolved",
                )
            )
    return out
