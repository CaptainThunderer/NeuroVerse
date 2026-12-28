# Runtime Trace Format & Ingestion (`JSONL`)

**Status:** Unreleased development on `feat/2.2-accuracy-reliability`.

## Guarantees
- Offline import only; **never** executes target-repository code or trace payloads.
- Rejects pickle/executable formats, path traversal (`..`, absolute paths), and unsupported `schema_version` values.
- Hard limits: `MAX_TRACE_BYTES = 10 MB`, `MAX_TRACE_EVENTS = 50_000`, `MAX_FIELD_LEN = 512`.
- Flags `stale=True` when any event's `source_revision` mismatches `expected_revision`.
- Absence from a trace never proves a function or edge is unreachable.

## Event Schema (`schema_version = "1.0"`)
Each JSONL line is validated against `RuntimeTraceEvent` (`frozen=True, extra="forbid"`):
- Required: `trace_id`, `event_id`, `event_type` (`call`, `return`, `data_flow`, `http_request`)
- Optional: `schema_version`, `timestamp`, `repository_id`, `source_revision`, `file_path`, `file_sha256`, `function`, `line`, `column`, `callee`

## Line & Column Convention
- `line` is **1-based** (`ge=1`). On an empty file (`0` lines), any `line >= 1` is flagged as invalid (`invalid_locations += 1`, `validation_status = "partial"`).
- `column` is a **0-based Unicode character offset** (`ge=0`) on decoded UTF-8 text. **Note:** this is **distinct** from Python `ast.AST.col_offset` / `end_col_offset`, which are **UTF-8 byte offsets** — convert via `len(line[:char_col].encode("utf-8"))` when comparing trace columns with Python AST offsets.
- Line endings (`LF` and `CRLF`) are normalized via `str.splitlines()` before bounds checking, so `column == len(line)` is the valid end-of-line position.
- When `file_sha256` is omitted on an event, content identity is **unverified** (presence in a file alone does not prove the event matches the current version).

## Public API & CLI
- `Project.import_runtime_trace(path, expected_revision=None)`
- `Project.runtime_capabilities()` — honest capability discovery (reports `execution_available=False` when `TRUSTED_ISOLATION_PROVIDERS` is empty)
- `Project.correlate_runtime_trace(path, expected_revision=None)` — correlates validated events against static graph functions (`both`, `static_only`, `runtime_only`, `ambiguous`, `unresolved`)
- `neuroverse trace --file <jsonl> [--expected-rev REV] [--json]`

## M11 Runtime Observation Schema (`schema_version = "1.1"`, Additive)
Existing `1.0` traces remain fully supported. Schema `1.1` adds optional observation fields (`sequence`, `monotonic_ns`, `thread_id`, `caller`, `call_site_line`, `call_depth`, `language`, `exception_type`, `provenance`) and event types (`session_start`, `function_enter`, `function_exit`, `function_exception`, `call_observed`, `session_end`, `observation_truncated`).

- **Privacy by default:** Raw argument values, return values, local variables, environment variables, headers, and full exception messages are **never** captured by `RuntimeEventCollector` / `observe_python_callable`; string fields pass through `redact_secrets()` and length truncation before buffering or disk writes.
- **Bounds (`RuntimeObservationLimits`):** `max_events=10_000` (cap `50_000`, **hard total cap across all events including `session_start`, `observation_truncated`, and `session_end`**; when `max_events >= 2`, the final slot is reserved for `observation_truncated` so persisted JSONL carries the marker), `max_trace_bytes=5 MB` (cap `10 MB`, hard persistence bound across all written events), `max_field_len=512`, `max_depth=128`, `max_duration_seconds=10.0`, `max_buffer_events=1_000`. When `max_events` is exhausted, further events (including markers if no slot remains) are dropped, `dropped_events` is incremented, and `truncated=True` is set on the session report.
- **Provenance:** Externally supplied JSONL files always receive `trace_provenance="external_import"` unless an internal observer explicitly supplies `trusted_provenance`.
- **Execution safety:** Untrusted repository targets fail closed (`observe_repository_target` returns `isolation_unavailable`) while `TRUSTED_ISOLATION_PROVIDERS` is empty. The `sys.setprofile` Python observer is intended strictly for controlled synthetic fixtures owned by tests.
- **Known Python prototype limitations:** Observes Python frames only; C-extension calls, native code, async task lineage, thread-crossing correlation, and frames without source files are excluded or incomplete.
