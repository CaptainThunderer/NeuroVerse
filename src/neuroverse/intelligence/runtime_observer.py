"""NEUROVERSE V3 (Milestone 11) — Runtime Observation Engine Foundation.

Provides:
1. Bounded, privacy-preserving runtime event collection and streaming JSONL persistence.
2. Versioned observation session metadata compatible with ``runtime_trace`` (schema ``1.1``).
3. Fail-closed isolation-provider contract reusing ``TRUSTED_ISOLATION_PROVIDERS``.
4. Controlled in-process Python prototype observer (``sys.setprofile``) intended strictly
   for trusted synthetic test fixtures owned by the test suite.

Untrusted repository code is **never** executed on the developer host. Any call to
:func:`observe_repository_target` fails closed when no trusted enforced isolation provider
is registered in ``TRUSTED_ISOLATION_PROVIDERS`` (empty by default).
"""

from __future__ import annotations

import hashlib
import json
import logging
import sys
import threading
import time
import types
import uuid
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, TypeVar

from neuroverse.intelligence.runtime_trace import (
    MAX_FIELD_LEN,
    MAX_TRACE_BYTES,
    MAX_TRACE_EVENTS,
    OBSERVATION_SCHEMA_VERSION,
    RuntimeTraceEvent,
    TraceImportReport,
    import_runtime_trace,
)
from neuroverse.redaction import redact_secrets
from neuroverse.testing.isolation import (
    TRUSTED_ISOLATION_PROVIDERS,
    IsolationProvider,
    IsolationUnavailableError,
    ensure_enforced_isolation,
)

T = TypeVar("T")
_LOG = logging.getLogger(__name__)

MANDATORY_ISOLATION_REQUIREMENTS: tuple[str, ...] = (
    "out_of_process_execution",
    "read_only_repository_mount",
    "bounded_writable_output_dir",
    "network_disabled_by_default",
    "host_credentials_unavailable",
    "sanitized_environment",
    "restricted_filesystem_access",
    "cpu_memory_process_limits",
    "bounded_execution_duration",
    "child_process_tree_termination",
    "validated_trace_output_containment",
)


class ObservationExecutionState(StrEnum):
    NOT_REQUESTED = "not_requested"
    AWAITING_AUTHORIZATION = "awaiting_authorization"
    ISOLATION_UNAVAILABLE = "isolation_unavailable"
    PROVIDER_REJECTED = "provider_rejected"
    STARTING = "starting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMED_OUT = "timed_out"
    OBSERVATION_TRUNCATED = "observation_truncated"


@dataclass(frozen=True, slots=True)
class RuntimeObservationLimits:
    max_events: int = 10_000
    max_trace_bytes: int = 5 * 1024 * 1024
    max_field_len: int = MAX_FIELD_LEN
    max_depth: int = 128
    max_duration_seconds: float = 10.0
    max_buffer_events: int = 1_000

    def __post_init__(self) -> None:
        if self.max_events < 1 or self.max_events > MAX_TRACE_EVENTS:
            raise ValueError(f"max_events must be in [1, {MAX_TRACE_EVENTS}].")
        if self.max_trace_bytes < 256 or self.max_trace_bytes > MAX_TRACE_BYTES:
            raise ValueError(f"max_trace_bytes must be in [256, {MAX_TRACE_BYTES}].")
        if self.max_field_len < 16 or self.max_field_len > MAX_FIELD_LEN:
            raise ValueError(f"max_field_len must be in [16, {MAX_FIELD_LEN}].")
        if self.max_depth < 1:
            raise ValueError("max_depth must be >= 1.")
        if self.max_duration_seconds <= 0:
            raise ValueError("max_duration_seconds must be > 0.")
        if self.max_buffer_events < 1:
            raise ValueError("max_buffer_events must be >= 1.")


