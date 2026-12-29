# Project Guardian Changelog

All notable changes to **NEUROVERSE Project Guardian** are documented in this file.

## [1.0.0] - Initial V1

### Added
- **Canonical Agent Skill (`agentskills.io`):** Concise 66-line `.agents/skills/neuroverse-project-guardian/SKILL.md` (`metadata.version: "1.0.0"`, `standard: agentskills-v1`) with MIT `LICENSE`, 9 progressive-disclosure references, 7 dependency-free Python 3.11+ stdlib scripts, 8 starter templates/examples, and 19 regression tests.
- **Project Context & Adoption Tiers:** Minimal `NEUROVERSE.md` and optional `.neuroverse/*` templates supporting Tier 0 (zero-config), Tier 1 (minimal), and Tier 2 (standard) adoption, explicit `unknown`/`unverified` sentinels, UTF-8 BOM safety, and `.gitignore` / `.neuroverse/history.db` coexistence warnings.
- **Scope & Protected-Path Validation:** Five-category drift rubric (`on-track`, `adjacent`, `out-of-scope`, `decision-conflict`, `reprioritization-required`) and deterministic `scope_check.py` with segment-boundary matching, traversal/absolute-path rejection, `--case-insensitive` mode, and symlink-escape detection.
- **Append-Only Decision Ledger:** `decision_ledger.py` supporting `validate`, `list`, `query`, and dry-run-by-default `add` (`--apply` required to write), enforcing unique IDs, ISO-8601 dates, hex commit SHAs, non-empty string lists, cycle detection, status-transition checks, and `[superseded-by: ...]` query annotations.
- **Git Preflight & Secret/Artifact Checks:** `git_preflight.py` using lossless NUL-delimited (`-z`) status parsing (spaces, Unicode, renames), unborn-HEAD scanning, divergence detection, `--release-check` gating, sensitive-file detection (`.env`, `.pem`, `.key`, `.p12`, `.pfx`, `.git-credentials`), non-leaking heuristic secret patterns (AWS, GitHub, fine-grained GitHub, OpenAI, private keys, generic secret assignments), and placeholder filtering scoped strictly to `generic-secret-assign`.
- **Safe, Idempotent Agent Adapter Installer:** `install_adapter.py` with dry-run default, SHA-256 manifest verification (`missing`, `mismatched`, `extra`), idempotent re-install (`up-to-date`), symlink/Windows-junction refusal, plain-file target refusal, and protection of unmanaged directories and unrelated user files.
- **Standalone Distribution Branch & CI:** Cleaned `feature/project-guardian-agent-skill` into a self-contained downloadable skill repository with root `README.md`, `CHANGELOG.md`, `LICENSE`, lightweight `.gitignore`, and `.github/workflows/guardian-skill.yml`.
- **Validation & Tests:** `validate_skill.py` (checking frontmatter, relative links, fenced code exclusion, and YAML/JSONL assets) plus 19 isolated `unittest` regression tests in `.agents/skills/neuroverse-project-guardian/tests/test_project_guardian.py`.

### Compatibility
- **Google Antigravity:** Live verified via native `.agents/skills/` discovery.
- **OpenAI Codex:** Specification-based compatibility (official `.agents/skills/` path confirmed; live runtime verification pending).
- **Claude Code, Cursor, GitHub Copilot, Gemini CLI:** Adapter validation completed; live external runtime verification pending.
