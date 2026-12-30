# NEUROVERSE Project Guardian

**Project Integrity, Context Continuity & Git Governance for AI Coding Agents.**

[![Guardian Skill CI](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml/badge.svg?branch=feature/project-guardian-agent-skill)](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml)
[![Agent Skills Spec](https://img.shields.io/badge/standard-Agent%20Skills-blue)](https://agentskills.io/specification)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

AI coding agents build fast — and frequently drift off-milestone, re-debate rejected decisions, skip verification, or lose context between sessions. **NEUROVERSE Project Guardian** (`V1.1`, `metadata.version: "1.1.0"`) is a portable, zero-dependency [Agent Skill](https://agentskills.io/specification) that keeps your project's intent, decisions, handoffs, and Git safety intact across sessions and compatible agents.

> This branch (`feature/project-guardian-agent-skill`) is a **standalone, downloadable Agent Skill distribution**, independent of the NEUROVERSE Python library (`python-library` branch).

---

## Quick Start (Cross-Agent Resume & Existing Repository)

```powershell
# 1. Switch agents without rediscovery: resume from .neuroverse/guardian/
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py resume --repo . --agent codex --takeover

# 2. Save a revision-checked checkpoint before pausing or switching agents (dry-run; add --apply)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py checkpoint --repo . `
  --agent antigravity --task-id task-auth --goal "Fix token refresh" `
  --completed "Added lock" --unfinished "Add retry test" `
  --modified "src/auth.py:guard refresh" --test "pytest => 12 passed" `
  --next-action "Add retry test in tests/test_auth.py" --ref "src/auth.py"

# 3. Verify continuity state, handoff integrity, and Git drift
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py verify --repo .

# 4. Run coordinated read-only checks (context, Git preflight, ledger, continuity)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py check --repo .
```

Every `guardian.py check` item reports a standardized status: `passed`, `failed`, `warning`, `skipped`, or `unverified` (`--json` supported). See [Cross-Agent Continuity Protocol](.agents/skills/neuroverse-project-guardian/references/cross-agent-continuity.md) for the `.neuroverse/guardian/` format, CAS conflict handling, and crash recovery.

---

## Architecture (Three Layers + Optional Intelligence)

```text
Layer A — Project Context         NEUROVERSE.md + optional .neuroverse/* (Tier 0 / 1 / 2; never fabricated)
Layer B — Agent Skill             .agents/skills/neuroverse-project-guardian/SKILL.md + on-demand references/
Layer C — Deterministic Scripts   Python 3.11+ stdlib CLI (guardian.py, checkpoint.py, git_preflight.py, ...)
Optional — NEUROVERSE CLI         Read-only scan/analyze/diff-impact/deps/routes/taint when installed
```

Canonical discovery path: `.agents/skills/neuroverse-project-guardian/SKILL.md`.

---

## Installation

Requires **Git** and **Python 3.11+** (stdlib only — zero external packages).

### Option A: GitHub Branch ZIP

Download: `https://github.com/CaptainThunderer/NeuroVerse/archive/refs/heads/feature/project-guardian-agent-skill.zip`

Extract and copy `NeuroVerse-feature-project-guardian-agent-skill/.agents/skills/neuroverse-project-guardian/` into `<your-project>/.agents/skills/neuroverse-project-guardian/`.

### Option B: Git Clone

```powershell
git clone --depth 1 --single-branch `
  --branch feature/project-guardian-agent-skill `
  https://github.com/CaptainThunderer/NeuroVerse.git neuroverse-guardian

$dest = "C:\path\to\your-project\.agents\skills"
New-Item -ItemType Directory -Path $dest -Force | Out-Null
Copy-Item -Recurse -Path "neuroverse-guardian\.agents\skills\neuroverse-project-guardian" -Destination $dest
```

### Option C: Skills CLI (`vercel-labs/skills`)

> **Important:** The repository default branch is `python-library`. Do **not** run an unpinned `npx skills add CaptainThunderer/NeuroVerse` command until a dedicated tag or separate repository exists.

Once a dedicated skill tag is published (e.g., `neuroverse-project-guardian-v1.1.0`), the intended pinned command is:

```bash
npx skills add CaptainThunderer/NeuroVerse@neuroverse-project-guardian-v1.1.0 --skill neuroverse-project-guardian
```

*(Note: A dedicated standalone GitHub repository for Project Guardian would eliminate default-branch ambiguity and enable direct unpinned `npx skills add` + `skills.sh` listing.)*

### Optional Adapter Install & `AGENTS.md` Bootstrap

```powershell
# Copy canonical skill for client-specific paths (claude, copilot, cursor, gemini)
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo .
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --apply
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --verify

# Preview or create optional AGENTS.md bootstrap (never overwrites existing AGENTS.md)
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --init-agents-md --repo .
```

---

## Bundled Scripts

| Script | Purpose |
| :--- | :--- |
| [guardian.py](.agents/skills/neuroverse-project-guardian/scripts/guardian.py) | Unified CLI (`resume`, `checkpoint`, `handoff`, `verify`, `check`, `context`, `scope`, `decisions`, `preflight`, `validate`, `install`). |
| [continuity.py](.agents/skills/neuroverse-project-guardian/scripts/continuity.py) | Revision-checked cross-agent continuity engine under `.neuroverse/guardian/` (CAS, lock, pruning, recovery, redaction). |
| [checkpoint.py](.agents/skills/neuroverse-project-guardian/scripts/checkpoint.py) | Bounded (16 KiB), secret-redacted session handoff generator (`dry-run` / atomic `--apply` / `--verify` staleness & integrity). |
| [context_check.py](.agents/skills/neuroverse-project-guardian/scripts/context_check.py) | Context presence, schema validity, `unknown`/`unverified` markers, `.gitignore` coexistence warnings. |
| [git_preflight.py](.agents/skills/neuroverse-project-guardian/scripts/git_preflight.py) | Lossless `-z` Git status, divergence, secret/artifact heuristics, timeouts, `--release-check` gating. |
| [scope_check.py](.agents/skills/neuroverse-project-guardian/scripts/scope_check.py) | Segment-boundary prefix check blocking collisions, traversal, absolute paths, and symlink escapes. |
| [decision_ledger.py](.agents/skills/neuroverse-project-guardian/scripts/decision_ledger.py) | Append-only JSONL ledger (`validate`, `list`, `query`, dry-run/atomic `add --apply`, cycle & transition checks). |
| [validate_skill.py](.agents/skills/neuroverse-project-guardian/scripts/validate_skill.py) | Validates `SKILL.md` frontmatter, directory name match, relative links, and YAML/JSONL templates. |
| [install_adapter.py](.agents/skills/neuroverse-project-guardian/scripts/install_adapter.py) | Safe idempotent adapter installer (excludes `tests/` & `evals/`) + opt-in `--init-agents-md`. |
| [_yaml_lite.py](.agents/skills/neuroverse-project-guardian/scripts/_yaml_lite.py) | Strict BOM-safe minimal YAML subset parser (rejects tabs, anchors, duplicate keys). |
| [_io_safe.py](.agents/skills/neuroverse-project-guardian/scripts/_io_safe.py) | Atomic temp-file-replace writes and timeout-bounded subprocess helper. |

---

## Agent Compatibility

| Platform | Discovery / Install | Status |
| :--- | :--- | :--- |
| **Google Antigravity** | Native `.agents/skills/neuroverse-project-guardian/` | **Live verified** |
| **OpenAI Codex** | Native `.agents/skills/neuroverse-project-guardian/` | **Specification-based compatibility** (runtime not live-tested here) |
| **Claude Code, Cursor, GitHub Copilot, Gemini CLI** | `install_adapter.py --agent <name> --repo . --apply` | **Adapter validation only** (live external runtimes pending) |
| **Other Agent Skills clients** | `install_adapter.py --target-dir <path> --apply` | **Not yet verified** |

---

## Security & Limitations

- Procedural guidance + deterministic scripts — **not** an OS security sandbox or LLM enforcement mechanism.
- Heuristic secret scanning only (never prints raw matched values); placeholder filter applies strictly to `generic-secret-assign`.
- Not a standalone SAST or CVE scanner (use optional `neuroverse` CLI for deep static/security analysis).
- Strict YAML subset rejects tabs, anchors, tags, duplicate keys, and complex block scalars.
- Model-based behaviour evals remain `unverified` without a live LLM evaluation harness.
- Official `skills-ref` CLI is probed optionally in CI with `validate_skill.py` as fallback.

See [SECURITY.md](SECURITY.md) for the full trust model and reporting policy.

---

## Validation & Evaluations

```powershell
python .agents/skills/neuroverse-project-guardian/scripts/validate_skill.py
python -m unittest discover -s ".agents/skills/neuroverse-project-guardian/tests" -v
python .agents/skills/neuroverse-project-guardian/evals/run_evals.py
```

Cross-platform CI runs on **Ubuntu, Windows, and macOS** (Python `3.11`, `3.12`, plus `3.13` on Ubuntu) via [guardian-skill.yml](.github/workflows/guardian-skill.yml).

---

## Documentation

- [SKILL.md](.agents/skills/neuroverse-project-guardian/SKILL.md) — Canonical skill instructions
- [Cross-Agent Continuity Protocol](.agents/skills/neuroverse-project-guardian/references/cross-agent-continuity.md)
- [Lifecycle & Continuity](.agents/skills/neuroverse-project-guardian/references/lifecycle-and-continuity.md)
- [Usage, Adoption & Troubleshooting](.agents/skills/neuroverse-project-guardian/references/usage-and-troubleshooting.md)
- [Architecture & Trust Model](.agents/skills/neuroverse-project-guardian/references/architecture.md)
- [Context Schema](.agents/skills/neuroverse-project-guardian/references/context-schema.md)
- [Scope-Drift Detection](.agents/skills/neuroverse-project-guardian/references/scope-drift.md)
- [Decision Continuity](.agents/skills/neuroverse-project-guardian/references/decision-continuity.md)
- [Git Governance](.agents/skills/neuroverse-project-guardian/references/git-governance.md)
- [Competitor Benchmarks](.agents/skills/neuroverse-project-guardian/references/competitor-benchmarks.md)
- [Compatibility Matrix](.agents/skills/neuroverse-project-guardian/references/compatibility-matrix.md)
- [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md) · [LICENSE](LICENSE)
