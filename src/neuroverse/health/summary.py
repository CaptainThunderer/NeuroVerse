"""Transparent health model.

Static analysis can reveal problems but cannot prove anything works. Dimensions without an
analyzer are ``not_tested``; the API dimension is ``warning`` when findings exist and
otherwise ``unknown``. The aggregation rule below makes it impossible for unknown or
untested components to be reported as healthy.
"""

from __future__ import annotations

from collections.abc import Iterable

from neuroverse.models.common import HealthStatus
from neuroverse.models.findings import Finding, Severity
from neuroverse.models.health import HealthDimension, HealthSummary

_DIMENSIONS = (
    "test_reliability",
    "api_integrity",
    "feature_integrity",
    "dependency_health",
    "static_code_quality",
    "integration_reliability",
    "runtime_stability",
)


def aggregate_status(statuses: Iterable[HealthStatus]) -> HealthStatus:
    """Combine statuses conservatively.

    ``failed`` beats ``warning``. ``healthy`` is returned only if *every* input is
    healthy; any ``unknown`` or ``not_tested`` input (or no input) yields ``unknown``.
    """
    items = list(statuses)
    if not items:
        return HealthStatus.UNKNOWN
    if HealthStatus.FAILED in items:
        return HealthStatus.FAILED
    if HealthStatus.WARNING in items:
        return HealthStatus.WARNING
    if all(s is HealthStatus.HEALTHY for s in items):
        return HealthStatus.HEALTHY
    return HealthStatus.UNKNOWN


def compute_health(
    findings: Iterable[Finding] = (),
    *,
    api_analyzed: bool = False,
    dependency_analyzed: bool = False,
    tests_passed: int | None = None,
    tests_failed: int | None = None,
    tests_total: int | None = None,
) -> HealthSummary:
    """Compute health from evidence.

    Static analysis can reveal problems (``warning``) but cannot prove that anything works,
    so without runtime/test evidence the best possible status is ``unknown``, never
    ``healthy``.
    """
    items = list(findings)
    errors = [f for f in items if f.severity is Severity.ERROR]
    warnings = [f for f in items if f.severity is Severity.WARNING]
    api_warnings = [
        f
        for f in warnings
        if f.kind.value
        in ("unmatched-api-call", "unreferenced-route", "method-mismatch", "dynamic-endpoint")
    ]
    dep_warnings = [
        f
        for f in warnings
        if f.kind.value in ("circular-dependency", "unresolved-import", "missing-dependency")
    ]

    dimensions: list[HealthDimension] = []
    for name in _DIMENSIONS:
        if name == "test_reliability" and tests_total is not None:
            if tests_total == 0:
                status = HealthStatus.UNKNOWN
                why = "Test runner executed but 0 test cases were collected."
            elif (tests_failed or 0) > 0:
                status = HealthStatus.FAILED
                why = f"{tests_failed} of {tests_total} test(s) failed or errored."
            else:
                status = HealthStatus.HEALTHY
                why = f"All {tests_passed} of {tests_total} executed test(s) passed."
        elif name == "api_integrity" and api_analyzed:
            if api_warnings:
                status = HealthStatus.WARNING
                why = f"{len(api_warnings)} API finding(s) at warning severity; see findings."
            else:
                status = HealthStatus.UNKNOWN
                why = (
                    "Routes and calls were matched statically and no warnings were found, but "
                    "nothing was executed, so API integrity is not proven."
                )
        elif name == "dependency_health" and dependency_analyzed:
            if dep_warnings:
                status = HealthStatus.WARNING
                why = f"{len(dep_warnings)} dependency/import warning(s) detected."
            else:
                status = HealthStatus.UNKNOWN
                why = "No circular or unresolved imports detected statically; runtime not verified."
        else:
            status = HealthStatus.NOT_TESTED
            why = "No runtime measurement for this dimension; nothing was executed."
        dimensions.append(HealthDimension(name=name, status=status, explanation=why))

    overall = aggregate_status(d.status for d in dimensions)
    score: float | None = None
    if tests_total is not None and tests_total > 0 and tests_passed is not None:
        base_rate = (tests_passed / tests_total) * 100.0
        penalty = min(30.0, len(warnings) * 2.0 + len(errors) * 5.0)
        score = round(max(0.0, min(100.0, base_rate - penalty)), 1)

    if tests_total is None:
        explanation = (
            "Static structure and API analysis only. No tests were run and no runtime evidence was "
            "collected, so health is never reported as healthy and no score is given."
        )
    else:
        explanation = (
            f"Test execution recorded {tests_passed or 0}/{tests_total} passing test(s) "
            f"and {len(items)} finding(s)."
        )
    if overall is HealthStatus.FAILED:
        explanation += " At least one dimension has failed checks."
    elif overall is HealthStatus.WARNING:
        explanation += " At least one dimension has warning-level findings."
    return HealthSummary(
        status=overall, score=score, explanation=explanation, dimensions=dimensions
    )
