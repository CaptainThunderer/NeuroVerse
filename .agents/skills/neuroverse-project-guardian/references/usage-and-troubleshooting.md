# Usage, Adoption & Troubleshooting Guide

Concise guide for adopting NEUROVERSE Project Guardian in a repository. Detailed rules live in the linked references (loaded only when needed).

## What It Does / Does Not Do

- **Does:** Guide AI coding agents through orientation, scope-drift checks, decision continuity, Git preflight checks, and evidence-based handoffs using lightweight stdlib Python scripts.
- **Does not:** Act as a security sandbox, forcibly block an LLM from ignoring instructions, replace code review/CI/branch protection, or require the `neuroverse` Python library to be installed.

## Install

- **Native clients (Antigravity, OpenAI Codex):** Keep this folder at `.agents/skills/neuroverse-project-guardian/` (canonical path; no copy required).
- **Other clients (Claude Code, Copilot, Cursor, Gemini CLI):**
  ```text
  python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo .
  python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --apply
  python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --verify
  ```
  See [compatibility-matrix.md](compatibility-matrix.md) for verified vs untested status.

## Using With an AI Coding Agent

1. Ask the agent to orient using Project Guardian before editing (or invoke it by name if your client uses explicit activation).
2. Let the agent run `context_check.py` and `git_preflight.py` (read-only).
3. Review scope-drift or decision-conflict notes if raised; you always retain authority to reprioritize explicitly.
4. Approve persistent Git actions (`commit`, `push`, `merge`, `tag`, `release`) explicitly.

## Adopting in an Existing Project

- **Tier 0 (zero-config):** No files required — run `context_check.py` and `git_preflight.py` read-only immediately.
- **Tier 1 (minimal):** Copy `assets/NEUROVERSE.md.template`, `assets/current-state.yaml.template`, and optionally create `.neuroverse/decisions.jsonl`.
- **Tier 2 (standard):** Add `project.yaml`, `roadmap.yaml`, `constraints.yaml`, `permissions.yaml`, and `backlog.yaml` from `assets/`. Replace placeholders only with verified facts; leave unknowns as `"unknown"`.
- **Existing `.neuroverse/history.db`:** Never delete or commit it; see [context-schema.md](context-schema.md#important-coexistence-with-existing-neuroversehistorydb) for `.gitignore` options.

## Configuring Policies

Edit `.neuroverse/permissions.yaml` (`allow`, `confirm`, or `deny` per action). Defaults allow read-only Git, require `confirm` for persistent/remote operations, and `deny` `force_push` and `discard_uncommitted`.

## Troubleshooting

| Symptom | Cause & Fix |
| :--- | :--- |
| `context_check.py` warns `.neuroverse/ is gitignored` | Repo ignores `.neuroverse/` (common when `history.db` exists). Decide explicitly whether to add negated `.gitignore` entries or keep only `NEUROVERSE.md` tracked. |
| `_yaml_lite` parse error (tabs, anchors, duplicate key) | Scripts use a strict minimal YAML subset (no tabs, anchors, block scalars, or duplicate keys). Reformat with spaces and quoted strings or JSON-style inline `[]`/`{}`. |
| `git_preflight.py` reports `SECRET-HINT` on a test fixture | Heuristic regex matched a literal pattern in added lines or untracked files. Inspect the line manually; build dummy test strings dynamically if it is a false positive. |
| `install_adapter.py` says `blocked` (missing manifest) | Destination directory contains unmanaged files. Choose a clean skill folder name so unrelated files are never overwritten. |
| `python3` not found on Windows | Run `python` (or `py -3`) instead. |
| `decision_ledger.py add` didn't write to disk | `add` is dry-run by default; pass `--apply` after reviewing the printed JSON line. |
| `scope_check.py` rejects `--allowed-prefix` | Prefixes must not be empty, `.`, or contain `..` path traversal segments. Pass repo-relative prefixes like `src/` or `.agents/skills/neuroverse-project-guardian/`. |