@dataclass(frozen=True, slots=True)
class RuntimeObservationConfig:
    approved_roots: tuple[Path, ...] = ()
    language: str = "python"
    limits: RuntimeObservationLimits = field(default_factory=RuntimeObservationLimits)
    repository_id: str | None = None
    source_revision: str | None = None
    target_rel_path: str | None = None
    provenance: str = "local_synthetic_observation"


@dataclass(frozen=True, slots=True)
class RuntimeObservationSession:
    session_id: str
    repository_id: str | None
    source_revision: str | None
    target_rel_path: str | None
    language: str
    runtime_version: str
    started_at: str
    ended_at: str | None
    execution_status: str
    observation_status: str
    event_count: int
    dropped_events: int
    truncated: bool
    interrupted: bool
    instrumentation: str
    trace_schema_version: str = OBSERVATION_SCHEMA_VERSION
    truncation_reason: str | None = None
    write_failed: bool = False
    write_error: str | None = None
    cleanup_error: str | None = None


@dataclass(frozen=True, slots=True)
class RuntimeObservationCapabilities:
    execution_available: bool
    reason: str
    trusted_providers: tuple[str, ...]
    supported_observer_languages: tuple[str, ...]
    isolation_requirements: tuple[str, ...]
    default_limits: dict[str, int | float]
    limitations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RuntimeObservationReport:
    session: RuntimeObservationSession
    trace_path: str | None
    trace_bytes: int
    events: tuple[RuntimeTraceEvent, ...]
    validation_report: TraceImportReport | None
    note: str = (
        "Runtime observations reflect specific controlled executions only. "
        "Absence from an observation does not prove unreachability or dead code. "
        "No raw argument values, return values, local variables, or exception messages "
        "are captured by default."
    )


class RuntimeObservationProvider(Protocol):
    """Contract for future enforced sandbox runtime observation providers."""

    def isolation_provider(self) -> IsolationProvider: ...


def sanitize_event_field(value: str | None, *, max_len: int = MAX_FIELD_LEN) -> str | None:
    """Redact credential-like patterns and enforce max length before buffering/persistence."""
    if value is None:
        return None
    cleaned = redact_secrets(value)
    if len(cleaned) > max_len:
        return cleaned[:max_len]
    return cleaned


def observe_capabilities(
    provider: IsolationProvider | None = None,
) -> RuntimeObservationCapabilities:
    """Return honest capability discovery without attempting to execute target code."""
    available = False
    reason = "execution unavailable: no trusted isolation provider is configured"
    if provider is not None:
        try:
            ensure_enforced_isolation(provider)
            available = True
            reason = f"trusted isolation provider active: {provider.capabilities().provider_name}"
        except IsolationUnavailableError as exc:
            reason = str(exc)
    elif TRUSTED_ISOLATION_PROVIDERS:
        reason = "configured provider must be supplied and verified before execution"

    limits = RuntimeObservationLimits()
    return RuntimeObservationCapabilities(
        execution_available=available,
        reason=reason,
        trusted_providers=tuple(sorted(TRUSTED_ISOLATION_PROVIDERS)),
        supported_observer_languages=("python",),
        isolation_requirements=MANDATORY_ISOLATION_REQUIREMENTS,
        default_limits={
            "max_events": limits.max_events,
            "max_trace_bytes": limits.max_trace_bytes,
            "max_field_len": limits.max_field_len,
            "max_depth": limits.max_depth,
            "max_duration_seconds": limits.max_duration_seconds,
            "max_buffer_events": limits.max_buffer_events,
        },
        limitations=(
            "Untrusted repository execution is disabled until a trusted enforced isolation "
            "provider is verified and added to TRUSTED_ISOLATION_PROVIDERS.",
            "Python sys.setprofile prototype observes Python frames only; C-extension calls, "
            "native code, async task lineage, and frames without source files are excluded or "
            "incomplete.",
            "Raw function arguments, return values, locals, environment variables, and full "
            "exception messages are intentionally not captured.",
        ),
    )


