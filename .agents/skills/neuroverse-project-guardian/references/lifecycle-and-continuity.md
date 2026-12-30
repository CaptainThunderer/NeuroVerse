# Proportional Development Lifecycle & Session Continuity

Not every request needs the same ceremony. Scale Project Guardian to the size and risk of the task.

## Proportionality Guide

| Task Size / Risk | Required Ceremony |
| :--- | :--- |
| Casual question / explanation / tiny non-code request | **Do not invoke Guardian.** Answer directly. |
| Small isolated fix (1 file, clear intent, no arch/Git mutation) | Run targeted edit + relevant test + brief `git_preflight.py` if preparing changes. |
| Multi-file feature / bugfix on active milestone | Context check → decision query → bounded edit → test → preflight + scope check. |
| Architectural change / reprioritization / release / multi-agent handoff | Full 9-stage lifecycle below + decision ledger update + verified checkpoint. |

## The 9-Stage Lifecycle

1. **Project bootstrap** — Check `context_check.py --repo .`. If uninitialized, stay in Tier 0 or offer minimal `assets/` templates (never invent facts). Optionally preview `AGENTS.md` with `install_adapter.py --init-agents-md --repo .`.
2. **Session start & context discovery** — Run `guardian.py check --repo .`. Read `NEUROVERSE.md`, `.neuroverse/handoff.md` (if present and not stale), and only task-relevant `.neuroverse/*` files.
3. **Task classification & scope assessment** — Classify as `on-track`, `adjacent`, `out-of-scope`, `decision-conflict`, or `reprioritization-required`. ([scope-drift.md](scope-drift.md))
4. **Prior decision retrieval** — Run `decision_ledger.py query --repo . --term "<topic>"` before repeating expensive research.
5. **Implementation planning** — Propose the smallest effective change respecting invariants and constraints.
6. **Execution & verification** — Edit strictly within approved scope; run real tests; verify actual exit codes. (Optional read-only `neuroverse` CLI when installed: [python-integration.md](python-integration.md).)
7. **Project checkpoint** — For paused or multi-step work, preview `checkpoint.py --repo .`, review, then write `.neuroverse/handoff.md` with `--apply` (atomic, bounded to 16 KiB, secret-redacted, refuses overwriting user edits without `--force`).
8. **Agent handoff** — Next session reads `.neuroverse/handoff.md`, runs `checkpoint.py --verify --repo .` (checks integrity marker, size, secrets, and `HEAD` staleness), and resumes without re-scanning the entire repository.
9. **Git review & safe completion** — Run `guardian.py check --repo . --allowed-prefix <path>` before requesting confirmation for commit/push/merge/tag/release. Never report an unverified action as complete.

## Standardized 5-Status Reporting Contract

Every `guardian.py check` item reports exactly one status with source evidence:

| Status | Meaning |
| :--- | :--- |
| `passed` | Deterministic check executed and succeeded with evidence. |
| `failed` | Deterministic check executed and found an error/violation/blocker. |
| `warning` | Check succeeded with non-blocking caveats (e.g., stale handoff, gitignored dir, cap hit). |
| `skipped` | Check was not applicable (e.g., optional file absent or no scope prefixes passed). |
| `unverified` | Claim or check could not be run in this environment (e.g., external LLM eval or runtime). |
