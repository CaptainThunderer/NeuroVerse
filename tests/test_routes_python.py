from helpers import make_repo, scan


def routes(result):
    return {(r.framework, r.method, r.normalized_path) for r in result.api.routes}


def test_flask_basic_decorators_and_methods(tmp_path):
    make_repo(
        tmp_path,
        {
            "app.py": (
                "from flask import Flask\napp = Flask(__name__)\n"
                "@app.route('/a')\ndef a(): ...\n"
                "@app.route('/b', methods=['POST', 'put'])\ndef b(): ...\n"
                "@app.get('/c/<int:n>')\ndef c(n): ...\n"
                "@app.delete('/d')\nasync def d(): ...\n"
            )
        },
    )
    assert routes(scan(tmp_path)) == {
        ("flask", "GET", "/a"), ("flask", "POST", "/b"), ("flask", "PUT", "/b"),
        ("flask", "GET", "/c/{}"), ("flask", "DELETE", "/d"),
    }  # fmt: skip


def test_flask_blueprint_prefixes_compose_across_files(tmp_path):
    make_repo(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/bp.py": (
                "from flask import Blueprint\n"
                "bp = Blueprint('x', __name__, url_prefix='/inner')\n"
                "@bp.get('/ping')\ndef ping(): ...\n"
            ),
            "pkg/app.py": (
                "from flask import Flask\nfrom pkg.bp import bp\n"
                "def make():\n    app = Flask(__name__)\n"
                "    app.register_blueprint(bp, url_prefix='/outer')\n    return app\n"
            ),
        },
    )
    (r,) = scan(tmp_path).api.routes
    assert r.normalized_path == "/outer/inner/ping" and r.confidence.value == "high"
    assert r.note is None


def test_blueprint_registered_via_module_attribute(tmp_path):
    make_repo(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/views.py": "from flask import Blueprint\nbp = Blueprint('v', __name__)\n@bp.get('/v')\ndef v(): ...\n",
            "pkg/app.py": (
                "from flask import Flask\nfrom pkg import views\napp = Flask(__name__)\n"
                "app.register_blueprint(views.bp, url_prefix='/api')\n"
            ),
        },
    )
    assert routes(scan(tmp_path)) == {("flask", "GET", "/api/v")}


def test_unregistered_blueprint_lowers_confidence_and_says_why(tmp_path):
    make_repo(
        tmp_path,
        {"bp.py": "from flask import Blueprint\nbp = Blueprint('x', __name__)\n@bp.get('/lonely')\ndef f(): ...\n"},
    )
    (r,) = scan(tmp_path).api.routes
    assert r.confidence.value == "medium" and "never registered" in (r.note or "")


def test_blueprint_registered_twice_yields_both_mounts(tmp_path):
    make_repo(
        tmp_path,
        {
            "app.py": (
                "from flask import Flask, Blueprint\napp = Flask(__name__)\nbp = Blueprint('b', __name__)\n"
                "@bp.get('/x')\ndef x(): ...\n"
                "app.register_blueprint(bp, url_prefix='/v1')\napp.register_blueprint(bp, url_prefix='/v2')\n"
            )
        },
    )
    assert routes(scan(tmp_path)) == {("flask", "GET", "/v1/x"), ("flask", "GET", "/v2/x")}


def test_dynamic_prefix_is_flagged_not_guessed(tmp_path):
    make_repo(
        tmp_path,
        {"a.py": "from flask import Flask, Blueprint\nimport os\napp = Flask(__name__)\nbp = Blueprint('b', __name__)\n@bp.get('/x')\ndef x(): ...\napp.register_blueprint(bp, url_prefix=os.environ['P'])\n"},
    )
    (r,) = scan(tmp_path).api.routes
    assert r.normalized_path == "/x" and r.confidence.value == "medium"
    assert "not a literal" in (r.note or "")


def test_non_literal_route_path_is_not_claimed(tmp_path):
    make_repo(tmp_path, {"a.py": "from flask import Flask\nP='/x'\napp = Flask(__name__)\n@app.route(P)\ndef f(): ...\n"})
    assert scan(tmp_path).api.routes == []


def test_non_literal_methods_become_any_with_note(tmp_path):
    make_repo(tmp_path, {"a.py": "from flask import Flask\nM=['GET']\napp = Flask(__name__)\n@app.route('/x', methods=M)\ndef f(): ...\n"})
    (r,) = scan(tmp_path).api.routes
    assert r.method == "ANY" and r.confidence.value == "medium"


def test_unknown_objects_with_route_like_decorators_are_ignored(tmp_path):
    make_repo(tmp_path, {"a.py": "import click\n@click.group.get('/x')\ndef f(): ...\n@cache.get('/y')\ndef g(): ...\n"})
    assert scan(tmp_path).api.routes == []


