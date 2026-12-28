"""NEUROVERSE V3 (M12.1) — Vendor-Neutral Trusted Isolation Provider Contract.

Establishes:
1. Explicit provider lifecycle state machine (``ProviderState``, ``ProviderLifecycle``).
2. Independent capability verification model distinguishing claimed, configured,
   inspected, actively verified, failed, and not-performed states.
3. Strict container/sandbox security policy checks (``evaluate_isolation_policy``).
4. Centralized authorization gate requiring explicit authorization, ``READY`` state,
   non-expired complete active verification, **and** membership in
   ``TRUSTED_ISOLATION_PROVIDERS`` (which remains empty).
5. Optional read-only host environment diagnostic (never starts daemons, installs tools,
   executes containers, or exposes secrets).

No concrete Docker or host execution provider is implemented here, and no target code
is ever executed by this module.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from neuroverse.errors import AuthorizationError, TestExecutionError
from neuroverse.testing.isolation import TRUSTED_ISOLATION_PROVIDERS, IsolationUnavailableError

DEFAULT_VERIFICATION_TTL_SECONDS = 3600.0


class InvalidTransitionError(TestExecutionError):
    """Raised when a provider lifecycle attempts an illegal state transition."""


class ProviderState(StrEnum):
    UNAVAILABLE = "unavailable"
    UNVERIFIED = "unverified"
    REJECTED = "rejected"
    READY = "ready"
    PREPARING = "preparing"
    RUNNING = "running"
    TERMINATING = "terminating"
    COMPLETED = "completed"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"


VALID_TRANSITIONS: dict[ProviderState, frozenset[ProviderState]] = {
    ProviderState.UNAVAILABLE: frozenset({ProviderState.UNVERIFIED}),
    ProviderState.UNVERIFIED: frozenset(
        {ProviderState.READY, ProviderState.REJECTED, ProviderState.UNAVAILABLE}
    ),
    ProviderState.REJECTED: frozenset({ProviderState.UNVERIFIED, ProviderState.UNAVAILABLE}),
    ProviderState.READY: frozenset(
        {
            ProviderState.PREPARING,
            ProviderState.UNVERIFIED,
            ProviderState.REJECTED,
            ProviderState.UNAVAILABLE,
        }
    ),
    ProviderState.PREPARING: frozenset(
        {
            ProviderState.RUNNING,
            ProviderState.TERMINATING,
            ProviderState.FAILED,
            ProviderState.CANCELLED,
        }
    ),
    ProviderState.RUNNING: frozenset(
        {
            ProviderState.TERMINATING,
            ProviderState.COMPLETED,
            ProviderState.FAILED,
            ProviderState.TIMED_OUT,
            ProviderState.CANCELLED,
        }
    ),
    ProviderState.TERMINATING: frozenset(
        {
            ProviderState.COMPLETED,
            ProviderState.FAILED,
            ProviderState.TIMED_OUT,
            ProviderState.CANCELLED,
        }
    ),
    ProviderState.COMPLETED: frozenset({ProviderState.READY, ProviderState.UNVERIFIED}),
    ProviderState.FAILED: frozenset({ProviderState.UNVERIFIED, ProviderState.UNAVAILABLE}),
    ProviderState.TIMED_OUT: frozenset({ProviderState.UNVERIFIED, ProviderState.UNAVAILABLE}),
    ProviderState.CANCELLED: frozenset(
        {ProviderState.READY, ProviderState.UNVERIFIED, ProviderState.UNAVAILABLE}
    ),
}


@dataclass(frozen=True, slots=True)
class TransitionRecord:
    from_state: ProviderState
    to_state: ProviderState
    reason: str
    timestamp: str


class ProviderLifecycle:
    """Centralized, auditable state machine for an isolation provider instance."""

    def __init__(self, initial_state: ProviderState = ProviderState.UNAVAILABLE) -> None:
        self._state = initial_state
        self._history: list[TransitionRecord] = []

    @property
    def state(self) -> ProviderState:
        return self._state

    @property
    def history(self) -> tuple[TransitionRecord, ...]:
        return tuple(self._history)

    def transition(self, target: ProviderState, *, reason: str = "") -> ProviderState:
        allowed = VALID_TRANSITIONS.get(self._state, frozenset())
        if target not in allowed:
            raise InvalidTransitionError(
                f"Illegal provider state transition: {self._state.value} -> {target.value} "
                f"(allowed: {sorted(s.value for s in allowed)})."
            )
        prev = self._state
        self._state = target
        self._history.append(
            TransitionRecord(
                from_state=prev,
                to_state=target,
                reason=reason,
                timestamp=datetime.now(UTC).isoformat(),
            )
        )
        return self._state


class CapabilityName(StrEnum):
    FILESYSTEM_ISOLATION = "filesystem_isolation"
    READ_ONLY_REPO_ACCESS = "read_only_repo_access"
    NETWORK_ISOLATION = "network_isolation"
    CREDENTIAL_ISOLATION = "credential_isolation"
    PROCESS_ISOLATION = "process_isolation"
    CPU_LIMITS = "cpu_limits"
    MEMORY_LIMITS = "memory_limits"
    PROCESS_COUNT_LIMITS = "process_count_limits"
    BOUNDED_OUTPUT = "bounded_output"
    PROCESS_TREE_TERMINATION = "process_tree_termination"
    TRACE_INTEGRITY = "trace_integrity"


MANDATORY_CAPABILITIES: frozenset[CapabilityName] = frozenset(CapabilityName)


class CapabilityVerificationStatus(StrEnum):
    CLAIMED = "claimed"
    CONFIGURED = "configured"
    INSPECTED = "inspected"
    ACTIVELY_VERIFIED = "actively_verified"
    VERIFICATION_FAILED = "verification_failed"
    NOT_PERFORMED = "not_performed"


@dataclass(frozen=True, slots=True)
class CapabilityEvidence:
    capability: CapabilityName
    status: CapabilityVerificationStatus
    provider_id: str
    provider_version: str
    timestamp: str
    detail: str = ""
    ttl_seconds: float = DEFAULT_VERIFICATION_TTL_SECONDS

    def is_expired(self, *, now: datetime | None = None) -> bool:
        ref = now or datetime.now(UTC)
        try:
            ts = datetime.fromisoformat(self.timestamp)
        except ValueError:
            return True
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        return ref > ts + timedelta(seconds=self.ttl_seconds)

    def is_satisfied(self, *, now: datetime | None = None) -> bool:
        return (
            self.status is CapabilityVerificationStatus.ACTIVELY_VERIFIED
            and not self.is_expired(now=now)
        )


@dataclass(frozen=True, slots=True)
class IsolationPolicySpec:
    """Security-relevant execution configuration inspected before allowing ``READY``."""

    privileged: bool = False
    network_mode: str = "none"
    pid_mode: str = "private"
    host_fs_mounts: tuple[str, ...] = ()
    docker_socket_mounted: bool = False
    device_access: tuple[str, ...] = ()
    linux_capabilities: tuple[str, ...] = ()
    extra_env_keys: tuple[str, ...] = ()
    cpu_limit: float | None = None
    memory_limit_bytes: int | None = None
    pids_limit: int | None = None
    repo_mount_read_only: bool = True
    process_tree_cleanup_enforced: bool = False
    allowed_env_keys: frozenset[str] = frozenset({"PYTHONDONTWRITEBYTECODE", "PATH", "HOME", "TMP"})


def evaluate_isolation_policy(spec: IsolationPolicySpec) -> tuple[str, ...]:
    """Return every security policy violation found in ``spec`` (empty tuple means compliant)."""
    violations: list[str] = []
    if spec.privileged:
        violations.append("privileged_mode_forbidden")
    if spec.network_mode.lower() != "none":
        violations.append(f"non_isolated_network_mode:{spec.network_mode}")
    if spec.pid_mode.lower() != "private":
        violations.append(f"shared_pid_namespace:{spec.pid_mode}")
    if spec.host_fs_mounts:
        violations.append("host_filesystem_mount_forbidden")
    if spec.docker_socket_mounted:
        violations.append("docker_socket_mount_forbidden")
    if spec.device_access:
        violations.append("unexpected_device_access_forbidden")
    if spec.linux_capabilities:
        violations.append("unexpected_linux_capabilities_forbidden")
    unexpected_env = sorted(k for k in spec.extra_env_keys if k not in spec.allowed_env_keys)
    if unexpected_env:
        violations.append(f"unexpected_env_vars:{','.join(unexpected_env)}")
    if spec.cpu_limit is None or spec.cpu_limit <= 0:
        violations.append("missing_cpu_limit")
    if spec.memory_limit_bytes is None or spec.memory_limit_bytes <= 0:
        violations.append("missing_memory_limit")
    if spec.pids_limit is None or spec.pids_limit <= 0:
        violations.append("missing_process_count_limit")
    if not spec.repo_mount_read_only:
        violations.append("writable_repository_mount_forbidden")
    if not spec.process_tree_cleanup_enforced:
        violations.append("missing_process_tree_cleanup")
    return tuple(violations)


@dataclass(frozen=True, slots=True)
class VerificationReport:
    provider_id: str
    provider_version: str
    verified_at: str
    evidence: tuple[CapabilityEvidence, ...]
    policy_violations: tuple[str, ...]
    all_mandatory_verified: bool
    expired: bool
    missing_capabilities: tuple[CapabilityName, ...] = ()
    failed_capabilities: tuple[CapabilityName, ...] = ()


def verify_provider_evidence(
    provider_id: str,
    provider_version: str,
    evidence: tuple[CapabilityEvidence, ...] | list[CapabilityEvidence],
    policy: IsolationPolicySpec,
    *,
    now: datetime | None = None,
) -> VerificationReport:
    """Evaluate capability evidence and policy spec against mandatory verification rules."""
    ref = now or datetime.now(UTC)
    by_cap: dict[CapabilityName, CapabilityEvidence] = {}
    identity_mismatch = False
    for item in evidence:
        if item.provider_id != provider_id or item.provider_version != provider_version:
            identity_mismatch = True
            continue
        by_cap[item.capability] = item

    violations = list(evaluate_isolation_policy(policy))
    if identity_mismatch:
        violations.append("verification_evidence_provider_identity_mismatch")

    missing: list[CapabilityName] = []
    failed: list[CapabilityName] = []
    any_expired = False
    for cap in sorted(MANDATORY_CAPABILITIES, key=lambda c: c.value):
        ev = by_cap.get(cap)
        if ev is None or ev.status is not CapabilityVerificationStatus.ACTIVELY_VERIFIED:
            if ev is not None and ev.status is CapabilityVerificationStatus.VERIFICATION_FAILED:
                failed.append(cap)
            else:
                missing.append(cap)
        elif ev.is_expired(now=ref):
            any_expired = True
            missing.append(cap)

    all_ok = not violations and not missing and not failed and not any_expired
    return VerificationReport(
        provider_id=provider_id,
        provider_version=provider_version,
        verified_at=ref.isoformat(),
        evidence=tuple(evidence),
        policy_violations=tuple(violations),
        all_mandatory_verified=all_ok,
        expired=any_expired,
        missing_capabilities=tuple(missing),
        failed_capabilities=tuple(failed),
    )


def apply_verification_to_lifecycle(
    lifecycle: ProviderLifecycle,
    report: VerificationReport,
) -> ProviderState:
    """Transition ``lifecycle`` based on a ``VerificationReport``."""
    if lifecycle.state is ProviderState.UNAVAILABLE:
        lifecycle.transition(ProviderState.UNVERIFIED, reason="provider discovered")
    if lifecycle.state is ProviderState.REJECTED:
        lifecycle.transition(ProviderState.UNVERIFIED, reason="re-verification requested")
    if lifecycle.state is ProviderState.READY:
        lifecycle.transition(ProviderState.UNVERIFIED, reason="re-verification requested")

    if report.all_mandatory_verified and not report.policy_violations and not report.expired:
        return lifecycle.transition(ProviderState.READY, reason="all mandatory checks verified")
    reasons = list(report.policy_violations)
    if report.missing_capabilities:
        reasons.append(f"missing={len(report.missing_capabilities)}")
    if report.failed_capabilities:
        reasons.append(f"failed={len(report.failed_capabilities)}")
    return lifecycle.transition(ProviderState.REJECTED, reason="; ".join(reasons) or "rejected")


def authorize_provider_execution(
    lifecycle: ProviderLifecycle,
    report: VerificationReport | None,
    *,
    authorized: bool,
    provider_id: str,
    now: datetime | None = None,
) -> None:
    """Centralized authorization gate required before any isolated execution may begin.

    Checks all four mandatory preconditions:
    1. Explicit caller authorization (``authorized=True``).
    2. Provider membership in ``TRUSTED_ISOLATION_PROVIDERS``.
    3. Provider lifecycle state is ``READY``.
    4. Fresh, complete, violation-free ``VerificationReport`` matching ``provider_id``.
    """
    if not authorized:
        raise AuthorizationError(
            "Isolated execution requires explicit user authorization (authorized=True)."
        )
    if provider_id not in TRUSTED_ISOLATION_PROVIDERS:
        raise IsolationUnavailableError(
            f"Refusing execution: provider '{provider_id}' is not in "
            "TRUSTED_ISOLATION_PROVIDERS. No host execution fallback is allowed."
        )
    if lifecycle.state is not ProviderState.READY:
        raise IsolationUnavailableError(
            f"Refusing execution: provider '{provider_id}' is in state "
            f"'{lifecycle.state.value}', not 'ready'."
        )
    if report is None or report.provider_id != provider_id:
        raise IsolationUnavailableError(
            f"Refusing execution: missing or mismatched verification report for '{provider_id}'."
        )
    ref = now or datetime.now(UTC)
    if report.expired or any(e.is_expired(now=ref) for e in report.evidence):
        raise IsolationUnavailableError(
            f"Refusing execution: verification evidence for '{provider_id}' has expired."
        )
    if not report.all_mandatory_verified or report.policy_violations:
        raise IsolationUnavailableError(
            f"Refusing execution: provider '{provider_id}' failed mandatory verification "
            f"(violations={report.policy_violations})."
        )


class VerifiedRuntimeProvider(Protocol):
    """Vendor-neutral contract for future trusted isolated runtime providers."""

    @property
    def provider_id(self) -> str: ...

    @property
    def provider_version(self) -> str: ...

    def inspect_environment(self) -> dict[str, Any]: ...

    def reported_capabilities(self) -> tuple[CapabilityEvidence, ...]: ...

    def verify(self, policy: IsolationPolicySpec) -> VerificationReport: ...

    def prepare(self, repo_snapshot: str, out_dir: str) -> None: ...

    def execute(self, command: tuple[str, ...], timeout_seconds: float) -> int: ...

    def cancel(self) -> None: ...

    def terminate(self) -> None: ...

    def resource_usage(self) -> dict[str, Any]: ...

    def collect_trace(self) -> str | None: ...

    def cleanup(self) -> None: ...


@dataclass(frozen=True, slots=True)
class DockerDiagnostic:
    # One of: cli_unavailable, not_queried, daemon_inaccessible,
    # daemon_accessible, inspection_incomplete.
    status: str
    cli_path: str | None = None
    client_version: str | None = None
    server_version: str | None = None
    server_os: str | None = None
    context: str | None = None
    linux_containers_available: bool | None = None
    rootless: bool | None = None
    security_options: tuple[str, ...] = ()
    error: str | None = None


@dataclass(frozen=True, slots=True)
class WslDiagnostic:
    status: str  # "cli_unavailable" | "not_queried" | "available" | "inspection_incomplete"
    cli_path: str | None = None
    version_info: str | None = None
    default_distro: str | None = None
    distributions: tuple[str, ...] = ()
    wsl2_present: bool | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class HostIsolationDiagnostic:
    platform: str
    python_version: str
    docker_cli_status: str  # "unavailable" | "available"
    docker_cli_path: str | None
    wsl_cli_status: str  # "unavailable" | "available"
    wsl_cli_path: str | None
    windows_sandbox_status: str  # "unavailable" | "available"
    trusted_providers: tuple[str, ...]
    docker: DockerDiagnostic | None = None
    wsl: WslDiagnostic | None = None
    note: str = (
        "Read-only local inspection only. No daemon was started, no WSL distribution was "
        "launched, no container was executed, and daemon accessibility never implies a "
        "verified or trusted isolation boundary."
    )


def _decode_cmd_output(raw: bytes) -> str:
    if not raw:
        return ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:64]:
        return raw.decode("utf-16-le", errors="replace").replace("\x00", "").strip()
    return raw.decode("utf-8", errors="replace").strip()


def _run_readonly_cmd(cmd: list[str], timeout_seconds: float) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return -1, "", "timeout"
    except OSError as exc:
        return -1, "", type(exc).__name__
    return proc.returncode, _decode_cmd_output(proc.stdout), _decode_cmd_output(proc.stderr)


def _inspect_docker(
    docker_path: str | None, *, query: bool, timeout_seconds: float
) -> DockerDiagnostic:
    if not docker_path:
        return DockerDiagnostic(status="cli_unavailable")
    if not query:
        return DockerDiagnostic(status="not_queried", cli_path=docker_path)

    ctx_rc, ctx_out, _ = _run_readonly_cmd([docker_path, "context", "show"], timeout_seconds)
    context_name = ctx_out.splitlines()[0].strip() if ctx_rc == 0 and ctx_out else None

    ver_rc, ver_out, ver_err = _run_readonly_cmd(
        [docker_path, "version", "--format", "{{json .}}"], timeout_seconds
    )
    client_ver: str | None = None
    server_ver: str | None = None
    server_os: str | None = None
    if ver_out:
        try:
            payload = json.loads(ver_out)
            client_info = payload.get("Client") or {}
            server_info = payload.get("Server") or {}
            client_ver = str(client_info.get("Version")) if client_info.get("Version") else None
            server_ver = str(server_info.get("Version")) if server_info.get("Version") else None
            server_os = str(server_info.get("Os")) if server_info.get("Os") else None
        except json.JSONDecodeError:
            pass

    if ver_rc != 0 or not server_ver:
        err_kind = "timeout" if ver_err == "timeout" else "daemon_inaccessible"
        return DockerDiagnostic(
            status="daemon_inaccessible",
            cli_path=docker_path,
            client_version=client_ver,
            context=context_name,
            error=err_kind,
        )

    info_rc, info_out, _ = _run_readonly_cmd(
        [docker_path, "info", "--format", "{{json .SecurityOptions}}"], timeout_seconds
    )
    sec_opts: tuple[str, ...] = ()
    rootless: bool | None = None
    if info_rc == 0 and info_out:
        try:
            parsed = json.loads(info_out)
            if isinstance(parsed, list):
                sec_opts = tuple(str(x) for x in parsed if isinstance(x, str))
                rootless = any("rootless" in opt.lower() for opt in sec_opts)
        except json.JSONDecodeError:
            pass

    return DockerDiagnostic(
        status="daemon_accessible" if info_rc == 0 else "inspection_incomplete",
        cli_path=docker_path,
        client_version=client_ver,
        server_version=server_ver,
        server_os=server_os,
        context=context_name,
        linux_containers_available=(server_os.lower() == "linux") if server_os else None,
        rootless=rootless,
        security_options=sec_opts,
    )


def _inspect_wsl(wsl_path: str | None, *, query: bool, timeout_seconds: float) -> WslDiagnostic:
    if not wsl_path:
        return WslDiagnostic(status="cli_unavailable")
    if not query:
        return WslDiagnostic(status="not_queried", cli_path=wsl_path)

    ver_rc, ver_out, ver_err = _run_readonly_cmd([wsl_path, "--version"], timeout_seconds)
    first_ver = ver_out.splitlines()[0].strip() if ver_rc == 0 and ver_out else None

    list_rc, list_out, list_err = _run_readonly_cmd(
        [wsl_path, "--list", "--verbose"], timeout_seconds
    )
    distros: list[str] = []
    default_distro: str | None = None
    wsl2_present: bool | None = None
    if list_rc == 0 and list_out:
        saw_v2 = False
        for line in list_out.splitlines()[1:]:
            stripped = line.strip()
            if not stripped:
                continue
            is_default = stripped.startswith("*")
            parts = stripped.lstrip("*").strip().split()
            if len(parts) >= 3:
                name, ver = parts[0], parts[-1]
                distros.append(f"{name} (v{ver})")
                if is_default:
                    default_distro = name
                if ver == "2":
                    saw_v2 = True
        wsl2_present = saw_v2

    if list_rc != 0 and ver_rc != 0:
        return WslDiagnostic(
            status="inspection_incomplete",
            cli_path=wsl_path,
            error="timeout" if (ver_err == "timeout" or list_err == "timeout") else "unavailable",
        )

    return WslDiagnostic(
        status="available" if list_rc == 0 else "inspection_incomplete",
        cli_path=wsl_path,
        version_info=first_ver,
        default_distro=default_distro,
        distributions=tuple(distros),
        wsl2_present=wsl2_present,
    )


def inspect_host_isolation_environment(
    *,
    query_services: bool = False,
    timeout_seconds: float = 5.0,
) -> HostIsolationDiagnostic:
    """Perform a safe, read-only lookup of potential isolation tools and optional service state.

    When ``query_services=False`` (default), performs binary discovery only with zero subprocesses.
    When ``query_services=True``, runs bounded read-only version/status queries without starting
    Docker Desktop, launching WSL distributions, running containers, or exposing credentials.
    """
    docker_path = shutil.which("docker")
    wsl_path = shutil.which("wsl")
    sandbox_path = shutil.which("WindowsSandbox")
    return HostIsolationDiagnostic(
        platform=platform.platform(),
        python_version=platform.python_version(),
        docker_cli_status="available" if docker_path else "unavailable",
        docker_cli_path=docker_path,
        wsl_cli_status="available" if wsl_path else "unavailable",
        wsl_cli_path=wsl_path,
        windows_sandbox_status="available" if sandbox_path else "unavailable",
        trusted_providers=tuple(sorted(TRUSTED_ISOLATION_PROVIDERS)),
        docker=_inspect_docker(docker_path, query=query_services, timeout_seconds=timeout_seconds),
        wsl=_inspect_wsl(wsl_path, query=query_services, timeout_seconds=timeout_seconds),
    )