class RuntimeEventCollector:
    """Bounded, privacy-preserving runtime event collector with optional JSONL streaming."""

    def __init__(
        self,
        session_id: str,
        config: RuntimeObservationConfig,
        *,
        output_path: Path | None = None,
    ) -> None:
        self.session_id = sanitize_event_field(session_id, max_len=64) or uuid.uuid4().hex[:16]
        self.config = config
        self.limits = config.limits
        self.output_path = output_path
        self._start_ns = time.monotonic_ns()
        self._sequence = 0
        self._event_count = 0
        self._dropped_events = 0
        self._bytes_written = 0
        self._truncated = False
        self._truncation_reason: str | None = None
        self._interrupted = False
        self._write_failed = False
        self._write_error: str | None = None
        self._buffer: deque[RuntimeTraceEvent] = deque(maxlen=self.limits.max_buffer_events)
        self._fh: Any = None
        if self.output_path is not None:
            try:
                self.output_path.parent.mkdir(parents=True, exist_ok=True)
                self._fh = self.output_path.open("w", encoding="utf-8", newline="\n")
            except OSError as exc:
                self._record_write_failure(exc)

    @property
    def event_count(self) -> int:
        return self._event_count

    @property
    def dropped_events(self) -> int:
        return self._dropped_events

    @property
    def bytes_written(self) -> int:
        return self._bytes_written

    @property
    def truncated(self) -> bool:
        return self._truncated

    @property
    def truncation_reason(self) -> str | None:
        return self._truncation_reason

    @property
    def interrupted(self) -> bool:
        return self._interrupted

    @property
    def write_failed(self) -> bool:
        return self._write_failed

    @property
    def write_error(self) -> str | None:
        return self._write_error

    def mark_interrupted(self) -> None:
        self._interrupted = True

    def record_dropped(self, count: int = 1) -> None:
        self._dropped_events += max(0, count)

    def _record_write_failure(self, exc: BaseException) -> None:
        if not self._write_failed:
            self._write_failed = True
            self._write_error = sanitize_event_field(type(exc).__name__, max_len=128)
            self._interrupted = True
            _LOG.warning("Runtime trace persistence failed: %s", self._write_error)
        if self._fh is not None:
            fh = self._fh
            self._fh = None
            with suppress(OSError):
                fh.close()

    def _safe_write_bytes(self, encoded: bytes) -> bool:
        if self._fh is None or self._write_failed:
            return False
        if self._bytes_written + len(encoded) > self.limits.max_trace_bytes:
            return False
        try:
            self._fh.write(encoded.decode("utf-8"))
        except OSError as exc:
            self._record_write_failure(exc)
            return False
        self._bytes_written += len(encoded)
        return True

    def elapsed_seconds(self) -> float:
        return (time.monotonic_ns() - self._start_ns) / 1_000_000_000.0

    def _trigger_truncation(self, reason: str) -> None:
        if self._truncated:
            return
        self._truncated = True
        self._truncation_reason = reason
        if self._event_count >= self.limits.max_events or self._write_failed:
            return
        marker = RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id=self.session_id,
            event_id=f"e{self._sequence}",
            event_type="observation_truncated",
            timestamp=datetime.now(UTC).isoformat(),
            repository_id=sanitize_event_field(
                self.config.repository_id, max_len=self.limits.max_field_len
            ),
            source_revision=sanitize_event_field(self.config.source_revision, max_len=128),
            sequence=self._sequence,
            monotonic_ns=max(0, time.monotonic_ns() - self._start_ns),
            language=self.config.language,
            provenance=self.config.provenance,
            callee=sanitize_event_field(reason, max_len=self.limits.max_field_len),
        )
        encoded = (marker.model_dump_json(exclude_none=True) + "\n").encode("utf-8")
        if self._fh is not None and not self._safe_write_bytes(encoded):
            return
        self._sequence += 1
        self._buffer.append(marker)
        self._event_count += 1

    def record(
        self,
        event_type: str,
        *,
        file_path: str | None = None,
        file_sha256: str | None = None,
        function: str | None = None,
        line: int | None = None,
        column: int | None = None,
        caller: str | None = None,
        callee: str | None = None,
        call_site_line: int | None = None,
        call_depth: int | None = None,
        exception_type: str | None = None,
        allow_after_truncation: bool = False,
    ) -> bool:
        """Record a sanitized runtime event if within configured limits."""
        if self._write_failed:
            self._dropped_events += 1
            return False

        if self._event_count >= self.limits.max_events:
            self._dropped_events += 1
            if not self._truncated:
                self._truncated = True
                self._truncation_reason = f"max_events:{self.limits.max_events}"
            return False

        # When hitting max_events with room for a terminal marker (max_events >= 2),
        # reserve the final slot for observation_truncated so persisted JSONL carries it.
        if (
            not allow_after_truncation
            and self.limits.max_events >= 2
            and self._event_count >= self.limits.max_events - 1
        ):
            self._dropped_events += 1
            self._trigger_truncation(f"max_events:{self.limits.max_events}")
            return False

        if self._truncated and not allow_after_truncation:
            self._dropped_events += 1
            return False

        if not allow_after_truncation and self.elapsed_seconds() > self.limits.max_duration_seconds:
            self._dropped_events += 1
            self._trigger_truncation(f"max_duration_seconds:{self.limits.max_duration_seconds}")
            return False

        seq = self._sequence
        event = RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id=self.session_id,
            event_id=f"e{seq}",
            event_type=sanitize_event_field(event_type, max_len=64) or "unknown",
            timestamp=datetime.now(UTC).isoformat(),
            repository_id=sanitize_event_field(
                self.config.repository_id, max_len=self.limits.max_field_len
            ),
            source_revision=sanitize_event_field(self.config.source_revision, max_len=128),
            file_path=sanitize_event_field(file_path, max_len=self.limits.max_field_len),
            file_sha256=sanitize_event_field(file_sha256, max_len=128),
            function=sanitize_event_field(function, max_len=self.limits.max_field_len),
            line=line if line is not None and line >= 1 else None,
            column=column if column is not None and column >= 0 else None,
            caller=sanitize_event_field(caller, max_len=self.limits.max_field_len),
            callee=sanitize_event_field(callee, max_len=self.limits.max_field_len),
            call_site_line=(
                call_site_line if call_site_line is not None and call_site_line >= 1 else None
            ),
            call_depth=call_depth if call_depth is not None and call_depth >= 0 else None,
            sequence=seq,
            monotonic_ns=max(0, time.monotonic_ns() - self._start_ns),
            thread_id=threading.get_ident(),
            language=self.config.language,
            exception_type=sanitize_event_field(exception_type, max_len=self.limits.max_field_len),
            provenance=self.config.provenance,
        )
        line_bytes = (event.model_dump_json(exclude_none=True) + "\n").encode("utf-8")
        if self._fh is not None and not self._write_failed:
            if self._bytes_written + len(line_bytes) > self.limits.max_trace_bytes:
                if not allow_after_truncation:
                    self._dropped_events += 1
                    self._trigger_truncation(f"max_trace_bytes:{self.limits.max_trace_bytes}")
                return False
            if not self._safe_write_bytes(line_bytes):
                self._dropped_events += 1
                return False

        self._sequence += 1
        self._event_count += 1
        self._buffer.append(event)
        return True

    def buffered_events(self) -> tuple[RuntimeTraceEvent, ...]:
        return tuple(self._buffer)

    def close(self) -> None:
        if self._fh is None:
            return
        fh = self._fh
        self._fh = None
        try:
            fh.flush()
        except OSError as exc:
            self._record_write_failure(exc)
        try:
            fh.close()
        except OSError as exc:
            self._record_write_failure(exc)


