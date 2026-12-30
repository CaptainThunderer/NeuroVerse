# Project Guardian Changelog

All notable changes to **NEUROVERSE Project Guardian** are documented in this file.

## [1.2.0] - Unreleased

### Added / Hardened (Consolidated P1 Continuity Hardening)
- **Strict continuity schema validation (`scripts/continuity.py`):** Explicit `SUPPORTED_SCHEMA_VERSIONS = {"1.0"}` checks and full type/relationship validation for `state.json`, `checkpoints/index.json`, and every `cp-XXXX.json` snapshot. Unknown/future versions fail closed instead of silently downgrading or resetting revisions.
- **Safe state & index recovery (`guardian.py recover`):** Dry-run-by-default recovery reconstructing derived `index.json`, `state.json`, and `handoff.md` from independently verified immutable snapshots sorted by numeric revision (`--apply` to rebuild). Malformed `state.json` or `index.json` and orphan snapshots block new checkpoint creation so revisions never reset to `0`.
- **Checkpoint path & ID hardening:** Strict `cp-NNNN` ID format matched to filename and numeric revision, plus symlink/junction and directory-containment enforcement on read, write, recovery, and pruning.
- **Complete secret-redaction coverage:** Centralized `_Redactor` sanitizes every persisted field (including `project`, `decision_refs` topics, `modified_files` paths/reasons, `tests`, `blockers`, `open_questions`, `relevant_files`, and `git.branch`) without modifying original `decisions.jsonl`.
- **Locking & crash safety:** Token-checked stale-lock recovery (explicitly documented as coordinating Guardian metadata writes only, not concurrent source edits) and partial-write reporting (`action: "partial"`, `completed_steps`, `failed_step`).
- **Expanded regression tests:** Added comprehensive P1 test coverage (schema rejection, malformed state/index, orphan/crash recovery, broken chain, hash tamper, traversal, symlink refusal, decision/project redaction, concurrent CAS writers, stale lock, pruning, legacy `.neuroverse/handoff.md` compatibility, `history.db` preservation).
- **Documentation & version alignment:** Unified `SKILL.md`, `references/lifecycle-and-continuity.md`, `references/cross-agent-continuity.md`, `references/competitor-benchmarks.md`, `assets/AGENTS.md.template`, `SECURITY.md`, and `README.md` around `.neuroverse/guardian/` and `metadata.version: "1.2.0"`.

## [1.1.0] - V1.1

### Added
- **Session continuity & checkpoint engine (`scripts/checkpoint.py`):** Dry-run-by-default generator creating bounded (16 KiB), secret-redacted `.neuroverse/handoff.md` checkpoints via atomic writes (`--apply`), with SHA-256 integrity markers (refusing silent overwrites of user edits without `--force`), `HEAD` staleness detection (`--verify`), and separation of verified facts from open/unverified items.
- **Unified Guardian CLI (`scripts/guardian.py`):** Thin stdlib coordinator (`check`, `context`, `scope`, `decisions`, `checkpoint`, `preflight`, `validate`, `install`) emitting standardized 5-status results (`passed`, `failed`, `warning`, `skipped`, `unverified`) with source evidence, exit codes, and next actions.
- **Shared safety helper (`scripts/_io_safe.py`):** Atomic temp-file-and-replace writes (`os.fsync` + `os.replace`) and timeout-bounded subprocess execution.
- **Optional `AGENTS.md` bootstrap:** Added `assets/AGENTS.md.template` and `install_adapter.py --init-agents-md` (dry-run default; never overwrites an existing `AGENTS.md`).
- **Behaviour evaluation suite (`evals/behaviour_evals.json`, `evals/run_evals.py`):** 19 scenarios (10 positive, 9 negative); 18 execute deterministically in CI while 1 model-only scenario stays explicitly labeled `unverified`.
- **Lifecycle & benchmark references:** Added `references/lifecycle-and-continuity.md` (proportional 9-stage lifecycle + 5-status contract) and `references/competitor-benchmarks.md`.
- **Maintainer resources & cross-platform CI:** Added `CONTRIBUTING.md` and `SECURITY.md`; expanded `.github/workflows/guardian-skill.yml` to Ubuntu, Windows, and macOS (Python 3.11, 3.12, plus 3.13 on Ubuntu) with optional `skills-ref` probe and deterministic behaviour evals.

### Improved
- Tightened `SKILL.md` activation description with explicit negative triggers ("Do NOT use for casual questions...") and proportionality guidance.
- Added Git subprocess timeouts (`15s` preflight, `10s` check-ignore), untracked secret scan cap (`2000` files), and atomic ledger appends in `decision_ledger.py`.
- Excluded `evals/` from adapter copies in `install_adapter.py`.
- Added 4 regression tests (23 total) covering checkpoints, unified CLI, `AGENTS.md` bootstrap, and atomic/timeout helpers.

## [1.0.0] - Initial V1

### Added
- Canonical Agent Skill (`.agents/skills/neuroverse-project-guardian/SKILL.md`), MIT `LICENSE`, 9 progressive-disclosure references, 7 stdlib scripts, 8 starter templates, and 19 regression tests.
- Context discovery across Tier 0/1/2 adoption, scope/protected-path checking, append-only decision ledger with cycle/transition validation, lossless `-z` Git preflight with non-leaking heuristic secret detection and placeholder filtering on `generic-secret-assign`, safe idempotent adapter installer (symlink/junction refusal and unmanaged-directory protection), and standalone branch CI.
