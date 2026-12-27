"""Controlled, explicitly authorized test execution."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

from neuroverse.errors import AuthorizationError, TestExecutionError
from neuroverse.models.testing import (
    FailureCategory,
    TestCaseResult,
    TestCaseStatus,
    TestFramework,
    TestRunResult,
)
from neuroverse.redaction import redact_secrets
from neuroverse.testing.isolation import (
    IsolationProvider,
    ensure_enforced_isolation,
    filter_sensitive_env,
)


def _classify_failure(message: str | None) -> FailureCategory:
    if not message:
        return FailureCategory.UNKNOWN
    lower = message.lower()
    if "assertionerror" in lower or "assert " in lower:
        return FailureCategory.ASSERTION
    if "importerror" in lower or "modulenotfounderror" in lower:
        return FailureCategory.IMPORT_ERROR
    if "syntaxerror" in lower or "indentationerror" in lower:
        return FailureCategory.SYNTAX_ERROR
    if "timeout" in lower or "timed out" in lower:
        return FailureCategory.TIMEOUT
    if "connectionerror" in lower or "econnrefused" in lower or "network" in lower:
        return FailureCategory.NETWORK_ERROR
    if "error" in lower or "exception" in lower:
        return FailureCategory.RUNTIME_ERROR
    return FailureCategory.UNKNOWN


def _find_python_executable(repo_root: Path) -> str:
    """Prefer the repository's own .venv if present, otherwise sys.executable."""
    candidates = [
        repo_root / ".venv" / "Scripts" / "python.exe",
        repo_root / ".venv" / "bin" / "python",
        repo_root / "venv" / "Scripts" / "python.exe",
        repo_root / "venv" / "bin" / "python",
    ]
    for cand in candidates:
        if cand.is_file() and not cand.is_symlink():
            return str(cand)
    return sys.executable


def _parse_junit_xml(xml_path: Path) -> list[TestCaseResult]:
    cases: list[TestCaseResult] = []
    if not xml_path.is_file():
        return cases
    tree = ET.parse(xml_path)
    root = tree.getroot()
    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "unknown")
        full_name = f"{classname}::{name}" if classname else name
        duration = float(tc.attrib.get("time", "0") or 0.0)
        file_attr = tc.attrib.get("file")
        if file_attr:
            file_attr = file_attr.replace("\\", "/")
        line_attr = tc.attrib.get("line")
        line = int(line_attr) if line_attr and line_attr.isdigit() and int(line_attr) >= 1 else None

        failure_el = tc.find("failure")
        error_el = tc.find("error")
        skipped_el = tc.find("skipped")

        msg: str | None
        if failure_el is not None:
            status = TestCaseStatus.FAILED
            msg = redact_secrets(
                (failure_el.attrib.get("message") or "") + "\n" + (failure_el.text or "")
            ).strip()
            fcat = _classify_failure(msg)
        elif error_el is not None:
            status = TestCaseStatus.ERROR
            msg = redact_secrets(
                (error_el.attrib.get("message") or "") + "\n" + (error_el.text or "")
            ).strip()
            fcat = _classify_failure(msg)
        elif skipped_el is not None:
            status = TestCaseStatus.SKIPPED
            msg = redact_secrets(skipped_el.attrib.get("message") or "") or None
            fcat = None
        else:
            status = TestCaseStatus.PASSED
            msg = None
            fcat = None

        cases.append(
            TestCaseResult(
                id=f"test:{full_name}",
                name=full_name,
                file_path=file_attr,
                line=line,
                status=status,
                duration_seconds=round(duration, 4),
                failure_message=msg[:2000] if msg else None,
                failure_category=fcat,
                node_id=f"file:{file_attr}" if file_attr else None,
            )
        )
    return cases


