# Cross-Agent Continuity & Zero-Rediscovery Resume Protocol

> **One project. One verified continuity record. Multiple interchangeable AI agents.**

When a developer switches from one AI coding agent to another (e.g., Antigravity → Codex, Codex → Antigravity, Claude Code → Codex, Cursor → Gemini CLI), the next agent resumes from **verified repository state**, not private vendor transcripts.

Note: Switching agents is still developer-initiated — Project Guardian does not claim automatic cross-vendor session switching or private transcript access.

## Dedicated Namespace (`.neuroverse/guardian/`)

Coexists safely alongside durable Layer A files (`NEUROVERSE.md`, `.neuroverse/*.yaml`, `.neuroverse/decisions.jsonl`) and never touches `.neuroverse/history.db`:

```text
.neuroverse/guardian/
├── state.json            # Active task_id, monotonic revision, advisory session_owner, latest_checkpoint
├── handoff.md            # Generated human-readable handoff (<= 16 KiB, SHA-256 marker)
├── .lock                 # Short-lived exclusive write lock (30s stale recovery)
└── checkpoints/
    ├── index.json        # Bounded index (max 20 checkpoints retained)
    ├── cp-0001.json      # Immutable checkpoint snapshot (prev_checkpoint: null)
    └── cp-0002.json      # Immutable checkpoint snapshot (prev_checkpoint: "cp-0001")
```

## Unified CLI Commands

```powershell
# Save checkpoint (dry-run by default; pass --apply to persist)
python scripts/guardian.py checkpoint --repo . --agent antigravity `
  --task-id task-auth-fix --goal "Fix token refresh race" --milestone "M2" `
  --completed "Added mutex" --unfinished "Add retry test" `
  --modified "src/auth.py:guard refresh" --test "pytest tests/auth => 12 passed" `
  --next-action "Add expired-token retry test in tests/test_auth.py" `
  --ref "src/auth.py" --ref "tests/test_auth.py" --expected-revision 0 --apply

# Resume in a brand-new agent session (zero prior chat needed)
python scripts/guardian.py resume --repo . --agent codex --takeover

# Render (or safely refresh with --apply) human-readable handoff.md
python scripts/guardian.py handoff --repo .

# Verify state, checkpoints, handoff integrity, secrets, and Git drift
python scripts/guardian.py verify --repo .
```

All four commands support `--json`.

## Resume Protocol (Zero Rediscovery)

1. Discover `.agents/skills/neuroverse-project-guardian/SKILL.md`.
2. Run `guardian.py resume --repo .` (reads `.neuroverse/guardian/` + live Git status/branch/HEAD/changed files).
3. Check `drift` and `warnings` (branch change, moved `HEAD`, unexpected dirty files, recovered earlier checkpoint).
4. Read **only** `files_to_read` (`handoff.md` + task-relevant files). Do **not** perform broad repository rescans by default.
5. Execute `next_action` without repeating `completed_items`.
6. If `.neuroverse/guardian/` is missing or all checkpoints are corrupt, fall back proportionately to `guardian.py context` and `guardian.py preflight`.

## Shared State Integrity

- **Schema versioned:** `schema_version: "1.0"` on `state.json`, `index.json`, and every `cp-XXXX.json`.
- **Compare-and-swap (CAS):** `--expected-revision N` blocks stale writers from silently overwriting newer checkpoints (`action: "conflict"`).
- **Exclusive advisory lock:** `O_CREAT | O_EXCL` `.lock` file with 30-second stale-lock recovery prevents concurrent write interleaving.
- **Atomic writes & bounded history:** `atomic_write_text` (`fsync` + `os.replace`) for every file; history pruned to `MAX_CHECKPOINTS = 20`.
- **Crash recovery:** If the newest checkpoint is corrupted or missing, `resume` / `verify` walks backward through `index.json` to recover the most recent valid snapshot and reports a warning.
- **Secret redaction:** Every text field is checked against `git_preflight._match_secret_label` before persistence; raw credentials are never saved.
- **Advisory ownership:** `session_owner` tracks the active agent; incoming agents take over explicitly via `--agent <name> --takeover`.
