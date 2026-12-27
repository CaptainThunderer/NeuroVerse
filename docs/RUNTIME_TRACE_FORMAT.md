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
- `neuroverse trace --file <jsonl> [--expected-rev REV] [--json]`
