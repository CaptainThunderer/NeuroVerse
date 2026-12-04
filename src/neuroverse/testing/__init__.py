"""Testing, execution, and regression intelligence subsystem (M3)."""

from neuroverse.testing.discovery import discover_tests
from neuroverse.testing.regression import build_test_findings, compare_test_runs
from neuroverse.testing.runner import run_tests

__all__ = [
    "build_test_findings",
    "compare_test_runs",
    "discover_tests",
    "run_tests",
]
