import pytest

from helpers import make_repo, scan
from neuroverse.analyzers.js_api import (
    BASE,
    eval_expr,
    finalize_url,
    lex,
    parse_object,
    read_call_args,
    split_top_level,
)


def calls(tmp_path, files):
    make_repo(tmp_path, files)
    return scan(tmp_path).api.calls


def one(tmp_path, source, name="a.js"):
    (call,) = calls(tmp_path, {name: source})
    return call


# --- lexer -------------------------------------------------------------------------------


def test_lex_blanks_comments_and_string_text_but_keeps_offsets():
    text = 'a = "x//y"; // fetch("/c")\n/* axios.get("/d") */ b = `t${f("q")}u`;\n'
    code, masked = lex(text)
    assert len(code) == len(masked) == len(text)
    assert code.count("\n") == text.count("\n")
    assert "fetch" not in code and "axios" not in code
    assert '"x//y"' in code  # string content survives in `code` ...
    assert "x//y" not in masked  # ... but is blanked in `masked`
    assert 'f("' in masked  # expression inside ${} is code, strings in it are blanked
    assert "t" not in masked.split("`")[1].replace("f", "").replace("q", "").replace("$", "")


def test_lex_handles_unterminated_constructs_without_hanging():
    for text in ['"unterminated', "`open template ${", "/* never closed", "'a\\", "x = `${`${`"]:
        code, masked = lex(text)
        assert len(code) == len(masked) == len(text)


def test_split_top_level_respects_strings_and_brackets():
    assert split_top_level("a, 'b,c', f(d, e), [1, 2], {k: 1, j: 2}, `x,${y}`", ",") == [
        "a", " 'b,c'", " f(d, e)", " [1, 2]", " {k: 1, j: 2}", " `x,${y}`"
    ]  # fmt: skip


def test_read_call_args():
    code = 'fetch("/a(b)", { method: "POST", body: JSON.stringify({a: 1}) }) + more'
    assert read_call_args(code, code.index("(")) == [
        '"/a(b)"', '{ method: "POST", body: JSON.stringify({a: 1}) }'
    ]
    assert read_call_args("f()", 1) == []
    assert read_call_args("f(a, b", 1) is None


def test_parse_object():
    # keys that are not plain identifiers (e.g. 'a-b') are skipped; the rest still parse
    assert parse_object("{ url: '/x', method: \"POST\", 'a-b': 1 }") == {
        "url": "'/x'", "method": '"POST"'
    }  # fmt: skip
    assert parse_object("{ url, ...rest, method: 'get' }") == {
        "url": "url", "...": "rest", "method": "'get'"
    }  # fmt: skip
    assert parse_object("notAnObject") is None


@pytest.mark.parametrize(
    "expr,consts,expected",
    [
        ("'/a'", {}, "/a"),
        ('"/a" + "/b"', {}, "/a/b"),
        ("`/users/${id}`", {}, "/users/{}"),
        ("`${ROOT}/x`", {"ROOT": "/v2"}, "/v2/x"),
        ("ROOT + '/x'", {"ROOT": "/v2"}, "/v2/x"),
        ("`${missing}/x`", {}, BASE + "/x"),
        ("someFn() + '/x'", {}, BASE + "/x"),
        ("`/a/${b}/c/${d}`", {}, "/a/{}/c/{}"),
        ("url", {}, BASE),
    ],
)
def test_eval_expr(expr, consts, expected):
    assert eval_expr(expr, consts) == expected


def test_finalize_url_cases():
    assert finalize_url("/a/b?x=1").path == "/a/b"
    assert finalize_url("http://localhost:5000/api/x").external is False
    assert finalize_url("https://example.com/api/x").external is True
    assert finalize_url(BASE + "/ping").base_unknown is True
    assert finalize_url(BASE).dynamic is True
    rel = finalize_url("users")
    assert rel.relative and rel.path == "/users"


# --- discovery -----------------------------------------------------------------------------


def test_fetch_default_method_and_explicit_method(tmp_path):
    result = calls(
        tmp_path,
        {"a.js": "fetch('/a');\nfetch('/b', { method: 'post', body: x });\nfetch('/c', opts);\nfetch('/d', {...o});\n"},
    )
    assert [(c.path, c.method) for c in result] == [
        ("/a", "GET"), ("/b", "POST"), ("/c", None), ("/d", None)
    ]
    assert [c.confidence.value for c in result] == ["high", "high", "medium", "medium"]


def test_axios_verbs_config_and_request(tmp_path):
    src = (
        "axios.get('/a');\naxios.delete(`/b/${id}`);\naxios({ url: '/c', method: 'put' });\n"
        "axios.request({ url: '/d' });\naxios('/e', { method: 'patch' });\n"
    )
    assert [(c.path, c.method) for c in calls(tmp_path, {"a.js": src})] == [
        ("/a", "GET"), ("/b/{}", "DELETE"), ("/c", "PUT"), ("/d", "GET"), ("/e", "PATCH")
    ]


def test_axios_instance_base_url_is_applied(tmp_path):
    src = "const api = axios.create({ baseURL: '/api/v1' });\napi.get('/users');\napi.post(`/users/${id}`);\n"
    result = calls(tmp_path, {"a.js": src})
    assert [(c.path, c.method) for c in result] == [("/api/v1/users", "GET"), ("/api/v1/users/{}", "POST")]


