"""Test regression detection and test-derived diagnostic findings."""

from __future__ import annotations

import hashlib

from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.findings import Finding, FindingKind, Severity
from neuroverse.models.testing import (
    RegressionKind,
    TestCaseStatus,
    TestRegression,
    TestRunResult,
)


def _stable_id(prefix: str, key: str) -> str:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{digest}"


def compare_test_runs(
    current: TestRunResult,
    baseline: TestRunResult | None,
) -> list[TestRegression]:
    """Compare ``current`` test results against ``baseline`` to detect regressions."""
    if baseline is None:
        return []

    prev_by_id = {c.id: c for c in baseline.cases}
    regressions: list[TestRegression] = []

    for case in current.cases:
        prev = prev_by_id.get(case.id)
        if prev is None:
            continue
        prev_bad = prev.status in (TestCaseStatus.FAILED, TestCaseStatus.ERROR)
        curr_bad = case.status in (TestCaseStatus.FAILED, TestCaseStatus.ERROR)

        kind: RegressionKind | None = None
        if not prev_bad and curr_bad:
            kind = RegressionKind.NEW_FAILURE
        elif prev_bad and case.status is TestCaseStatus.PASSED:
            kind = RegressionKind.FIXED
        elif prev_bad and curr_bad:
            kind = RegressionKind.STILL_FAILING
        elif prev.status is TestCaseStatus.SKIPPED and case.status is TestCaseStatus.PASSED:
            kind = RegressionKind.NEW_PASS
        elif prev.status is TestCaseStatus.PASSED and case.status is TestCaseStatus.SKIPPED:
            kind = RegressionKind.NEW_SKIP

        if kind is not None:
            regressions.append(
                TestRegression(
                    test_id=case.id,
                    test_name=case.name,
                    file_path=case.file_path,
                    kind=kind,
                    previous_status=prev.status,
                    current_status=case.status,
                    failure_category=case.failure_category,
                    message=case.failure_message or "",
                )
            )
    return regressions


def build_test_findings(
    run: TestRunResult,
    regressions: list[TestRegression],
) -> list[Finding]:
    """Produce evidence-backed :class:`Finding` objects for test failures and regressions."""
    findings: list[Finding] = []
    reg_by_id = {r.test_id: r for r in regressions}

    for case in run.cases:
        if case.status not in (TestCaseStatus.FAILED, TestCaseStatus.ERROR):
            continue
        reg = reg_by_id.get(case.id)
        is_regression = reg is not None and reg.kind is RegressionKind.NEW_FAILURE
        kind = FindingKind.TEST_REGRESSION if is_regression else FindingKind.TEST_FAILURE
        title = (
            f"Regression: {case.name}"
            if is_regression
            else f"Test {case.status.value}: {case.name}"
        )
        msg = case.failure_message or f"Test {case.name} exited with status {case.status.value}."
        findings.append(
            Finding(
                id=_stable_id(kind.value, case.id),
                kind=kind,
                severity=Severity.ERROR,
                title=title,
                message=msg[:500],
                confidence=Confidence.HIGH,
                node_ids=[case.node_id] if case.node_id else [],
                evidence=[
                    Evidence(
                        analyzer=f"test-runner:{run.framework.value}",
                        kind=EvidenceKind.TEST_EXECUTION,
                        path=case.file_path,
                        line=case.line,
                        detail=f"run {run.run_id}: {case.status.value}",
                        confidence=Confidence.HIGH,
                    )
                ],
            )
        )
    return findings
