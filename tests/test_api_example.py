"""End-to-end expectations for examples/api_fullstack (all three backends + JS/TS)."""

from helpers import EXAMPLES, scan
from neuroverse.models import EdgeKind, MatchStatus, NodeKind


def result():
    return scan(EXAMPLES / "api_fullstack")


def test_all_backend_routes_are_discovered():
    got = {(r.framework, r.method, r.normalized_path) for r in result().api.routes}
    assert got == {
        ("flask", "GET", "/api/orders"), ("flask", "GET", "/api/orders/{}"),
        ("flask", "DELETE", "/api/orders/{}"), ("flask", "GET", "/health"),
        ("flask", "GET", "/admin/stats"),
        ("fastapi", "GET", "/v2/items/{}"), ("fastapi", "POST", "/v2/items"), ("fastapi", "GET", "/ping"),
        ("django", "ANY", "/accounts/{}"), ("django", "ANY", "/accounts/login"), ("django", "ANY", "/status"),
    }  # fmt: skip


def test_match_statuses():
    r = result()
    calls = {c.id: c for c in r.api.calls}
    seen = {
        (calls[m.call_id].file, calls[m.call_id].line, m.status): m.route_id for m in r.api.matches
    }
    assert seen[("frontend/src/api.js", 7, MatchStatus.CONFIRMED)].startswith("route:GET:/api/orders@")
    assert seen[("frontend/src/api.js", 11, MatchStatus.CONFIRMED)].startswith("route:DELETE:/api/orders/{}@")
    assert ("frontend/src/api.js", 15, MatchStatus.METHOD_MISMATCH) in seen
    assert seen[("frontend/src/items.ts", 6, MatchStatus.CONFIRMED)].startswith("route:GET:/v2/items/{}@")
    assert seen[("frontend/src/items.ts", 10, MatchStatus.CONFIRMED)].startswith("route:POST:/v2/items@")
    assert seen[("frontend/src/items.ts", 12, MatchStatus.HEURISTIC)].startswith("route:GET:/ping@")
    assert seen[("frontend/src/items.ts", 14, MatchStatus.CONFIRMED)].startswith("route:GET:/admin/stats@")


def test_exact_findings():
    got = sorted((f.kind.value, f.severity.value) for f in result().findings)
    assert got == sorted(
        [("method-mismatch", "warning"), ("unmatched-api-call", "warning"), ("dynamic-endpoint", "info")]
        + [("unreferenced-route", "info")] * 5
    )


def test_graph_contains_real_route_nodes_and_evidenced_edges():
    r = result()
    route_nodes = [n for n in r.graph.nodes if n.kind is NodeKind.ROUTE]
    assert len(route_nodes) == len(r.api.routes) == 11
    defines = [e for e in r.graph.edges if e.kind is EdgeKind.DEFINES_ROUTE]
    calls = [e for e in r.graph.edges if e.kind is EdgeKind.CALLS_API]
    assert len(defines) == 11 and calls
    assert all(e.evidence and e.evidence[0].line for e in defines + calls)
    ids = {e.id for e in calls}
    assert any(i.startswith("calls_api:file:frontend/src/items.ts->route:GET:/v2/items/{}@") for i in ids)
    # the method-mismatched call still links to the route it targets, flagged in the evidence
    mismatch = next(e for e in calls if "method_mismatch" in e.evidence[0].detail)
    assert mismatch.evidence[0].path == "frontend/src/api.js"


def test_selecting_a_route_reveals_its_callers():
    """Graph-level equivalent of 'select a backend route -> see frontend callers'."""
    r = result()
    route = next(n for n in r.graph.nodes if n.id.startswith("route:GET:/v2/items/{}@"))
    callers = {e.source for e in r.graph.edges if e.kind is EdgeKind.CALLS_API and e.target == route.id}
    assert callers == {"file:frontend/src/items.ts"}


def test_base_urls_and_frameworks():
    r = result()
    assert [(b.value, b.kind) for b in r.api.base_urls] == [("/api", "literal")]
    names = {f.name for f in r.frameworks}
    # Detected from imports/manifests only: React comes from package.json; the Python
    # frameworks have no manifest here but are imported by the code.
    assert {"Flask", "FastAPI", "Django", "React"} <= names
