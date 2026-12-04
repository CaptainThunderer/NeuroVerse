"""Models for test discovery, execution results, baselines, and regression analysis."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import NeuroModel


class TestFramework(StrEnum):
    __test__ = False

    PYTEST = "pytest"
    PLAYWRIGHT = "playwright"
    JEST = "jest"
    VITEST = "vitest"
    UNITTEST = "unittest"
    UNKNOWN = "unknown"


class TestCategory(StrEnum):
    UNIT = "unit"
    API = "api"
    INTEGRATION = "integration"
    E2E = "e2e"
    UNKNOWN = "unknown"


class TestCaseStatus(StrEnum):
    __test__ = False

    PASSED = "passed"
    FAILED = "failed"
    SKIPPED = "skipped"
    ERROR = "error"


class FailureCategory(StrEnum):
    ASSERTION = "assertion"
    IMPORT_ERROR = "import_error"
    RUNTIME_ERROR = "runtime_error"
    SYNTAX_ERROR = "syntax_error"
    TIMEOUT = "timeout"
    NETWORK_ERROR = "network_error"
    UNKNOWN = "unknown"


class RegressionKind(StrEnum):
    NEW_FAILURE = "new_failure"
    FIXED = "fixed"
    STILL_FAILING = "still_failing"
    NEW_PASS = "new_pass"
    NEW_SKIP = "new_skip"


class DiscoveredTestSuite(NeuroModel):
    """A test file/suite discovered statically without executing any code."""

    framework: TestFramework
    category: TestCategory
    path: str
    node_id: str | None = None
    test_count_estimate: int = Field(default=0, ge=0)


class TestCaseResult(NeuroModel):
    """Outcome of a single executed test case."""

    id: str
    name: str
    file_path: str | None = None
    line: int | None = Field(default=None, ge=1)
    status: TestCaseStatus
    duration_seconds: float = Field(default=0.0, ge=0.0)
    failure_message: str | None = None
    failure_category: FailureCategory | None = None
    node_id: str | None = None


class TestRunResult(NeuroModel):
    """Complete result of an explicitly authorized test execution."""

    run_id: str
    framework: TestFramework
    started_at: datetime
    duration_seconds: float = Field(default=0.0, ge=0.0)
    authorized: bool = True
    exit_code: int
    total: int = Field(default=0, ge=0)
    passed: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)
    cases: list[TestCaseResult] = Field(default_factory=list)
    command: str = ""
    output_excerpt: str = ""


class TestRegression(NeuroModel):
    """Comparison of a test case between a baseline/previous run and the current run."""

    test_id: str
    test_name: str
    file_path: str | None = None
    kind: RegressionKind
    previous_status: TestCaseStatus | None = None
    current_status: TestCaseStatus
    failure_category: FailureCategory | None = None
    message: str = ""


class TestIntelligence(NeuroModel):
    """Aggregated test discovery, latest execution, and regression state."""

    discovered_suites: list[DiscoveredTestSuite] = Field(default_factory=list)
    latest_run: TestRunResult | None = None
    regressions: list[TestRegression] = Field(default_factory=list)
    baseline_run_id: str | None = None
