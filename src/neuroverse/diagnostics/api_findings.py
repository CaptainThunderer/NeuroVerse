"""Findings derived from API route/call analysis.

Every finding carries evidence pointing at real source locations. Finding IDs depend on
the *subject* (kind, file, method, path), never on line numbers, so they stay stable
across edits that merely move code.
"""

from __future__ import annotations

import hashlib

from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.findings import Finding, FindingKind, Severity
from neuroverse.models.routes import ApiCall, ApiIntelligence, ApiMatch, MatchStatus, RouteDef

ANALYZER_CALLS = "js-api"
ANALYZER_ROUTES = "python-routes"


def finding_id(kind: FindingKind, *key_parts: str) -> str:
    digest = hashlib.sha1("|".join((kind.value, *key_parts)).encode("utf-8")).hexdigest()[:10]
    return f"F-{kind.value}-{digest}"


def _call_evidence(call: ApiCall, detail: str) -> Evidence:
    return Evidence(
        analyzer=ANALYZER_CALLS,
        kind=EvidenceKind.PATTERN,
        path=call.file,
        line=call.line,
        detail=detail,
        confidence=call.confidence,
    )


def _route_evidence(route: RouteDef, detail: str) -> Evidence:
    return Evidence(
        analyzer=ANALYZER_ROUTES,
        kind=EvidenceKind.AST,
        path=route.file,
        line=route.line,
        detail=detail,
        confidence=route.confidence,
    )


def _label(call: ApiCall) -> str:
    return f"{call.method or '?'} {call.path}"


def build_api_findings(api: ApiIntelligence) -> list[Finding]:
    """Derive findings from routes, calls and matches."""
    findings: dict[str, Finding] = {}

    def add(finding: Finding) -> None:
        existing = findings.get(finding.id)
        if existing is None:
            findings[finding.id] = finding
            return
        merged = [*existing.evidence, *finding.evidence]
        nodes = sorted({*existing.node_ids, *finding.node_ids})
        findings[finding.id] = existing.model_copy(update={"evidence": merged, "node_ids": nodes})

    routes = {r.id: r for r in api.routes}
    matches_by_call: dict[str, list[ApiMatch]] = {}
    matched_routes: set[str] = set()
    for match in api.matches:
        matches_by_call.setdefault(match.call_id, []).append(match)
        if match.status is not MatchStatus.METHOD_MISMATCH:
            matched_routes.add(match.route_id)

    for call in api.calls:
        file_node = f"file:{call.file}"
        if call.dynamic:
            add(
                Finding(
                    id=finding_id(FindingKind.DYNAMIC_ENDPOINT, call.file, call.library, call.raw),
                    kind=FindingKind.DYNAMIC_ENDPOINT,
                    severity=Severity.INFO,
                    title="API endpoint could not be resolved statically",
                    message=f"The {call.library} call `{call.raw}` builds its URL dynamically, "
                    "so it cannot be matched to a backend route.",
                    confidence=Confidence.LOW,
                    node_ids=[file_node],
                    evidence=[_call_evidence(call, f"{call.library}({call.raw}) is dynamic")],
                )
            )
            continue
        if call.external or call.path is None:
            continue
        call_matches = matches_by_call.get(call.id, [])
        if not call_matches:
            unsure = call.base_unknown or call.confidence is not Confidence.HIGH
            add(
                Finding(
                    id=finding_id(
                        FindingKind.UNMATCHED_API_CALL, call.file, call.method or "?", call.path
                    ),
                    kind=FindingKind.UNMATCHED_API_CALL,
                    severity=Severity.INFO if call.base_unknown else Severity.WARNING,
                    title="Frontend API call has no matching backend route",
                    message=f"{_label(call)} is called from {call.file} but no discovered "
                    "backend route has that path. The route may be defined outside the "
                    "analyzed code or behind a proxy/prefix that was not detected."
                    + (
                        " The call's base URL is unresolved, so this is uncertain."
                        if unsure
                        else ""
                    ),
                    confidence=Confidence.LOW if call.base_unknown else call.confidence,
                    node_ids=[file_node],
                    evidence=[_call_evidence(call, f"{call.library} {_label(call)} has no match")],
                )
            )
        elif all(m.status is MatchStatus.METHOD_MISMATCH for m in call_matches):
            for match in call_matches:
                route = routes[match.route_id]
                add(
                    Finding(
                        id=finding_id(
                            FindingKind.METHOD_MISMATCH,
                            call.file,
                            call.method or "?",
                            call.path,
                            route.method,
                        ),
                        kind=FindingKind.METHOD_MISMATCH,
                        severity=Severity.WARNING,
                        title="HTTP method differs from the backend route",
                        message=f"{call.file} calls {_label(call)} but the matching route "
                        f"{route.method} {route.path} ({route.file}) does not accept that method.",
                        confidence=match.confidence,
                        node_ids=[file_node, route.id],
                        evidence=[
                            _call_evidence(call, f"{call.library} {_label(call)}"),
                            _route_evidence(route, f"route allows {route.method} only"),
                        ],
                    )
                )

    if api.calls:  # without any frontend calls, "unreferenced" would be pure noise
        for route in api.routes:
            if route.id in matched_routes or any(m.route_id == route.id for m in api.matches):
                continue
            add(
                Finding(
                    id=finding_id(
                        FindingKind.UNREFERENCED_ROUTE,
                        route.file,
                        route.method,
                        route.normalized_path,
                    ),
                    kind=FindingKind.UNREFERENCED_ROUTE,
                    severity=Severity.INFO,
                    title="Backend route is not called by the analyzed frontend",
                    message=f"{route.method} {route.path} ({route.framework}) has no matching "
                    "call in the analyzed frontend code. It may be used by other clients.",
                    confidence=route.confidence,
                    node_ids=[route.id],
                    evidence=[_route_evidence(route, f"{route.method} {route.path} defined here")],
                )
            )
    return sorted(findings.values(), key=lambda f: f.id)
