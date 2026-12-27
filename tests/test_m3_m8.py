"""Comprehensive tests for M3-M8: symbols, testing/regression, M4 intelligence, AI, server, CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from neuroverse import AuthorizationError, Neuroverse
from neuroverse.analyzers.tree_sitter_js import extract_js_symbols
from neuroverse.cli.app import app
from neuroverse.models.testing import TestCaseStatus, TestFramework
from neuroverse.server.app import create_app
from neuroverse.storage.db import HistoryStore
from neuroverse.testing.regression import build_test_findings, compare_test_runs

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_python_and_js_symbol_extraction() -> None:
    proj = Neuroverse(EXAMPLES / "flask_react_app")
    res = proj.scan()
    py_symbols = [s for m in res.modules for s in m.symbols]
    assert len(py_symbols) > 0

    js_syms = extract_js_symbols(
        b"class ApiClient { fetchUsers() {} }\nexport function loadData() {}\nconst run = () => {};\n",
        "src/api.ts",
    )
    names = {s.name for s in js_syms}
    assert {"ApiClient", "fetchUsers", "loadData", "run"} <= names


def test_m3_test_discovery_auth_execution_and_regression(tmp_path: Path) -> None:
    # Create a tiny real Python project with a passing and a failing test
    (tmp_path / "pkg.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    test_file = tmp_path / "test_pkg.py"
    test_file.write_text(
        "from pkg import add\n\ndef test_ok():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )

    proj = Neuroverse(tmp_path)
    scan = proj.scan()
    assert any(s.path == "test_pkg.py" for s in scan.tests.discovered_suites)

    # Must refuse un-authorized test execution
    with pytest.raises(AuthorizationError):
        proj.run_tests(authorized=False)

    # Run authorized baseline (explicitly opting out of sandbox isolation for local test fixture)
    run1 = proj.run_tests(
        authorized=True,
        framework=TestFramework.PYTEST,
        save_as_baseline=True,
        require_isolation=False,
    )
    assert run1.total == 1
    assert run1.passed == 1
    assert run1.failed == 0

    # Introduce a regression
    test_file.write_text(
        "from pkg import add\n\ndef test_ok():\n    assert add(1, 2) == 99\n",
        encoding="utf-8",
    )
    run2 = proj.run_tests(authorized=True, framework=TestFramework.PYTEST, require_isolation=False)
    assert run2.failed == 1

    store = HistoryStore(tmp_path / ".neuroverse" / "history.db")
    baseline = store.get_baseline_test_run(str(proj.root))
    assert baseline is not None
    regs = compare_test_runs(run2, baseline)
    assert len(regs) == 1
    assert regs[0].kind.value == "new_failure"
    assert regs[0].current_status is TestCaseStatus.FAILED

    findings = build_test_findings(run2, regs)
    assert len(findings) == 1
    assert findings[0].kind.value == "test-regression"


def test_m4_circular_dependency_features_and_impact(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("import b\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("import a\n", encoding="utf-8")
    (tmp_path / "c.py").write_text("import a\n", encoding="utf-8")

    proj = Neuroverse(tmp_path)
    res = proj.scan()
    assert len(res.architecture.circular_dependencies) >= 1
    assert any(f.kind.value == "circular-dependency" for f in res.findings)
    assert len(res.architecture.features) >= 1

    impact = proj.impact("a.py")
    assert "module:c.py" in impact.direct_dependents or "module:b.py" in impact.direct_dependents


def test_core_library_has_no_ai_or_server_imports() -> None:
    import subprocess
    import sys

    code = (
        "import sys; from neuroverse import Neuroverse; "
        f"res = Neuroverse({str(EXAMPLES / 'api_fullstack')!r}).scan(); "
        "assert res.stats.files_total > 0; "
        "assert 'neuroverse.ai' not in sys.modules; "
        "assert 'fastapi' not in sys.modules; "
        "assert 'httpx' not in sys.modules; "
        "assert 'watchdog' not in sys.modules"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


def test_m7_fastapi_server_auth_scan_impact_tests_history_ws(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("def hello():\n    return 'hi'\n", encoding="utf-8")
    (tmp_path / "test_app.py").write_text(
        "from app import hello\ndef test_hello():\n    assert hello() == 'hi'\n",
        encoding="utf-8",
    )

    token = "test-session-token-123"
    fastapi_app = create_app(session_token=token, initial_repo=str(tmp_path))
    client = TestClient(fastapi_app)

    # Unauthenticated request must fail
    assert client.post("/api/scan", json={"path": str(tmp_path)}).status_code == 401

    headers = {"X-Neuroverse-Token": token}
    r_scan = client.post("/api/scan", json={"path": str(tmp_path)}, headers=headers)
    assert r_scan.status_code == 200
    assert r_scan.json()["result"]["repository"]["name"] == tmp_path.name

    r_impact = client.post("/api/impact", json={"target": "app.py"}, headers=headers)
    assert r_impact.status_code == 200

    # Unauthorized test run must be 403
    assert (
        client.post("/api/tests/run", json={"authorized": False}, headers=headers).status_code
        == 403
    )

    # Authorized test run fails closed (503) when no enforced isolation provider is available
    r_test = client.post("/api/tests/run", json={"authorized": True}, headers=headers)
    assert r_test.status_code == 503
    assert "isolation" in r_test.json()["detail"].lower()

    r_hist = client.get("/api/history", headers=headers)
    assert r_hist.status_code == 200
    assert len(r_hist.json()["snapshots"]) >= 1

    r_rep = client.post("/api/report", headers=headers)
    assert r_rep.status_code == 200
    assert "# NEUROVERSE Diagnostic Report" in r_rep.text

    # WebSocket token check
    with client.websocket_connect(f"/ws?token={token}") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "connected"


def test_m8_cli_diagnose_report_and_version() -> None:
    runner = CliRunner()
    res_ver = runner.invoke(app, ["version"])
    assert res_ver.exit_code == 0
    assert "neuroverse" in res_ver.stdout

    res_diag = runner.invoke(app, ["diagnose", str(EXAMPLES / "api_fullstack"), "--json"])
    assert res_diag.exit_code == 0
    assert "findings" in res_diag.stdout

    res_rep = runner.invoke(app, ["report", str(EXAMPLES / "flask_react_app")])
    assert res_rep.exit_code == 0
    assert "# NEUROVERSE Diagnostic Report" in res_rep.stdout
