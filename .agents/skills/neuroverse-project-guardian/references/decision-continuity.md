# Decision Continuity & Ledger

The decision ledger prevents repeating expensive research and distinguishes genuinely changed conditions from recycled rejected ideas.

## Storage Format

Path: `.neuroverse/decisions.jsonl` (UTF-8, line-delimited JSON — one object per non-empty line).

Why JSONL?
- Zero parsing dependencies (Python `json` stdlib).
- Append-friendly, minimal Git diff noise across agents.
- Safe line-by-line querying without loading entire project history into context.

## Record Schema

| Field | Required | Type | Description |
| :--- | :--- | :--- | :--- |
| `id` | Yes | string | Unique stable identifier (e.g., `DEC-0001`). |
| `topic` | Yes | string | Concise topic/subject searchable by keyword. |
| `status` | Yes | enum | `accepted`, `rejected`, `deferred`, or `superseded`. |
| `rationale` | Yes | string | Concrete reason for the decision. |
| `evidence` | Yes | list[string] | Source references, benchmarks, doc links, test outputs, or commit refs. |
| `date` | Yes | string | ISO-8601 date (`YYYY-MM-DD`) or `"unknown"`. |
| `commit` | No | string | Git commit SHA reference (if applicable). |
| `reconsider_when` | Yes | list[string] | Concrete conditions that justify revisiting this decision. |
| `supersedes` | No | string | Prior decision ID replaced by this record. |
| `superseded_by` | No | string | Newer decision ID that replaces this record (when `status` is `superseded`). |
| `tags` | No | list[string] | Optional lowercase tags for narrow filtering. |

See [../assets/decisions.jsonl.example](../assets/decisions.jsonl.example) for an illustrative record.

## Re-Research Gate (Before Expensive Investigation)

1. Query first:
   ```text
   python scripts/decision_ledger.py query --repo . --term "<keyword>"
   ```
2. If a matching record exists:
   - **`accepted`**: Honor it unless the user asks to revisit or a `reconsider_when` condition is met.
   - **`rejected`**: Do **not** silently re-evaluate or re-propose. Check every `reconsider_when` condition:
     - **None met** → Cite the decision ID and rationale; stop re-researching unless the user overrides.
     - **One or more demonstrably met** → State *which* condition changed and provide evidence before recommending reconsideration.
   - **`deferred`**: Check whether the deferral trigger (milestone/dependency/metric) has arrived.
   - **`superseded`**: Follow `superseded_by` to the current active decision.
3. If no matching record exists: run targeted investigation and offer to append a new record once decided.

## Updating the Ledger

- Prefer **strictly append-only** updates so historical records are never rewritten or discarded.
- Validation enforces: unique IDs (`^[A-Za-z0-9][A-Za-z0-9._-]*$`), non-empty `topic`/`rationale`, valid status, ISO `YYYY-MM-DD` (or `"unknown"`) `date`, 7–40 hex `commit` (or `"unknown"`), non-empty string lists for `evidence`/`reconsider_when`/`tags`, no self-supersession, and valid cross-record `supersedes`/`superseded_by` references.
- When reversing or updating a decision, append a new record (e.g., `DEC-0012`) with `"supersedes": "DEC-0003"`. `decision_ledger.py list` and `query` automatically annotate prior records with `[superseded-by: DEC-0012]` without modifying earlier lines.
- Never invent evidence, dates, or commit SHAs.
- `scripts/decision_ledger.py add` previews by default and writes **only** when passed `--apply`. Required flags: `--id`, `--topic`, `--status`, and `--rationale`.

### Illustrative Append-Only Example (Placeholders Only)

```text
# 1. Preview first (dry run — does not modify disk)
python scripts/decision_ledger.py add --repo . \
  --id DEC-XXXX \
  --topic "Illustrative topic placeholder" \
  --status accepted \
  --rationale "Replace with verified rationale" \
  --evidence "path/or/reference" \
  --reconsider-when "Concrete condition justifying reconsideration"

# 2. Review the printed JSON line, then append explicitly with --apply
python scripts/decision_ledger.py add --repo . \
  --id DEC-XXXX \
  --topic "Illustrative topic placeholder" \
  --status accepted \
  --rationale "Replace with verified rationale" \
  --evidence "path/or/reference" \
  --reconsider-when "Concrete condition justifying reconsideration" \
  --apply

# 3. Validate ledger integrity or list all recorded entries
python scripts/decision_ledger.py validate --repo .
python scripts/decision_ledger.py list --repo .
```

Optional flags for `add`: `--file`, `--date` (ISO `YYYY-MM-DD` or `unknown`), `--commit`, `--supersedes`, `--superseded-by`, and `--tag` (repeatable).