def run_tests(
    repo_root: Path,
    *,
    authorized: bool = False,
    framework: TestFramework = TestFramework.PYTEST,
    target: str | None = None,
    timeout_seconds: int = 120,
    require_isolation: bool = True,
    isolation_provider: IsolationProvider | None = None,
) -> TestRunResult:
    """Execute tests in a controlled subprocess. Requires ``authorized=True``.

    When ``require_isolation=True``, fails closed with :class:`IsolationUnavailableError`
    if no provider enforces both network and filesystem isolation boundaries.
    """
    if not authorized:
        raise AuthorizationError(
            "Test execution requires explicit user authorization (authorized=True)."
        )
    if require_isolation:
        ensure_enforced_isolation(isolation_provider)

    run_id = uuid.uuid4().hex[:12]
    started_at = datetime.now(UTC)
    t0 = time.perf_counter()

    env = filter_sensitive_env(dict(os.environ))
    env["PYTHONDONTWRITEBYTECODE"] = "1"

    if framework in (TestFramework.PYTEST, TestFramework.UNITTEST):
        py_exe = _find_python_executable(repo_root)
        with tempfile.TemporaryDirectory(prefix="nv_junit_") as tmpdir:
            junit_path = Path(tmpdir) / "junit.xml"
            cmd = [py_exe, "-m", "pytest", f"--junitxml={junit_path}", "-q"]
            if target:
                cmd.append(target)
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=str(repo_root),
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                )
            except subprocess.TimeoutExpired as exc:
                raise TestExecutionError(
                    f"Test execution timed out after {timeout_seconds}s."
                ) from exc
            except OSError as exc:
                raise TestExecutionError(f"Failed to start test runner: {exc}") from exc

            cases = _parse_junit_xml(junit_path)
            raw_out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
            excerpt = redact_secrets(raw_out)[-4000:]
            cmd_str = " ".join(cmd)
            exit_code = proc.returncode
    elif framework is TestFramework.PLAYWRIGHT:
        cmd = ["npx", "playwright", "test", "--reporter=json"]
        if target:
            cmd.append(target)
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(repo_root),
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                shell=(os.name == "nt"),
            )
        except subprocess.TimeoutExpired as exc:
            raise TestExecutionError(
                f"Playwright execution timed out after {timeout_seconds}s."
            ) from exc
        except OSError as exc:
            raise TestExecutionError(f"Failed to start Playwright: {exc}") from exc
        cases = _parse_playwright_json(proc.stdout or "")
        excerpt = redact_secrets((proc.stdout or "") + "\n" + (proc.stderr or ""))[-4000:]
        cmd_str = " ".join(cmd)
        exit_code = proc.returncode
    else:
        raise TestExecutionError(f"Unsupported test runner framework: {framework.value}")

    duration = round(time.perf_counter() - t0, 4)
    passed = sum(1 for c in cases if c.status is TestCaseStatus.PASSED)
    failed = sum(1 for c in cases if c.status is TestCaseStatus.FAILED)
    skipped = sum(1 for c in cases if c.status is TestCaseStatus.SKIPPED)
    errors = sum(1 for c in cases if c.status is TestCaseStatus.ERROR)

    return TestRunResult(
        run_id=run_id,
        framework=framework,
        started_at=started_at,
        duration_seconds=duration,
        authorized=True,
        exit_code=exit_code,
        total=len(cases),
        passed=passed,
        failed=failed,
        skipped=skipped,
        errors=errors,
        cases=cases,
        command=cmd_str,
        output_excerpt=excerpt,
    )


def _parse_playwright_json(raw: str) -> list[TestCaseResult]:
    cases: list[TestCaseResult] = []
    try:
        data = json.loads(raw)
    except ValueError:
        return cases
    for suite in data.get("suites", []):
        for spec in suite.get("specs", []):
            title = spec.get("title", "unnamed")
            file_path = spec.get("file")
            for test in spec.get("tests", []):
                results = test.get("results", [])
                last = results[-1] if results else {}
                st = last.get("status", "skipped")
                status = {
                    "passed": TestCaseStatus.PASSED,
                    "failed": TestCaseStatus.FAILED,
                    "timedOut": TestCaseStatus.ERROR,
                    "skipped": TestCaseStatus.SKIPPED,
                }.get(st, TestCaseStatus.ERROR)
                err_msg = None
                if last.get("error"):
                    err_msg = redact_secrets(str(last["error"].get("message", "")))[:2000]
                cases.append(
                    TestCaseResult(
                        id=f"playwright:{file_path or ''}:{title}",
                        name=title,
                        file_path=file_path,
                        status=status,
                        duration_seconds=round(float(last.get("duration", 0)) / 1000.0, 4),
                        failure_message=err_msg,
                        failure_category=_classify_failure(err_msg) if err_msg else None,
                        node_id=f"file:{file_path}" if file_path else None,
                    )
                )
    return cases
