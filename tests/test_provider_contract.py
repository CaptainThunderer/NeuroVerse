"""Unit tests for NEUROVERSE V3 M12.1 — Provider Contract & Verification State Machine."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from neuroverse.errors import AuthorizationError
from neuroverse.testing.isolation import TRUSTED_ISOLATION_PROVIDERS, IsolationUnavailableError
from neuroverse.testing.provider_contract import (
    MANDATORY_CAPABILITIES,
    CapabilityEvidence,
    CapabilityName,
    CapabilityVerificationStatus,
    InvalidTransitionError,
    IsolationPolicySpec,
    ProviderLifecycle,
    ProviderState,
    apply_verification_to_lifecycle,
    authorize_provider_execution,
    evaluate_isolation_policy,
    inspect_host_isolation_environment,
    verify_provider_evidence,
)


def _compliant_policy() -> IsolationPolicySpec:
    return IsolationPolicySpec(
        privileged=False,
        network_mode="none",
        pid_mode="private",
        host_fs_mounts=(),
        docker_socket_mounted=False,
        device_access=(),
        linux_capabilities=(),
        extra_env_keys=(),
        cpu_limit=1.0,
        memory_limit_bytes=256 * 1024 * 1024,
        pids_limit=64,
        repo_mount_read_only=True,
        process_tree_cleanup_enforced=True,
    )


def _all_evidence(
    provider_id: str = "fake-unit-provider",
    provider_version: str = "1.0.0",
    status: CapabilityVerificationStatus = CapabilityVerificationStatus.ACTIVELY_VERIFIED,
    timestamp: str | None = None,
    ttl_seconds: float = 3600.0,
) -> list[CapabilityEvidence]:
    ts = timestamp or datetime.now(UTC).isoformat()
    return [
        CapabilityEvidence(
            capability=cap,
            status=status,
            provider_id=provider_id,
            provider_version=provider_version,
            timestamp=ts,
            ttl_seconds=ttl_seconds,
        )
        for cap in sorted(MANDATORY_CAPABILITIES, key=lambda c: c.value)
    ]


def test_trusted_providers_remains_empty() -> None:
    assert not TRUSTED_ISOLATION_PROVIDERS


def test_valid_and_invalid_state_transitions() -> None:
    lc = ProviderLifecycle()
    assert lc.state is ProviderState.UNAVAILABLE

    with pytest.raises(InvalidTransitionError):
        lc.transition(ProviderState.RUNNING)

    lc.transition(ProviderState.UNVERIFIED, reason="discovered")
    with pytest.raises(InvalidTransitionError):
        lc.transition(ProviderState.PREPARING)

    lc.transition(ProviderState.READY, reason="verified")
    lc.transition(ProviderState.PREPARING, reason="staging")
    lc.transition(ProviderState.RUNNING, reason="started")
    lc.transition(ProviderState.TERMINATING, reason="stopping")
    lc.transition(ProviderState.COMPLETED, reason="done")
    assert len(lc.history) == 6
    assert lc.state is ProviderState.COMPLETED


def test_cancel_and_timeout_and_failure_transitions() -> None:
    for terminal in (ProviderState.CANCELLED, ProviderState.TIMED_OUT, ProviderState.FAILED):
        lc = ProviderLifecycle(ProviderState.UNVERIFIED)
        lc.transition(ProviderState.READY)
        lc.transition(ProviderState.PREPARING)
        lc.transition(ProviderState.RUNNING)
        lc.transition(terminal, reason=f"test_{terminal.value}")
        assert lc.state is terminal


def test_claimed_capabilities_do_not_pass_verification() -> None:
    report = verify_provider_evidence(
        "fake-unit-provider",
        "1.0.0",
        _all_evidence(status=CapabilityVerificationStatus.CLAIMED),
        _compliant_policy(),
    )
    assert report.all_mandatory_verified is False
    assert len(report.missing_capabilities) == len(MANDATORY_CAPABILITIES)

    lc = ProviderLifecycle(ProviderState.UNVERIFIED)
    assert apply_verification_to_lifecycle(lc, report) is ProviderState.REJECTED


def test_incomplete_and_failed_verification_rejects_provider() -> None:
    evidence = _all_evidence()[:-1]
    report = verify_provider_evidence("fake-unit-provider", "1.0.0", evidence, _compliant_policy())
    assert report.all_mandatory_verified is False
    assert len(report.missing_capabilities) == 1

    failed_ev = _all_evidence()
    failed_ev[0] = CapabilityEvidence(
        capability=failed_ev[0].capability,
        status=CapabilityVerificationStatus.VERIFICATION_FAILED,
        provider_id="fake-unit-provider",
        provider_version="1.0.0",
        timestamp=datetime.now(UTC).isoformat(),
        detail="network leaked",
    )
    rep_failed = verify_provider_evidence(
        "fake-unit-provider", "1.0.0", failed_ev, _compliant_policy()
    )
    assert rep_failed.all_mandatory_verified is False
    assert len(rep_failed.failed_capabilities) == 1


def test_identity_mismatch_and_expired_evidence_rejected() -> None:
    wrong_id_ev = _all_evidence(provider_id="other-provider")
    rep_mismatch = verify_provider_evidence(
        "fake-unit-provider", "1.0.0", wrong_id_ev, _compliant_policy()
    )
    assert rep_mismatch.all_mandatory_verified is False
    assert "verification_evidence_provider_identity_mismatch" in rep_mismatch.policy_violations

    old_ts = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    rep_exp = verify_provider_evidence(
        "fake-unit-provider",
        "1.0.0",
        _all_evidence(timestamp=old_ts, ttl_seconds=60.0),
        _compliant_policy(),
    )
    assert rep_exp.expired is True
    assert rep_exp.all_mandatory_verified is False


def test_all_security_policy_violations_enforced() -> None:
    bad = IsolationPolicySpec(
        privileged=True,
        network_mode="host",
        pid_mode="host",
        host_fs_mounts=("/etc",),
        docker_socket_mounted=True,
        device_access=("/dev/kvm",),
        linux_capabilities=("SYS_ADMIN",),
        extra_env_keys=("AWS_SECRET_ACCESS_KEY",),
        cpu_limit=None,
        memory_limit_bytes=0,
        pids_limit=-1,
        repo_mount_read_only=False,
        process_tree_cleanup_enforced=False,
    )
    violations = evaluate_isolation_policy(bad)
    for expected in (
        "privileged_mode_forbidden",
        "non_isolated_network_mode:host",
        "shared_pid_namespace:host",
        "host_filesystem_mount_forbidden",
        "docker_socket_mount_forbidden",
        "unexpected_device_access_forbidden",
        "unexpected_linux_capabilities_forbidden",
        "unexpected_env_vars:AWS_SECRET_ACCESS_KEY",
        "missing_cpu_limit",
        "missing_memory_limit",
        "missing_process_count_limit",
        "writable_repository_mount_forbidden",
        "missing_process_tree_cleanup",
    ):
        assert expected in violations, f"Missing policy violation: {expected}"


def test_authorization_rejects_untrusted_even_when_ready_and_verified() -> None:
    report = verify_provider_evidence(
        "fake-unit-provider", "1.0.0", _all_evidence(), _compliant_policy()
    )
    assert report.all_mandatory_verified is True
    lc = ProviderLifecycle(ProviderState.UNVERIFIED)
    assert apply_verification_to_lifecycle(lc, report) is ProviderState.READY

    with pytest.raises(AuthorizationError):
        authorize_provider_execution(lc, report, authorized=False, provider_id="fake-unit-provider")

    # Even when authorized AND READY AND verified, fake provider is NOT trusted!
    with pytest.raises(IsolationUnavailableError):
        authorize_provider_execution(lc, report, authorized=True, provider_id="fake-unit-provider")
    assert not TRUSTED_ISOLATION_PROVIDERS


def test_repeated_verification_from_ready() -> None:
    lc = ProviderLifecycle(ProviderState.UNVERIFIED)
    ok_rep = verify_provider_evidence(
        "fake-unit-provider", "1.0.0", _all_evidence(), _compliant_policy()
    )
    assert apply_verification_to_lifecycle(lc, ok_rep) is ProviderState.READY
    bad_rep = verify_provider_evidence(
        "fake-unit-provider",
        "1.0.0",
        _all_evidence(status=CapabilityVerificationStatus.NOT_PERFORMED),
        _compliant_policy(),
    )
    assert apply_verification_to_lifecycle(lc, bad_rep) is ProviderState.REJECTED
    assert len(lc.history) == 3


def test_read_only_host_isolation_diagnostic() -> None:
    diag = inspect_host_isolation_environment()
    assert diag.trusted_providers == ()
    assert diag.docker_cli_status in ("available", "unavailable")
    assert diag.wsl_cli_status in ("available", "unavailable")
    assert diag.windows_sandbox_status in ("available", "unavailable")
    assert CapabilityName.TRACE_INTEGRITY in MANDATORY_CAPABILITIES


def test_diagnostic_query_services_handles_inaccessible_and_accessible(monkeypatch) -> None:
    import json

    import neuroverse.testing.provider_contract as pc

    def fake_run_inaccessible(cmd: list[str], timeout_seconds: float) -> tuple[int, str, str]:
        if cmd[1] == "context":
            return 0, "desktop-linux\n", ""
        if cmd[1] == "version":
            return 1, json.dumps({"Client": {"Version": "27.0.0"}}), "daemon not running"
        return 1, "", "error"

    monkeypatch.setattr(pc, "_run_readonly_cmd", fake_run_inaccessible)
    monkeypatch.setattr(
        pc.shutil, "which", lambda name: f"/bin/{name}" if name == "docker" else None
    )
    diag = inspect_host_isolation_environment(query_services=True)
    assert diag.docker is not None
    assert diag.docker.status == "daemon_inaccessible"
    assert diag.docker.client_version == "27.0.0"
    assert diag.docker.context == "desktop-linux"
    assert diag.wsl is not None and diag.wsl.status == "cli_unavailable"
    assert diag.trusted_providers == ()

    def fake_run_ok(cmd: list[str], timeout_seconds: float) -> tuple[int, str, str]:
        if cmd[1] == "context":
            return 0, "desktop-linux\n", ""
        if cmd[1] == "version":
            return (
                0,
                json.dumps(
                    {
                        "Client": {"Version": "27.0.0"},
                        "Server": {"Version": "27.0.0", "Os": "linux"},
                    }
                ),
                "",
            )
        if cmd[1] == "info":
            return 0, json.dumps(["name=seccomp,profile=default", "name=rootless"]), ""
        return 0, "", ""

    monkeypatch.setattr(pc, "_run_readonly_cmd", fake_run_ok)
    diag_ok = inspect_host_isolation_environment(query_services=True)
    assert diag_ok.docker is not None
    assert diag_ok.docker.status == "daemon_accessible"
    assert diag_ok.docker.linux_containers_available is True
    assert diag_ok.docker.rootless is True
    assert diag_ok.trusted_providers == ()
