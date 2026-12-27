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
MAX_TRACE_BYTES = 10 * 1024 * 1024
MAX_TRACE_EVENTS = 50_000
MAX_FIELD_LEN = 512

KNOWN_EVENT_TYPES: frozenset[str] = frozenset({"call", "return", "data_flow", "http_request"})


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
) -> TraceImportReport:
    """Safely parse and validate a JSONL runtime trace file without executing any code."""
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

    with trace_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            if len(events) >= max_events:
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
            if event.schema_version != TRACE_SCHEMA_VERSION:
                rejected += 1
                warnings.append(
                    f"Line {line_no}: unsupported trace schema_version {event.schema_version!r}."
                )
                continue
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
            if repo_root is not None and event.file_path is not None:
                norm_rel = event.file_path.replace("\\", "/")
                target = repo_root / norm_rel
                if not target.is_file():
                    missing_files.add(norm_rel)
                else:
                    try:
                        raw_bytes = read_bytes_safe(target, 5 * 1024 * 1024)
                    except OSError:
                        raw_bytes = None
                    if raw_bytes is not None:
                        if event.file_sha256 is not None:
                            actual_sha = hashlib.sha256(raw_bytes).hexdigest()
                            if actual_sha != event.file_sha256:
                                stale = True
                        if event.line is not None:
                            file_lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
                            if event.line > len(file_lines):
                                invalid_locations += 1
                                warnings.append(
                                    f"Line {line_no}: location {norm_rel}:{event.line} "
                                    f"is out of range (file has {len(file_lines)} lines)."
                                )
                            elif event.column is not None and event.column > len(
                                file_lines[event.line - 1]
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
        warnings=tuple(warnings),
    )
