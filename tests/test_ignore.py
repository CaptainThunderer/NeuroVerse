import pytest

from helpers import make_repo, paths, scan
from neuroverse.scanner.ignore import IgnoreRules


@pytest.mark.parametrize(
    "name",
    [".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist",
     ".mypy_cache", ".pytest_cache", "pkg.egg-info", "site-packages"],
)  # fmt: skip
def test_builtin_directories_are_ignored(name):
    assert IgnoreRules.builtin_ignored(name, is_dir=True)


@pytest.mark.parametrize("name", ["src", "app", "docs", "tests", "env", "builds"])
def test_normal_directories_are_not_builtin_ignored(name):
    assert not IgnoreRules.builtin_ignored(name, is_dir=True)


def test_builtin_directories_pruned_in_scan(tmp_path):
    make_repo(
        tmp_path,
        {
            "app.py": "x = 1\n",
            "node_modules/lib/index.js": "1",
            ".git/config": "[core]",
            "__pycache__/app.cpython-312.pyc": "bytecode",
            "build/out.js": "1",
            "app.pyc": "bytecode",
        },
    )
    result = scan(tmp_path)
    assert paths(result) == ["app.py"]
    assert result.stats.ignored_entries >= 4


def test_virtualenv_detected_by_pyvenv_cfg_whatever_its_name(tmp_path):
    make_repo(
        tmp_path,
        {"main.py": "", "myenv/pyvenv.cfg": "home = /usr", "myenv/lib/x.py": "", "env/real.py": ""},
    )
    assert paths(scan(tmp_path)) == ["env/real.py", "main.py"]


def test_gitignore_basic_patterns(tmp_path):
    make_repo(
        tmp_path,
        {
            ".gitignore": "*.log\nsecrets/\n/root_only.txt\n",
            "keep.py": "",
            "debug.log": "",
            "secrets/key.txt": "",
            "root_only.txt": "",
            "sub/root_only.txt": "",
            "sub/trace.log": "",
        },
    )
    assert paths(scan(tmp_path)) == [".gitignore", "keep.py", "sub/root_only.txt"]


def test_gitignore_negation(tmp_path):
    make_repo(tmp_path, {".gitignore": "*.log\n!keep.log\n", "a.log": "", "keep.log": ""})
    assert paths(scan(tmp_path)) == [".gitignore", "keep.log"]


def test_nested_gitignore_applies_only_below_its_directory(tmp_path):
    make_repo(
        tmp_path,
        {
            "pkg/.gitignore": "generated.py\n",
            "pkg/generated.py": "",
            "pkg/real.py": "",
            "generated.py": "",
            "other/generated.py": "",
        },
    )
    assert paths(scan(tmp_path)) == [
        "generated.py", "other/generated.py", "pkg/.gitignore", "pkg/real.py"
    ]  # fmt: skip


def test_deeper_gitignore_can_reinclude(tmp_path):
    make_repo(
        tmp_path,
        {".gitignore": "*.txt\n", "sub/.gitignore": "!allowed.txt\n",
         "a.txt": "", "sub/allowed.txt": "", "sub/denied.txt": ""},
    )  # fmt: skip
    assert paths(scan(tmp_path)) == [".gitignore", "sub/.gitignore", "sub/allowed.txt"]


def test_gitignore_can_be_disabled(tmp_path):
    make_repo(tmp_path, {".gitignore": "*.log\n", "a.log": ""})
    assert "a.log" in paths(scan(tmp_path, respect_gitignore=False))


def test_gitignore_cannot_reinclude_builtin_excludes(tmp_path):
    make_repo(tmp_path, {".gitignore": "!node_modules/\n", "node_modules/x.js": ""})
    assert paths(scan(tmp_path)) == [".gitignore"]


def test_extra_excludes(tmp_path):
    make_repo(tmp_path, {"a.py": "", "gen/b.py": "", "c.md": ""})
    assert paths(scan(tmp_path, extra_excludes=["gen/", "*.md"])) == ["a.py"]


def test_oversized_gitignore_is_reported_not_fatal(tmp_path):
    make_repo(tmp_path, {".gitignore": "x\n" * 600_000, "a.py": ""})
    result = scan(tmp_path)
    assert "a.py" in paths(result)
    assert any(w.code == "gitignore-unreadable" for w in result.warnings)