def observe_repository_target(
    repo_root: Path,
    target_rel_path: str,
    *,
    authorized: bool = False,
    isolation_provider: IsolationProvider | None = None,
    config: RuntimeObservationConfig | None = None,
) -> RuntimeObservationReport:
    """Fail-closed entrypoint for observing untrusted repository targets.

    Refuses to run when ``authorized`` is False or when no trusted enforced isolation
    provider is configured in ``TRUSTED_ISOLATION_PROVIDERS``. Never falls back to
    host subprocess execution.
    """
    cfg = config or RuntimeObservationConfig(
        approved_roots=(repo_root.resolve(),),
        target_rel_path=target_rel_path,
        provenance="isolated_runtime_observation",
    )
    session_id = uuid.uuid4().hex[:16]
    now_iso = datetime.now(UTC).isoformat()

    if not authorized:
        session = RuntimeObservationSession(
            session_id=session_id,
            repository_id=cfg.repository_id,
            source_revision=cfg.source_revision,
            target_rel_path=target_rel_path,
            language=cfg.language,
            runtime_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            started_at=now_iso,
            ended_at=now_iso,
            execution_status=ObservationExecutionState.AWAITING_AUTHORIZATION.value,
            observation_status=ObservationExecutionState.NOT_REQUESTED.value,
            event_count=0,
            dropped_events=0,
            truncated=False,
            interrupted=False,
            instrumentation="none",
        )
        return RuntimeObservationReport(
            session=session,
            trace_path=None,
            trace_bytes=0,
            events=(),
            validation_report=None,
        )

    try:
        ensure_enforced_isolation(isolation_provider)
    except IsolationUnavailableError:
        session = RuntimeObservationSession(
            session_id=session_id,
            repository_id=cfg.repository_id,
            source_revision=cfg.source_revision,
            target_rel_path=target_rel_path,
            language=cfg.language,
            runtime_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            started_at=now_iso,
            ended_at=now_iso,
            execution_status=ObservationExecutionState.ISOLATION_UNAVAILABLE.value,
            observation_status=ObservationExecutionState.NOT_REQUESTED.value,
            event_count=0,
            dropped_events=0,
            truncated=False,
            interrupted=False,
            instrumentation="none",
        )
        return RuntimeObservationReport(
            session=session,
            trace_path=None,
            trace_bytes=0,
            events=(),
            validation_report=None,
        )

    # Even if a future provider is added to TRUSTED_ISOLATION_PROVIDERS, no host execution
    # backend is implemented in M11.
    session = RuntimeObservationSession(
        session_id=session_id,
        repository_id=cfg.repository_id,
        source_revision=cfg.source_revision,
        target_rel_path=target_rel_path,
        language=cfg.language,
        runtime_version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        started_at=now_iso,
        ended_at=now_iso,
        execution_status=ObservationExecutionState.PROVIDER_REJECTED.value,
        observation_status=ObservationExecutionState.NOT_REQUESTED.value,
        event_count=0,
        dropped_events=0,
        truncated=False,
        interrupted=False,
        instrumentation="none",
    )
    return RuntimeObservationReport(
        session=session,
        trace_path=None,
        trace_bytes=0,
        events=(),
        validation_report=None,
    )


