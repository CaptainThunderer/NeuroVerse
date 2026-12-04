"""Path normalization and frontend-call / backend-route matching.

Matching is purely static. A match is ``confirmed`` only when the method is explicitly
equal and every path segment lines up with nothing unresolved. Everything weaker is
``heuristic`` and says why. A path match with a different method is ``method_mismatch``.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from neuroverse.models.common import Confidence
from neuroverse.models.routes import ApiCall, ApiMatch, MatchStatus, RouteDef

PARAM = "{}"
_WHOLE_PARAM = re.compile(r"<[^>]*>|\{[^}]*\}|:[A-Za-z_]\w*")


def normalize_path(path: str) -> str:
    """Normalize a URL path: no query/fragment, parameters become ``{}``, no trailing slash."""
    clean = path.split("?", 1)[0].split("#", 1)[0]
    segments: list[str] = []
    for segment in clean.split("/"):
        if not segment:
            continue
        if _WHOLE_PARAM.fullmatch(segment) or "<" in segment or "{" in segment:
            segments.append(PARAM)
        else:
            segments.append(segment)
    return "/" + "/".join(segments)


def join_paths(*parts: str) -> str:
    """Join path fragments with single slashes, preserving a trailing slash of the last."""
    joined = "/".join(p.strip("/") for p in parts if p and p.strip("/"))
    trailing = bool(parts) and parts[-1].endswith("/") and joined != ""
    return "/" + joined + ("/" if trailing else "")


def _segments(path: str) -> list[str]:
    return [s for s in path.split("/") if s]


def _compare(call_segs: list[str], route_segs: list[str]) -> tuple[bool, bool]:
    """Return ``(matches, literal_vs_param)`` for equal-length segment lists."""
    if len(call_segs) != len(route_segs):
        return False, False
    literal_vs_param = False
    for call_seg, route_seg in zip(call_segs, route_segs, strict=True):
        if call_seg == route_seg:
            continue
        if route_seg == PARAM:
            literal_vs_param = True  # a concrete value where the route has a parameter
            continue
        return False, False
    return True, literal_vs_param


def _path_match(call: ApiCall, route: RouteDef) -> tuple[bool, bool, bool]:
    """Return ``(matches, literal_vs_param, via_suffix)``."""
    assert call.path is not None
    call_segs = _segments(call.path)
    route_segs = _segments(route.normalized_path)
    ok, literal = _compare(call_segs, route_segs)
    if ok:
        return True, literal, False
    if call.base_unknown and call_segs and len(route_segs) > len(call_segs):
        tail = route_segs[len(route_segs) - len(call_segs) :]
        ok, literal = _compare(call_segs, tail)
        # A suffix match must be anchored by a literal segment that really is equal;
        # otherwise a route ending in a parameter would match any one-segment call.
        anchored = any(c == r and r != PARAM for c, r in zip(call_segs, tail, strict=True))
        if ok and anchored:
            return True, literal, True
    return False, False, False


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + "."


def match_api(routes: Sequence[RouteDef], calls: Sequence[ApiCall]) -> list[ApiMatch]:
    """Match each resolvable, non-external call against all routes."""
    matches: list[ApiMatch] = []
    for call in calls:
        if call.path is None or call.external or call.dynamic:
            continue
        good: list[ApiMatch] = []
        mismatched: list[ApiMatch] = []
        for route in routes:
            ok, literal, suffix = _path_match(call, route)
            if not ok:
                continue
            caveats: list[str] = []
            if suffix:
                caveats.append("call has an unresolved base URL, matched on the path suffix")
            elif call.base_unknown:
                caveats.append("call has an unresolved base URL")
            if literal:
                caveats.append("a literal value stands where the route has a parameter")
            if call.method is None:
                caveats.append("call method could not be determined")
            if route.method == "ANY":
                caveats.append("route accepts any method, so the method is not verified")

            method_ok = route.method == "ANY" or call.method in (None, route.method)
            if not method_ok:
                mismatched.append(
                    ApiMatch(
                        call_id=call.id,
                        route_id=route.id,
                        status=MatchStatus.METHOD_MISMATCH,
                        reason=f"path matches but call uses {call.method} and the route "
                        f"only allows {route.method}",
                        confidence=Confidence.MEDIUM,
                    )
                )
                continue
            if caveats:
                good.append(
                    ApiMatch(
                        call_id=call.id,
                        route_id=route.id,
                        status=MatchStatus.HEURISTIC,
                        reason=_sentence("; ".join(caveats)),
                        confidence=Confidence.MEDIUM,
                    )
                )
            else:
                good.append(
                    ApiMatch(
                        call_id=call.id,
                        route_id=route.id,
                        status=MatchStatus.CONFIRMED,
                        reason=f"Path and method ({call.method}) match exactly.",
                        confidence=Confidence.HIGH,
                    )
                )
        matches.extend(good if good else mismatched)
    matches.sort(key=lambda m: (m.call_id, m.route_id))
    return matches
