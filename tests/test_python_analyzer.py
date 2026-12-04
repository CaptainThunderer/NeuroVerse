import pytest

from helpers import make_repo, scan
from neuroverse.analyzers.python_imports import module_names
from neuroverse.models import ImportResolution, ParseStatus

R = ImportResolution


def module(result, path):
    return next(m for m in result.modules if m.path == path)


def imports(result, path):
    return {(i.statement(), i.resolution) for i in module(result, path).imports}


def test_module_names_flat_and_src_layout():
    assert module_names("app.py", set())[0] == "app"
    assert module_names("pkg/mod.py", {"pkg"}) == ("pkg.mod", ["pkg.mod"], False)
    primary, aliases, is_pkg = module_names("src/pkg/__init__.py", {"src/pkg"})
    assert (primary, is_pkg) == ("pkg", True)
    assert "src.pkg" in aliases


def test_namespace_directory_gets_repo_root_and_local_aliases():
    primary, aliases, _ = module_names("app/main.py", set())
    assert primary == "app.main"
    assert "main" in aliases


def test_classification_of_import_kinds(tmp_path):
    make_repo(
        tmp_path,
        {
            "pkg/__init__.py": "",
            "pkg/a.py": (
                "import os\nimport requests\nfrom pkg import b\nfrom . import c\n"
                "from .c import thing\nimport pkg.b\nfrom __future__ import annotations\n"
            ),
            "pkg/b.py": "",
            "pkg/c.py": "thing = 1\n",
        },
    )
    result = scan(tmp_path)
    got = imports(result, "pkg/a.py")
    assert ("import os", R.STDLIB) in got
    assert ("import requests", R.EXTERNAL) in got
    assert ("from pkg import b", R.INTERNAL) in got
    assert ("from . import c", R.INTERNAL) in got
    assert ("from .c import thing", R.INTERNAL) in got
    assert ("import pkg.b", R.INTERNAL) in got
    targets = {i.target_path for i in module(result, "pkg/a.py").imports if i.target_path}
    assert targets == {"pkg/b.py", "pkg/c.py"}


def test_from_package_import_attribute_resolves_to_package(tmp_path):
    make_repo(tmp_path, {"pkg/__init__.py": "VALUE = 1\n", "main.py": "from pkg import VALUE\n"})
    result = scan(tmp_path)
    (imp,) = module(result, "main.py").imports
    assert imp.resolution is R.INTERNAL and imp.target_path == "pkg/__init__.py"


def test_unresolved_relative_and_internal_imports(tmp_path):
    make_repo(
        tmp_path,
        {"pkg/__init__.py": "", "pkg/a.py": "from .ghost import x\nfrom ... import y\nimport pkg.nope\n"},
    )
    result = scan(tmp_path)
    got = module(result, "pkg/a.py").imports
    assert got[0].resolution is R.UNRESOLVED
    assert got[1].resolution is R.UNRESOLVED  # relative import beyond repository root
    # `import pkg.nope` still resolves to the pkg package (longest existing prefix)
    assert got[2].resolution is R.INTERNAL and got[2].target_path == "pkg/__init__.py"


def test_ambiguous_aliases_are_not_guessed(tmp_path):
    make_repo(
        tmp_path,
        {"one/util.py": "", "two/util.py": "", "main.py": "import util\n"},
    )
    (imp,) = module(scan(tmp_path), "main.py").imports
    assert imp.resolution is R.AMBIGUOUS and imp.target_path is None


def test_non_primary_alias_resolution_has_medium_confidence(tmp_path):
    make_repo(tmp_path, {"scripts/helper.py": "", "scripts/run.py": "import helper\n"})
    (imp,) = module(scan(tmp_path), "scripts/run.py").imports
    assert imp.resolution is R.INTERNAL
    assert imp.confidence.value == "medium"


def test_imports_inside_functions_and_conditionals_are_found(tmp_path):
    make_repo(
        tmp_path,
        {"a.py": "def f():\n    import json\n\ntry:\n    import yaml\nexcept ImportError:\n    yaml = None\n"},
    )
    assert imports(scan(tmp_path), "a.py") == {
        ("import json", R.STDLIB),
        ("import yaml", R.EXTERNAL),
    }


def test_star_import_and_aliases(tmp_path):
    make_repo(tmp_path, {"m.py": "from os.path import *\nimport numpy as np\n"})
    got = imports(scan(tmp_path), "m.py")
    assert ("from os.path import *", R.STDLIB) in got
    assert ("import numpy", R.EXTERNAL) in got


def test_syntax_error_is_recorded_not_raised(tmp_path):
    make_repo(tmp_path, {"bad.py": "def f(:\n", "good.py": "import os\n"})
    result = scan(tmp_path)
    bad = module(result, "bad.py")
    assert bad.parse_status is ParseStatus.FAILED
    assert "SyntaxError" in (bad.parse_error or "")
    assert module(result, "good.py").parse_status is ParseStatus.PARSED
    assert result.stats.python_parse_failures == 1
    assert any(w.code == "python-parse-error" and w.path == "bad.py" for w in result.warnings)


@pytest.mark.parametrize(
    "content",
    [b"x = 1\x00\n", b"\xff\xfe\x00bad encoding", "(" * 3000 + ")" * 3000, "\\d = '\\d'\n", "", "\n\n"],
)
def test_hostile_python_sources_never_crash_the_scan(tmp_path, content):
    make_repo(tmp_path, {"weird.py": content, "ok.py": "import os\n"})
    result = scan(tmp_path)
    assert {m.path for m in result.modules} == {"weird.py", "ok.py"}


def test_entry_points_are_detected_from_evidence(tmp_path):
    make_repo(
        tmp_path,
        {
            "cli.py": "def main(): ...\nif __name__ == '__main__':\n    main()\n",
            "pkg/__main__.py": "print(1)\n",
            "lib.py": "x = 1\n",
            "mention.py": "name = '__main__'\n",
        },
    )
    result = scan(tmp_path)
    flags = {m.path: m.is_entry_point for m in result.modules}
    assert flags == {"cli.py": True, "pkg/__main__.py": True, "lib.py": False, "mention.py": False}


def test_pyi_stubs_and_oversized_python_files_are_not_parsed(tmp_path):
    make_repo(tmp_path, {"s.pyi": "x: int\n", "big.py": "x = 1\n" * 10, "a.py": ""})
    result = scan(tmp_path, max_file_size_bytes=20)
    assert {m.path for m in result.modules} == {"a.py"}
    assert any(w.code == "file-too-large" for w in result.warnings)


def test_scanned_code_is_never_executed_or_imported(tmp_path):
    marker = tmp_path / "EXECUTED"
    payload = f"open({str(marker)!r}, 'w').write('x')\n"
    make_repo(
        tmp_path / "repo",
        {"setup.py": payload, "conftest.py": payload, "pkg/__init__.py": payload, "run.py": payload},
    )
    scan(tmp_path / "repo")
    assert not marker.exists()