def _compute_sha256_cached(path: Path, cache: dict[Path, str | None]) -> str | None:
    if path in cache:
        return cache[path]
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        digest = None
    cache[path] = digest
    return digest


def _qualname_for_frame(frame: types.FrameType) -> str:
    code = frame.f_code
    name = code.co_qualname if hasattr(code, "co_qualname") else code.co_name
    return name or "<unknown>"


def _resolve_approved_rel(
    filename: str,
    repo_root: Path,
    approved_roots: tuple[Path, ...],
    cache: dict[str, tuple[str, Path] | None] | None = None,
) -> tuple[str, Path] | None:
    if cache is not None and filename in cache:
        return cache[filename]
    if not filename or filename.startswith("<"):
        if cache is not None:
            cache[filename] = None
        return None
    try:
        resolved = Path(filename).resolve()
    except OSError:
        if cache is not None:
            cache[filename] = None
        return None
    result: tuple[str, Path] | None = None
    for root in approved_roots:
        try:
            if resolved.is_relative_to(root) and resolved.is_relative_to(repo_root):
                result = (resolved.relative_to(repo_root).as_posix(), resolved)
                break
        except ValueError:
            continue
    if cache is not None:
        cache[filename] = result
    return result


def _restore_profile_hook(prev_profile: Any) -> None:
    """Restore a previously installed Python profiler hook safely.

    Supports ``None``, ordinary Python callables, and C-extension profilers such as
    ``cProfile.Profile`` (which are re-enabled via ``.enable()`` rather than ``sys.setprofile``).
    """
    if prev_profile is None:
        sys.setprofile(None)
    elif callable(prev_profile):
        sys.setprofile(prev_profile)
    elif hasattr(prev_profile, "enable") and hasattr(prev_profile, "disable"):
        sys.setprofile(None)
        prev_profile.enable()
    else:
        raise TypeError(f"Unsupported previous profile hook type: {type(prev_profile).__name__}")


