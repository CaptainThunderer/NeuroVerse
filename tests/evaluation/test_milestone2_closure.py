"""End-to-end closure tests for pdm/pnpm/yarn lockfiles, reconciliation, and CLI."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from typer.testing import CliRunner

from neuroverse import Project
from neuroverse.analyzers.lockfiles import (
    parse_pnpm_lock_yaml,
    parse_python_toml_lock,
    parse_yarn_lock,
)
from neuroverse.cli.app import app

runner = CliRunner()


def test_pdm_pnpm_yarn_lockfile_parsers() -> None:
    pdm = parse_python_toml_lock('[[package]]\nname = "httpx"\nversion = "0.27.0"\n', "pdm.lock")
    assert [(p.name, p.version) for p in pdm.packages] == [("httpx", "0.27.0")]

    pnpm = parse_pnpm_lock_yaml(
        "lockfileVersion: '9.0'\n\npackages:\n  lodash@4.17.21:\n    resolution: {}\n"
        "  '@types/node@20.11.0':\n    resolution: {}\n",
        "pnpm-lock.yaml",
    )
    assert {(p.name, p.version) for p in pnpm.packages} == {
        ("lodash", "4.17.21"),
        ("@types/node", "20.11.0"),
    }

    yarn_classic = parse_yarn_lock(
        'lodash@^4.17.0:\n  version "4.17.21"\n  resolved "https://registry.yarnpkg.com/..."\n',
        "yarn.lock",
    )
    assert [(p.name, p.version) for p in yarn_classic.packages] == [("lodash", "4.17.21")]

    yarn_berry = parse_yarn_lock(
        '__metadata:\n  version: 6\n\n"react@npm:^18.2.0":\n  version: 18.2.0\n',
        "yarn.lock",
    )
    assert [(p.name, p.version) for p in yarn_berry.packages] == [("react", "18.2.0")]


def test_deps_reconciliation_conflict_and_cli_workflows(tmp_path: Path) -> None:
    (tmp_path / "requirements.txt").write_text(
        "requests==1.0.0\nflask>=3.0\nmissing-pkg>=0.1\n",
        encoding="utf-8",
    )
    (tmp_path / "poetry.lock").write_text(
        '[[package]]\nname = "requests"\nversion = "2.31.0"\n\n'
        '[[package]]\nname = "flask"\nversion = "3.0.3"\n\n'
        '[[package]]\nname = "urllib3"\nversion = "2.2.1"\n',
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "import requests\ndef run():\n    return 1\n", encoding="utf-8"
    )

    # Reconciled Python API
    items = Project(tmp_path).dependencies_reconciled()
    by_name = {i.name: (i.relationship, i.status, i.locked_version) for i in items}  # type: ignore[attr-defined]
    assert by_name["requests"] == ("direct", "conflict", "2.31.0")
    assert by_name["flask"] == ("direct", "locked", "3.0.3")
    assert by_name["missing-pkg"] == ("direct", "declared_only", None)
    assert by_name["urllib3"] == ("transitive", "transitive", "2.2.1")

    # CLI: neuroverse deps --json
    r_deps = runner.invoke(app, ["deps", str(tmp_path), "--json"])
    assert r_deps.exit_code == 0, r_deps.output
    data = json.loads(r_deps.output)
    assert len(data["dependencies"]) == 4

    # CLI: neuroverse diff-impact --json on a real temp git repo
    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "app.py"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)
    (tmp_path / "app.py").write_text(
        "import requests\ndef run():\n    return 2\n", encoding="utf-8"
    )

    r_diff = runner.invoke(app, ["diff-impact", str(tmp_path), "--json"])
    assert r_diff.exit_code == 0, r_diff.output
    ddata = json.loads(r_diff.output)
    assert len(ddata) == 1
    assert ddata[0]["target"] == "module:app.py"
