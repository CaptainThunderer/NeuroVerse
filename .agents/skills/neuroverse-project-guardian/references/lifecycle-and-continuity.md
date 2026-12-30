# Proportional Development Lifecycle & Session Continuity

Not every request needs the same ceremony. Scale Project Guardian to the size and risk of the task.

## Proportionality Guide

| Task Size / Risk | Required Ceremony |
| :--- | :--- |
| Casual question / explanation / tiny non-code request | **Do not invoke Guardian.** Answer directly. |
| Small isolated fix (1 file, clear intent, no arch/Git mutation) | Run targeted edit + relevant test + brief `git_preflight.py` if preparing changes. |
| Multi-file feature / bugfix on active milestone | Resume (if checkpoint exists) or context check → decision query → bounded edit → test → preflight + scope check. |
| Architectural change / reprioritization / release / multi-agent handoff | Full 9-stage lifecycle below + decision ledger update + verified Guardian checkpoint. |

## The 9-Stage Lifecycle (Primary Workflow: `.neuroverse/guardian/`)

1. **Resume first (if checkpoint exists)** — Run `guardian.py resume --repo .` (reads `.neuroverse/guardian/` + live Git state). Check drift warnings, read **only** `files_to_read`, and do not repeat completed work.
2. **Project orientation (if no checkpoint)** — Run `guardian.py check --repo .`. If uninitialized, stay in Tier 0 or offer minimal `assets/` templates (never invent facts). Optionally preview `AGENTS.md` with `install_adapter.py --init-agents-md --repo .`.
3. **Task classification & scope assessment** — Classify as `on-track`, `adjacent`, `out-of-scope`, `decision-conflict`, or `reprioritization-required`. ([scope-drift.md](scope-drift.md))
4. **Prior decision retrieval** — Run `decision_ledger.py query --repo . --term "<topic>"` before repeating expensive research.
5. **Implementation planning** — Propose the smallest effective change respecting invariants and constraints.
6. **Execution & verification** — Edit strictly within approved scope; run real tests; verify actual exit codes. (Optional read-only `neuroverse` CLI when installed: [python-integration.md](python-integration.md).)
7. **Preview & persist Guardian checkpoint** — Preview `guardian.py checkpoint --repo .` (dry-run default), review, then persist atomically with `--apply --expected-revision <rev>`. If metadata was corrupted or interrupted, reconcile safely with `guardian.py recover --repo .` (dry-run) → `--apply`.
8. **Verify & hand off to incoming agent** — Run `guardian.py verify --repo .`. The incoming agent resumes in a fresh session via `guardian.py resume --repo . --agent <name> --takeover` without needing private transcripts.
9. **Git review & safe completion** — Run `guardian.py check --repo . --allowed-prefix <path>` before requesting explicit confirmation for commit/push/merge/tag/release. Never report an unverified action as complete.

> **Legacy compatibility:** Projects that still have only a standalone `.neuroverse/handoff.md` can verify it with `python scripts/checkpoint.py --verify --repo .`. New workflows should use `.neuroverse/guardian/` via `guardian.py`.

## Standardized 5-Status Reporting Contract

Every `guardian.py check` item reports exactly one status with source evidence:

| Status | Meaning |
| :--- | :--- |
| `passed` | Deterministic check executed and succeeded with evidence. |
| `failed` | Deterministic check executed and found an error/violation/blocker. |
| `warning` | Check succeeded with non-blocking caveats (e.g., stale checkpoint, gitignored dir, cap hit). |
| `skipped` | Check was not applicable (e.g., optional file absent or no scope prefixes passed). |
| `unverified` | Claim or check could not be run in this environment (e.g., external LLM eval or runtime). |
