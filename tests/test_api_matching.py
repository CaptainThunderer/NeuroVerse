import pytest

from neuroverse.analyzers.api_matching import join_paths, match_api, normalize_path
from neuroverse.models import ApiCall, Confidence, MatchStatus, RouteDef


def route(method, path, rid=None):
    norm = normalize_path(path)
    return RouteDef(
        id=rid or f"route:{method}:{norm}", framework="flask", method=method, path=path,
        normalized_path=norm, file="b.py", line=1, confidence=Confidence.HIGH,
    )  # fmt: skip


def call(method, path, cid="c1", base_unknown=False, **kw):
    return ApiCall(
        id=cid, library="fetch", method=method, raw="x", path=path, base_unknown=base_unknown,
        file="f.js", line=1, confidence=Confidence.HIGH, **kw,
    )  # fmt: skip


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/api/users/", "/api/users"),
        ("/users/<int:id>", "/users/{}"),
        ("/users/{user_id}/posts", "/users/{}/posts"),
        ("/a/:id/b", "/a/{}/b"),
        ("users//42?x=1#top", "/users/42"),
        ("", "/"),
        ("/", "/"),
        ("/file-{id}.json", "/{}"),
    ],
)
def test_normalize_path(raw, expected):
    assert normalize_path(raw) == expected


def test_join_paths():
    assert join_paths("/api", "/orders", "/") == "/api/orders/"
    assert join_paths("", "/x") == "/x"
    assert join_paths("/v2/", "items") == "/v2/items"
    assert join_paths("", "") == "/"


def test_exact_path_and_method_is_confirmed():
    (m,) = match_api([route("GET", "/users")], [call("GET", "/users")])
    assert m.status is MatchStatus.CONFIRMED and m.confidence is Confidence.HIGH


def test_parameters_match_parameters_confirmed():
    (m,) = match_api([route("GET", "/users/<int:id>")], [call("GET", "/users/{}")])
    assert m.status is MatchStatus.CONFIRMED


def test_literal_value_for_a_parameter_is_only_heuristic():
    (m,) = match_api([route("GET", "/users/{id}")], [call("GET", "/users/42")])
    assert m.status is MatchStatus.HEURISTIC and "parameter" in m.reason


def test_parameter_in_call_does_not_match_literal_route_segment():
    assert match_api([route("GET", "/users/me")], [call("GET", "/users/{}")]) == []


def test_method_mismatch_is_reported_not_hidden():
    (m,) = match_api([route("GET", "/orders")], [call("POST", "/orders")])
    assert m.status is MatchStatus.METHOD_MISMATCH and "POST" in m.reason


def test_mismatch_is_dropped_when_another_route_accepts_the_method():
    routes = [route("GET", "/orders"), route("POST", "/orders")]
    (m,) = match_api(routes, [call("POST", "/orders")])
    assert m.status is MatchStatus.CONFIRMED and m.route_id == routes[1].id


def test_any_method_route_is_heuristic_because_method_is_unverified():
    (m,) = match_api([route("ANY", "/status")], [call("DELETE", "/status")])
    assert m.status is MatchStatus.HEURISTIC and "any method" in m.reason


def test_unknown_call_method_is_heuristic():
    (m,) = match_api([route("GET", "/x")], [call(None, "/x")])
    assert m.status is MatchStatus.HEURISTIC


def test_unresolved_base_matches_by_suffix_but_only_heuristically():
    (m,) = match_api([route("GET", "/api/v1/ping")], [call("GET", "/ping", base_unknown=True)])
    assert m.status is MatchStatus.HEURISTIC and "suffix" in m.reason


def test_suffix_match_needs_a_literal_anchor():
    routes = [route("GET", "/accounts/{id}"), route("GET", "/items/{id}")]
    assert match_api(routes, [call("GET", "/ping", base_unknown=True)]) == []


def test_suffix_matching_never_applies_without_unknown_base():
    assert match_api([route("GET", "/api/ping")], [call("GET", "/ping")]) == []


def test_external_dynamic_and_unresolved_calls_are_skipped():
    calls = [
        call("GET", "/x", cid="a", external=True),
        call("GET", None, cid="b", dynamic=True),
        call("GET", None, cid="c"),
    ]
    assert match_api([route("GET", "/x")], calls) == []


def test_trailing_slash_is_insignificant():
    (m,) = match_api([route("GET", "/orders/")], [call("GET", "/orders")])
    assert m.status is MatchStatus.CONFIRMED
