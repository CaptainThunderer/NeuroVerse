import pytest

from helpers import make_repo, scan
from neuroverse.analyzers.manifests import (
    parse_package_json,
    parse_pyproject,
    parse_requirement,
    parse_requirements_txt,
)
from neuroverse.models import DependencyEcosystem as Eco
from neuroverse.models import DependencyScope as Scope


@pytest.mark.parametrize(
    "text,expected",
    [
        ("flask", ("flask", None)),
        ("Flask>=3.0", ("Flask", ">=3.0")),
        ("pkg[extra1,extra2]==1.2.3", ("pkg", "==1.2.3")),
        ("pkg ; python_version < '3.9'", ("pkg", None)),
        ("pkg (>=1,<2)", ("pkg", ">=1,<2")),
        ("pkg~=1.4", ("pkg", "~=1.4")),
        ("name @ https://example.com/x.whl", ("name", "@ https://example.com/x.whl")),
        ("git+https://github.com/o/r.git#egg=thing", ("thing", "@ git+https://github.com/o/r.git")),
    ],
)
def test_parse_requirement(text, expected):
    assert parse_requirement(text) == expected


@pytest.mark.parametrize("text", ["", "./local/path", "https://example.com/x", "!!!", "-e ."])
def test_parse_requirement_rejects_non_requirements(text):
    assert parse_requirement(text) is None


def test_parse_requirement_redacts_credentials():
    name, spec = parse_requirement("lib @ https://user:tok3n@host.example/lib.tgz")
    assert name == "lib"
    assert "tok3n" not in spec and "user" not in spec


def test_requirements_txt_details():
    warnings = []
    text = (
        "# comment\n\nflask>=3  # inline\n-r base.txt\n--index-url https://u:p@x/simple\n"
        "requests==2.0 --hash=sha256:abc\nlong>=1,\\\n  <2\nnot a req!\n"
    )
    decls = parse_requirements_txt(text, "requirements.txt", warnings)
    assert [(d.name, d.version_spec, d.line) for d in decls] == [
        ("flask", ">=3", 3),
        ("requests", "==2.0", 6),
        ("long", ">=1, <2", 7),
    ]
    assert [w.code for w in warnings] == ["unparsed-requirement"]


def test_requirements_scope_from_filename():
    runtime = parse_requirements_txt("a\n", "requirements.txt", [])
    dev = parse_requirements_txt("a\n", "requirements-dev.txt", [])
    assert runtime[0].scope is Scope.RUNTIME and dev[0].scope is Scope.DEV


def test_names_are_normalized():
    (decl,) = parse_requirements_txt("Flask_CORS\n", "requirements.txt", [])
    assert decl.normalized_name == "flask-cors"


def test_pyproject_pep621_pep735_and_build():
    toml = """
[build-system]
requires = ["hatchling"]
[project]
name = "x"
dependencies = ["httpx>=0.27", "Pydantic>=2"]
[project.optional-dependencies]
cli = ["typer"]
[dependency-groups]
dev = ["pytest", {include-group = "lint"}]
lint = ["ruff"]
"""
    got = {(d.name, d.scope, d.group) for d in parse_pyproject(toml, "pyproject.toml")}
    assert got == {
        ("hatchling", Scope.BUILD, None),
        ("httpx", Scope.RUNTIME, None),
        ("Pydantic", Scope.RUNTIME, None),
        ("typer", Scope.OPTIONAL, "cli"),
        ("pytest", Scope.DEV, "dev"),
        ("ruff", Scope.DEV, "lint"),
    }


def test_pyproject_poetry():
    toml = """
[tool.poetry.dependencies]
python = "^3.11"
requests = "^2.31"
httpx = { version = "^0.27", extras = ["http2"] }
[tool.poetry.group.test.dependencies]
pytest = "^8"
"""
    got = {(d.name, d.version_spec, d.scope) for d in parse_pyproject(toml, "pyproject.toml")}
    assert got == {
        ("requests", "^2.31", Scope.RUNTIME),
        ("httpx", "^0.27", Scope.RUNTIME),
        ("pytest", "^8", Scope.DEV),
    }


def test_package_json_scopes():
    text = '{"dependencies":{"react":"^18"},"devDependencies":{"vite":"^5"},"peerDependencies":{"@x/y":"*"}}'
    got = {(d.name, d.scope, d.ecosystem) for d in parse_package_json(text, "package.json")}
    assert got == {
        ("react", Scope.RUNTIME, Eco.NPM),
        ("vite", Scope.DEV, Eco.NPM),
        ("@x/y", Scope.PEER, Eco.NPM),
    }


def test_package_json_non_object_is_an_error():
    with pytest.raises(ValueError):
        parse_package_json("[1, 2]", "package.json")


def test_invalid_manifests_become_warnings_not_crashes(tmp_path):
    make_repo(
        tmp_path,
        {
            "pyproject.toml": "this is [not toml",
            "package.json": "{broken",
            "sub/package.json": "[]",
            "requirements.txt": "flask\n",
        },
    )
    result = scan(tmp_path)
    assert sorted(w.path for w in result.warnings if w.code == "manifest-parse-error") == [
        "package.json", "pyproject.toml", "sub/package.json"
    ]  # fmt: skip
    assert [d.name for d in result.dependencies] == ["flask"]


def test_unsupported_manifests_are_reported(tmp_path):
    make_repo(tmp_path, {"build.gradle": "plugins { id 'java' }\n", "setup.py": ""})
    codes = {(w.code, w.path) for w in scan(tmp_path).warnings}
    assert ("unsupported-manifest", "build.gradle") in codes
    assert ("unsupported-manifest", "setup.py") in codes


def test_manifest_with_bom_and_crlf(tmp_path):
    make_repo(tmp_path, {"requirements.txt": b"\xef\xbb\xbfflask>=3\r\nrequests\r\n"})
    assert [d.name for d in scan(tmp_path).dependencies] == ["flask", "requests"]


def test_credentials_in_manifests_never_reach_the_result(tmp_path):
    make_repo(tmp_path, {"requirements.txt": "lib @ https://bob:hunter2@host/lib.tgz\n"})
    result = scan(tmp_path)
    assert "hunter2" not in result.model_dump_json()