def test_instance_defined_in_another_file_has_lower_confidence(tmp_path):
    result = calls(
        tmp_path,
        {
            "client.js": "export const http = axios.create({ baseURL: '/api' });\n",
            "use.js": "import { http } from './client';\nhttp.get('/x');\n",
        },
    )
    (call,) = result
    assert call.path == "/api/x" and call.confidence.value == "medium"


def test_ambiguous_cross_file_instances_are_not_guessed(tmp_path):
    result = calls(
        tmp_path,
        {
            "a.js": "export const http = axios.create({ baseURL: '/one' });\n",
            "b.js": "export const http = axios.create({ baseURL: '/two' });\n",
            "use.js": "http.get('/x');\n",
        },
    )
    assert result == []


def test_axios_defaults_base_url(tmp_path):
    result = calls(tmp_path, {"a.js": "axios.defaults.baseURL = '/svc';\naxios.get('/x');\n"})
    assert [c.path for c in result] == ["/svc/x"]


def test_non_axios_receivers_are_ignored(tmp_path):
    assert calls(tmp_path, {"a.js": "cache.get('/x'); map.delete('/y'); window.fetchData('/z'); myfetch('/w');\n"}) == []


def test_constants_templates_and_concatenation(tmp_path):
    src = "const ROOT = '/v2';\nfetch(`${ROOT}/items/${id}`);\nfetch(ROOT + '/items');\n"
    assert sorted(c.path for c in calls(tmp_path, {"a.js": src})) == ["/v2/items", "/v2/items/{}"]


def test_env_base_is_unresolved_never_guessed(tmp_path):
    src = "const BASE_URL = import.meta.env.VITE_API;\nfetch(`${BASE_URL}/ping`);\nfetch(`${process.env.API}/pong`);\n"
    result = calls(tmp_path, {"a.js": src})
    assert [(c.path, c.base_unknown, c.confidence.value) for c in result] == [
        ("/ping", True, "medium"), ("/pong", True, "medium")
    ]


def test_dynamic_calls_are_reported_as_dynamic(tmp_path):
    result = calls(tmp_path, {"a.js": "fetch(url);\nfetch(getUrl(id));\nfetch(`${x}`);\n"})
    assert all(c.dynamic and c.path is None and c.confidence.value == "low" for c in result)
    assert len(result) == 3


def test_external_urls_are_flagged(tmp_path):
    result = calls(tmp_path, {"a.js": "fetch('https://api.github.com/x');\nfetch('http://localhost:8000/api/y');\n"})
    assert [(c.path, c.external) for c in result] == [("/x", True), ("/api/y", False)]


def test_comments_and_string_text_are_never_calls(tmp_path):
    src = (
        "// fetch('/a')\n/* axios.get('/b') */\nconst s = \"fetch('/c')\";\n"
        "const t = `axios.get('/d') ${1}`;\nfetch('/real');\n"
    )
    assert [c.path for c in calls(tmp_path, {"a.js": src})] == ["/real"]


def test_typescript_generics_and_line_numbers(tmp_path):
    src = "\n\nconst r = await axios.post<User[]>('/users', body);\nconst s = await fetch('/x');\n"
    result = calls(tmp_path, {"a.ts": src})
    assert [(c.method, c.path, c.line) for c in result] == [("POST", "/users", 3), ("GET", "/x", 4)]


def test_tsx_jsx_vue_svelte_are_scanned(tmp_path):
    files = {f"f.{ext}": "fetch('/x');\n" for ext in ("tsx", "jsx", "vue", "svelte", "mjs")}
    assert len(calls(tmp_path, files)) == 5


def test_tests_declarations_and_generated_files_are_skipped(tmp_path):
    files = {
        "src/a.test.js": "fetch('/t');", "tests/b.js": "fetch('/u');", "types.d.ts": "fetch('/v');",
        "bundle.min.js": "fetch('/w');", "ok.js": "fetch('/ok');",
    }
    assert [c.path for c in calls(tmp_path, files)] == ["/ok"]


def test_base_url_discovery(tmp_path):
    src = (
        "const API_BASE_URL = 'http://localhost:5000/api';\nconst API_HOST = import.meta.env.VITE_HOST;\n"
        "const unrelated = '/x';\n"
    )
    make_repo(tmp_path, {"a.js": src})
    bases = {(b.source.split(" ")[0], b.kind, b.value) for b in scan(tmp_path).api.base_urls}
    assert bases == {("API_BASE_URL", "literal", "http://localhost:5000/api"), ("API_HOST", "env", None)}


@pytest.mark.parametrize(
    "source",
    ["fetch(", "fetch('/a'", "axios.get(", "fetch(`/a/${", "fetch(" * 300, "x = /fetch('a')/;", "}}}}", "\x00\x01 fetch('/a') \x02"],
)
def test_hostile_javascript_never_crashes(tmp_path, source):
    make_repo(tmp_path, {"a.js": source})
    scan(tmp_path)  # must not raise


def test_large_minified_style_file_completes(tmp_path):
    make_repo(tmp_path, {"a.js": "fetch('/a');" * 20000})
    assert len(scan(tmp_path, max_file_size_bytes=10_000_000).api.calls) == 20000


def test_binary_garbage_in_js_file_is_tolerated(tmp_path):
    make_repo(tmp_path, {"a.js": b"\xff\xfe\x00fetch('/a')\xff"})
    scan(tmp_path)