def _restore_trace_hook(prev_trace: Any) -> None:
    """Restore a previously installed Python trace hook safely."""
    if prev_trace is None or callable(prev_trace):
        sys.settrace(prev_trace)
    else:
        raise TypeError(f"Unsupported previous trace hook type: {type(prev_trace).__name__}")


def observe_python_callable(
    fn: Callable[[], T],
    *,
    repo_root: Path,
    config: RuntimeObservationConfig | None = None,
    output_path: Path | None = None,
    validate_output: bool = True,
) -> tuple[T | None, BaseException | None, RuntimeObservationReport]:
    """Observe a **controlled, trusted synthetic Python callable** via ``sys.setprofile``.

    WARNING: Runs ``fn`` in-process. Intended strictly for trusted synthetic fixtures owned
    by tests — never pass untrusted repository code to this function.
    """
    resolved_root = repo_root.resolve()
    cfg = config or RuntimeObservationConfig(
        approved_roots=(resolved_root,),
        language="python",
        provenance="local_synthetic_observation",
    )
    approved = tuple(r.resolve() for r in (cfg.approved_roots or (resolved_root,)))
    session_id = uuid.uuid4().hex[:16]
    started_at = datetime.now(UTC).isoformat()
    collector = RuntimeEventCollector(session_id, cfg, output_path=output_path)
    sha_cache: dict[Path, str | None] = {}
    path_cache: dict[str, tuple[str, Path] | None] = {}
    observed_frames: list[int] = []
    result_val: T | None = None
    caught_exc: BaseException | None = None
    exec_status = ObservationExecutionState.COMPLETED.value
    cleanup_errors: list[str] = []

    collector.record("session_start", allow_after_truncation=True)

    def _profile(frame: types.FrameType, event: str, arg: Any) -> None:
        if event not in ("call", "return"):
            return
        frame_id = id(frame)

        if event == "return":
            if not observed_frames or frame_id not in observed_frames:
                return
            while observed_frames:
                popped = observed_frames.pop()
                if popped == frame_id:
                    break
            if collector.truncated or collector.write_failed:
                return
            loc = _resolve_approved_rel(
                frame.f_code.co_filename, resolved_root, approved, path_cache
            )
            if loc is None:
                return
            rel_path, abs_path = loc
            collector.record(
                "function_exit",
                file_path=rel_path,
                file_sha256=_compute_sha256_cached(abs_path, sha_cache),
                function=_qualname_for_frame(frame),
                line=frame.f_lineno if frame.f_lineno >= 1 else frame.f_code.co_firstlineno,
                call_depth=len(observed_frames) + 1,
            )
            return

        # event == "call"
        loc = _resolve_approved_rel(frame.f_code.co_filename, resolved_root, approved, path_cache)
        if loc is None:
            return
        if collector.truncated or collector.write_failed:
            collector.record_dropped()
            return
        if len(observed_frames) >= cfg.limits.max_depth:
            collector.record_dropped()
            collector.mark_interrupted()
            collector._trigger_truncation(f"max_depth:{cfg.limits.max_depth}")
            return

        observed_frames.append(frame_id)
        cur_depth = len(observed_frames)
        rel_path, abs_path = loc
        sha = _compute_sha256_cached(abs_path, sha_cache)
        fn_name = _qualname_for_frame(frame)
        def_line = frame.f_code.co_firstlineno

        caller_name: str | None = None
        caller_rel: str | None = None
        caller_sha: str | None = None
        call_site_line: int | None = None
        parent = frame.f_back
        if parent is not None:
            parent_loc = _resolve_approved_rel(
                parent.f_code.co_filename, resolved_root, approved, path_cache
            )
            if parent_loc is not None:
                caller_rel, parent_abs = parent_loc
                caller_sha = _compute_sha256_cached(parent_abs, sha_cache)
                caller_name = _qualname_for_frame(parent)
                call_site_line = parent.f_lineno

        collector.record(
            "function_enter",
            file_path=rel_path,
            file_sha256=sha,
            function=fn_name,
            line=def_line,
            caller=caller_name,
            call_site_line=call_site_line,
            call_depth=cur_depth,
        )
        if caller_name is not None:
            collector.record(
                "call_observed",
                file_path=caller_rel,
                file_sha256=caller_sha,
                function=caller_name,
                callee=fn_name,
                line=call_site_line or def_line,
                call_site_line=call_site_line,
                call_depth=cur_depth,
            )

    def _trace_exc(frame: types.FrameType, event: str, arg: Any) -> Any:
        if event == "exception":
            loc = _resolve_approved_rel(
                frame.f_code.co_filename, resolved_root, approved, path_cache
            )
            if loc is not None and isinstance(arg, tuple) and arg:
                rel_path, abs_path = loc
                exc_cls = arg[0]
                exc_type_name = exc_cls.__name__ if isinstance(exc_cls, type) else "Exception"
                collector.record(
                    "function_exception",
                    file_path=rel_path,
                    file_sha256=_compute_sha256_cached(abs_path, sha_cache),
                    function=_qualname_for_frame(frame),
                    line=frame.f_lineno if frame.f_lineno >= 1 else frame.f_code.co_firstlineno,
                    call_depth=max(1, len(observed_frames)),
                    exception_type=exc_type_name,
                )
        return _trace_exc

    prev_profile = sys.getprofile()
    prev_trace = sys.gettrace()
    try:
        sys.settrace(_trace_exc)
        sys.setprofile(_profile)
        result_val = fn()
    except BaseException as exc:
        caught_exc = exc
        exec_status = ObservationExecutionState.FAILED.value
    finally:
        try:
            _restore_profile_hook(prev_profile)
        except BaseException as exc:
            msg = f"profile_restore:{type(exc).__name__}"
            cleanup_errors.append(msg)
            _LOG.warning("Failed to restore previous profile hook: %s", exc)
        try:
            _restore_trace_hook(prev_trace)
        except BaseException as exc:
            msg = f"trace_restore:{type(exc).__name__}"
            cleanup_errors.append(msg)
            _LOG.warning("Failed to restore previous trace hook: %s", exc)
        try:
            collector.record("session_end", allow_after_truncation=True)
        except BaseException as exc:
            cleanup_errors.append(f"session_end:{type(exc).__name__}")
            _LOG.warning("Failed to record session_end: %s", exc)
        try:
            collector.close()
        except BaseException as exc:
            cleanup_errors.append(f"collector_close:{type(exc).__name__}")
            _LOG.warning("Failed to close runtime event collector: %s", exc)
        observed_frames.clear()

    ended_at = datetime.now(UTC).isoformat()
    if (
        collector.write_failed
        or cleanup_errors
        or (collector.interrupted and not collector.truncated)
    ):
        obs_status = ObservationExecutionState.FAILED.value
    elif collector.truncated:
        obs_status = ObservationExecutionState.OBSERVATION_TRUNCATED.value
    else:
        obs_status = ObservationExecutionState.COMPLETED.value

    validation_report: TraceImportReport | None = None
    if (
        output_path is not None
        and validate_output
        and output_path.is_file()
        and not collector.write_failed
    ):
        validation_report = import_runtime_trace(
            output_path,
            expected_repository=cfg.repository_id,
            expected_revision=cfg.source_revision,
            repo_root=resolved_root,
            trusted_provenance=cfg.provenance,
        )

    session = RuntimeObservationSession(
        session_id=session_id,
        repository_id=cfg.repository_id,
        source_revision=cfg.source_revision,
        target_rel_path=cfg.target_rel_path,
        language=cfg.language,
        runtime_version=(
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
        ),
        started_at=started_at,
        ended_at=ended_at,
        execution_status=exec_status,
        observation_status=obs_status,
        event_count=collector.event_count,
        dropped_events=collector.dropped_events,
        truncated=collector.truncated,
        interrupted=collector.interrupted or bool(cleanup_errors),
        instrumentation="python:sys.setprofile+sys.settrace(exception)",
        trace_schema_version=OBSERVATION_SCHEMA_VERSION,
        truncation_reason=collector.truncation_reason,
        write_failed=collector.write_failed,
        write_error=collector.write_error,
        cleanup_error="; ".join(cleanup_errors) if cleanup_errors else None,
    )
    report = RuntimeObservationReport(
        session=session,
        trace_path=str(output_path).replace("\\", "/") if output_path is not None else None,
        trace_bytes=collector.bytes_written,
        events=collector.buffered_events(),
        validation_report=validation_report,
    )
    return result_val, caught_exc, report