def test_fastapi_router_prefix_and_include_prefix(tmp_path):
    make_repo(
        tmp_path,
        {
            "main.py": (
                "from fastapi import FastAPI, APIRouter\napp = FastAPI()\nr = APIRouter(prefix='/items')\n"
                "@r.get('/{item_id}')\nasync def g(item_id): ...\n@r.post('/')\nasync def p(): ...\n"
                "app.include_router(r, prefix='/v2')\n@app.get('/ping')\ndef ping(): ...\n"
            )
        },
    )
    assert routes(scan(tmp_path)) == {
        ("fastapi", "GET", "/v2/items/{}"), ("fastapi", "POST", "/v2/items"), ("fastapi", "GET", "/ping"),
    }  # fmt: skip


def test_fastapi_nested_routers_and_api_route(tmp_path):
    make_repo(
        tmp_path,
        {
            "main.py": (
                "from fastapi import FastAPI, APIRouter\napp = FastAPI()\n"
                "outer = APIRouter(prefix='/o')\ninner = APIRouter(prefix='/i')\n"
                "@inner.api_route('/x', methods=['GET', 'POST'])\ndef x(): ...\n"
                "outer.include_router(inner)\napp.include_router(outer, prefix='/api')\n"
            )
        },
    )
    assert routes(scan(tmp_path)) == {("fastapi", "GET", "/api/o/i/x"), ("fastapi", "POST", "/api/o/i/x")}


def test_router_include_cycle_terminates(tmp_path):
    make_repo(
        tmp_path,
        {"a.py": "from fastapi import APIRouter\nr1 = APIRouter()\nr2 = APIRouter()\n@r1.get('/x')\ndef x(): ...\nr1.include_router(r2)\nr2.include_router(r1)\n"},
    )
    assert scan(tmp_path).api.routes  # no hang, no crash


def test_django_includes_compose_and_roots_are_detected(tmp_path):
    make_repo(
        tmp_path,
        {
            "proj/__init__.py": "",
            "proj/urls.py": (
                "from django.urls import path, include\nfrom . import views\n"
                "urlpatterns = [path('shop/', include('proj.shop.urls')), path('home/', views.home)]\n"
            ),
            "proj/views.py": "def home(r): ...\n",
            "proj/shop/__init__.py": "",
            "proj/shop/urls.py": (
                "from django.urls import path, re_path\nfrom . import views\n"
                "urlpatterns = [path('item/<int:pk>/', views.item), re_path(r'^search/(?P<q>\\w+)/$', views.s)]\n"
            ),
            "proj/shop/views.py": "def item(r, pk): ...\ndef s(r, q): ...\n",
        },
    )
    result = scan(tmp_path)
    assert routes(result) == {
        ("django", "ANY", "/home"), ("django", "ANY", "/shop/item/{}"), ("django", "ANY", "/shop/search/{}"),
    }  # fmt: skip
    by_path = {r.normalized_path: r for r in result.api.routes}
    assert by_path["/shop/item/{}"].confidence.value == "high"
    assert by_path["/shop/search/{}"].confidence.value == "medium"
    assert "regular expression" in by_path["/shop/search/{}"].note


def test_django_include_cycle_terminates(tmp_path):
    make_repo(
        tmp_path,
        {
            "a/__init__.py": "", "b/__init__.py": "",
            "a/urls.py": "from django.urls import path, include\nurlpatterns = [path('x/', include('b.urls')), path('y/', v)]\n",
            "b/urls.py": "from django.urls import path, include\nurlpatterns = [path('z/', include('a.urls'))]\n",
        },
    )
    assert scan(tmp_path).api.routes  # terminates


def test_syntax_error_files_do_not_break_route_discovery(tmp_path):
    make_repo(
        tmp_path,
        {"bad.py": "def (:\n", "ok.py": "from flask import Flask\napp = Flask(__name__)\n@app.get('/ok')\ndef f(): ...\n"},
    )
    assert routes(scan(tmp_path)) == {("flask", "GET", "/ok")}


def test_duplicate_route_ids_are_made_unique(tmp_path):
    make_repo(tmp_path, {"a.py": "from flask import Flask\napp = Flask(__name__)\n@app.get('/x')\ndef a(): ...\n@app.get('/x')\ndef b(): ...\n"})
    ids = [r.id for r in scan(tmp_path).api.routes]
    assert len(ids) == len(set(ids)) == 2


def test_disabling_python_imports_disables_route_discovery(tmp_path):
    make_repo(tmp_path, {"a.py": "from flask import Flask\napp = Flask(__name__)\n@app.get('/x')\ndef f(): ...\n"})
    assert scan(tmp_path, disabled_analyzers=["python-imports"]).api.routes == []
