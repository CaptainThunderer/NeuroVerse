"""Offline, strictly validated JSONL runtime trace importer.

Never executes repository code or trace content. Rejects path traversal (including Windows
drive-qualified and UNC paths), enforces hard byte/event/field-length limits, checks
repository identity, source revision, file existence, and optional SHA-256 content identity.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from neuroverse.scanner.paths import read_bytes_safe

TRACE_SCHEMA_VERSION = "1.0"
OBSERVATION_SCHEMA_VERSION = "1.1"
SUPPORTED_TRACE_SCHEMA_VERSIONS: frozenset[str] = frozenset(
    {TRACE_SCHEMA_VERSION, OBSERVATION_SCHEMA_VERSION}
)
MAX_TRACE_BYTES = 10 * 1024 * 1024
MAX_TRACE_EVENTS = 50_000
MAX_FIELD_LEN = 512

OBSERVED_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "session_start",
        "function_enter",
        "function_exit",
        "function_exception",
        "call_observed",
        "session_end",
        "observation_truncated",
    }
)
KNOWN_EVENT_TYPES: frozenset[str] = (
    frozenset({"call", "return", "data_flow", "http_request"}) | OBSERVED_EVENT_TYPES
)


class RuntimeTraceEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: str = Field(default=TRACE_SCHEMA_VERSION, max_length=16)
    trace_id: str = Field(min_length=1, max_length=MAX_FIELD_LEN)
    event_id: str = Field(min_length=1, max_length=MAX_FIELD_LEN)
    event_type: str = Field(min_length=1, max_length=64)
    timestamp: str | None = Field(default=None, max_length=64)
    repository_id: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    source_revision: str | None = Field(default=None, max_length=128)
    file_path: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    file_sha256: str | None = Field(default=None, max_length=128)
    function: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    line: int | None = Field(default=None, ge=1)
    column: int | None = Field(default=None, ge=0)
    callee: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    # Additive M11 runtime observation fields (all optional for 1.0 compatibility).
    sequence: int | None = Field(default=None, ge=0)
    monotonic_ns: int | None = Field(default=None, ge=0)
    thread_id: int | None = Field(default=None, ge=0)
    caller: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    call_site_line: int | None = Field(default=None, ge=1)
    call_depth: int | None = Field(default=None, ge=0)
    language: str | None = Field(default=None, max_length=32)
    exception_type: str | None = Field(default=None, max_length=MAX_FIELD_LEN)
    provenance: str | None = Field(default=None, max_length=64)


@dataclass(frozen=True, slots=True)
class TraceImportReport:
    source_path: str
    events: tuple[RuntimeTraceEvent, ...] = ()
    malformed_lines: int = 0
    rejected_events: int = 0
    unknown_event_types: tuple[str, ...] = ()
    stale: bool = False
    incompatible: bool = False
    invalid_locations: int = 0
    missing_files: tuple[str, ...] = ()
    validation_status: str = "valid"  # "valid" | "stale" | "incompatible" | "partial"
    truncated: bool = False
    dropped_events: int = 0
    trace_provenance: str = "external_import"
    warnings: tuple[str, ...] = field(default=())
    note: str = (
        "Runtime traces reflect specific executions only; "
        "absence from a trace does not prove unreachability."
    )


def _is_safe_rel_path(raw: str) -> bool:
    if raw.startswith(("\\\\", "//")):
        return False  # Reject UNC / network paths
    norm = raw.replace("\\", "/")
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        return False  # Reject absolute POSIX & Windows drive-qualified paths
    return ".." not in PurePosixPath(norm).parts


def import_runtime_trace(
    trace_path: Path,
    *,
    expected_repository: str | None = None,
    expected_revision: str | None = None,
    repo_root: Path | None = None,
    max_bytes: int = MAX_TRACE_BYTES,
    max_events: int = MAX_TRACE_EVENTS,
    trusted_provenance: str | None = None,
) -> TraceImportReport:
    """Safely parse and validate a JSONL runtime trace file without executing any code.

    Externally supplied traces always receive ``trace_provenance="external_import"`` unless
    an internal NEUROVERSE observer pipeline explicitly passes ``trusted_provenance``.
    """
    size = trace_path.stat().st_size
    if size > max_bytes:
        raise ValueError(f"Runtime trace file exceeds max size limit ({size} > {max_bytes} bytes).")

    events: list[RuntimeTraceEvent] = []
    warnings: list[str] = []
    unknown_types: set[str] = set()
    missing_files: set[str] = set()
    malformed = 0
    rejected = 0
    invalid_locations = 0
    stale = False
    incompatible = False
    truncated = False
    resolved_repo = repo_root.resolve() if repo_root is not None else None
    # Per-invocation cache: validated norm_rel -> (sha256_hex, line_lengths) | None.
    file_cache: dict[str, tuple[str, list[int]] | None] = {}

    with trace_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            if len(events) >= max_events:
                truncated = True
                warnings.append(
                    f"Reached max_events limit ({max_events}); remaining lines ignored."
                )
                break
            try:
                payload = json.loads(stripped)
                event = RuntimeTraceEvent.model_validate(payload)
            except (json.JSONDecodeError, ValidationError):
                malformed += 1
                continue
            if event.schema_version not in SUPPORTED_TRACE_SCHEMA_VERSIONS:
                rejected += 1
                warnings.append(
                    f"Line {line_no}: unsupported trace schema_version {event.schema_version!r}."
                )
                continue
            if event.event_type == "observation_truncated":
                truncated = True
            if event.file_path is not None and not _is_safe_rel_path(event.file_path):
                rejected += 1
                warnings.append(f"Line {line_no}: rejected unsafe file_path {event.file_path!r}.")
                continue
            if event.event_type not in KNOWN_EVENT_TYPES:
                unknown_types.add(event.event_type)
            if (
                expected_repository is not None
                and event.repository_id is not None
                and event.repository_id != expected_repository
            ):
                incompatible = True
            if (
                expected_revision is not None
                and event.source_revision is not None
                and event.source_revision != expected_revision
            ):
                stale = True
            if resolved_repo is not None and event.file_path is not None:
                norm_rel = event.file_path.replace("\\", "/")
                target = resolved_repo / norm_rel
                try:
                    resolved_target = target.resolve()
                except OSError:
                    rejected += 1
                    warnings.append(
                        f"Line {line_no}: rejected unresolvable file_path {event.file_path!r}."
                    )
                    continue
                if not resolved_target.is_relative_to(resolved_repo):
                    rejected += 1
                    warnings.append(
                        f"Line {line_no}: rejected file_path resolving outside repository root "
                        f"{event.file_path!r}."
                    )
                    continue

                if norm_rel in file_cache:
                    cached = file_cache[norm_rel]
                else:
                    if not resolved_target.is_file():
                        cached = None
                    else:
                        try:
                            raw_bytes = read_bytes_safe(resolved_target, 5 * 1024 * 1024)
                        except OSError:
                            cached = None
                        else:
                            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
                            line_lengths = [
                                len(ln)
                                for ln in raw_bytes.decode("utf-8", errors="replace").splitlines()
                            ]
                            cached = (actual_sha, line_lengths)
                    file_cache[norm_rel] = cached

                if cached is None:
                    missing_files.add(norm_rel)
                else:
                    actual_sha, line_lengths = cached
                    if event.file_sha256 is not None and actual_sha != event.file_sha256:
                        stale = True
                    if event.line is not None:
                        if event.line > len(line_lengths):
                            invalid_locations += 1
                            warnings.append(
                                f"Line {line_no}: location {norm_rel}:{event.line} "
                                f"is out of range (file has {len(line_lengths)} lines)."
                            )
                        elif (
                            event.column is not None and event.column > line_lengths[event.line - 1]
                        ):
                            invalid_locations += 1
                            warnings.append(
                                f"Line {line_no}: column {event.column} exceeds line length "
                                f"at {norm_rel}:{event.line}."
                            )
            events.append(event)

    if incompatible:
        warnings.append(
            f"Trace contains events from a different repository_id "
            f"(expected {expected_repository!r}); marked incompatible."
        )
    if stale:
        warnings.append(
            "Trace contains events whose source_revision or file_sha256 does not match the "
            "current repository; marked stale and must not be merged as current facts."
        )
    if missing_files:
        warnings.append(f"Trace references missing repository file(s): {sorted(missing_files)}.")
    if unknown_types:
        warnings.append(f"Unknown event types observed: {sorted(unknown_types)}.")

    if incompatible:
        v_status = "incompatible"
    elif stale:
        v_status = "stale"
    elif malformed or rejected or unknown_types or missing_files or invalid_locations:
        v_status = "partial"
    else:
        v_status = "valid"
    return TraceImportReport(
        source_path=str(trace_path).replace("\\", "/"),
        events=tuple(events),
        malformed_lines=malformed,
        rejected_events=rejected,
        unknown_event_types=tuple(sorted(unknown_types)),
        stale=stale,
        incompatible=incompatible,
        invalid_locations=invalid_locations,
        missing_files=tuple(sorted(missing_files)),
        validation_status=v_status,
        truncated=truncated,
        trace_provenance=trusted_provenance or "external_import",
        warnings=tuple(warnings),
    )