def normalize_trace_for_determinism(
    events: tuple[RuntimeTraceEvent, ...] | list[RuntimeTraceEvent],
) -> list[dict[str, Any]]:
    """Strip nondeterministic timing/thread/session fields for deterministic equivalence tests."""
    ignored = {"timestamp", "monotonic_ns", "thread_id", "trace_id", "event_id"}
    normalized: list[dict[str, Any]] = []
    for ev in sorted(events, key=lambda e: e.sequence if e.sequence is not None else 0):
        data = ev.model_dump(exclude_none=True)
        for key in ignored:
            data.pop(key, None)
        normalized.append(data)
    return normalized


def write_events_jsonl(path: Path, events: tuple[RuntimeTraceEvent, ...]) -> int:
    """Write validated events as JSONL and return total bytes written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(ev.model_dump_json(exclude_none=True) + "\n" for ev in events)
    encoded = text.encode("utf-8")
    path.write_bytes(encoded)
    return len(encoded)


def serialize_session_json(session: RuntimeObservationSession) -> str:
    """Serialize session metadata deterministically."""
    return json.dumps(
        {
            "session_id": session.session_id,
            "repository_id": session.repository_id,
            "source_revision": session.source_revision,
            "target_rel_path": session.target_rel_path,
            "language": session.language,
            "runtime_version": session.runtime_version,
            "started_at": session.started_at,
            "ended_at": session.ended_at,
            "execution_status": session.execution_status,
            "observation_status": session.observation_status,
            "event_count": session.event_count,
            "dropped_events": session.dropped_events,
            "truncated": session.truncated,
            "interrupted": session.interrupted,
            "instrumentation": session.instrumentation,
            "trace_schema_version": session.trace_schema_version,
            "truncation_reason": session.truncation_reason,
            "write_failed": session.write_failed,
            "write_error": session.write_error,
            "cleanup_error": session.cleanup_error,
        },
        indent=2,
    )
