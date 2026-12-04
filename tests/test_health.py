import pytest

from neuroverse.health import aggregate_status, compute_health
from neuroverse.models import HealthStatus

H, W, F, U, N = (
    HealthStatus.HEALTHY,
    HealthStatus.WARNING,
    HealthStatus.FAILED,
    HealthStatus.UNKNOWN,
    HealthStatus.NOT_TESTED,
)


@pytest.mark.parametrize(
    "statuses,expected",
    [
        ([], U),
        ([H, H], H),
        ([H, W], W),
        ([H, F, W], F),
        ([H, U], U),
        ([H, N], U),
        ([N, N], U),
        ([U], U),
        ([W, U], W),
    ],
)
def test_aggregate_status_never_reports_unknown_as_healthy(statuses, expected):
    assert aggregate_status(statuses) is expected


def test_m1_health_is_unknown_with_no_score():
    health = compute_health()
    assert health.status is HealthStatus.UNKNOWN
    assert health.score is None
    assert health.dimensions
    assert all(d.status is HealthStatus.NOT_TESTED for d in health.dimensions)
