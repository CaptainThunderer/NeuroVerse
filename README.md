# NEUROVERSE Project Guardian V1

**Project Integrity, Context Continuity & Git Governance for AI Coding Agents.**

[![Guardian Skill CI](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml/badge.svg?branch=feature/project-guardian-agent-skill)](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml)
[![Agent Skills Spec](https://img.shields.io/badge/standard-Agent%20Skills-blue)](https://agentskills.io/specification)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**NEUROVERSE Project Guardian V1** (`metadata.version: "1.0.0"`) is a portable, dependency-free [Agent Skills](https://agentskills.io/specification) package that helps AI coding agents understand your project, stay aligned with approved milestones and decisions, verify Git integrity, and complete work with evidence.

This branch (`feature/project-guardian-agent-skill`) is a **standalone, downloadable Agent Skill distribution**. It is maintained independently of the NEUROVERSE Python library (`python-library` branch) and is not intended to be merged back into it.

---

## Key Features

| Capability | What It Does |
| :--- | :--- |
| **Project Context Discovery** | Discovers `NEUROVERSE.md` and optional `.neuroverse/*` context files across Tier 0 (zero-config), Tier 1 (minimal), and Tier 2 (standard) adoption — without inventing missing facts. |
| **Scope & Protected-Path Awareness** | Classifies tasks (`on-track`, `adjacent`, `out-of-scope`, `decision-conflict`, `reprioritization-required`) and deterministically flags changed files outside allowed prefixes or inside protected paths. |
| **Append-Only Decision Ledger** | Validates and queries `.neuroverse/decisions.jsonl` (`accepted`, `rejected`, `deferred`, `superseded`) with duplicate-ID, ISO-date, hex-SHA, cycle, and status-transition checks plus dry-run preview before `--apply`. |
| **Git Preflight Checks** | Lossless NUL-delimited (`-z`) Git status parsing (spaces, Unicode, renames), unborn-HEAD checks, upstream divergence detection, and `--release-check` gating. |
| **Secret & Sensitive-Artifact Detection** | Flags `.env`, private key headers, AWS/GitHub/fine-grained-GitHub/OpenAI tokens, generic secret assignments (filtering obvious placeholders without echoing raw values), and sensitive/generated filenames. |
| **Safe Commit & Push Governance** | Allows read-only Git inspection by default; requires explicit approval for persistent/remote operations; denies `force_push` and `discard_uncommitted` by default. |
| **Idempotent Agent Adapters** | Installs canonical copies to other client paths with dry-run default, SHA-256 manifest drift detection (`missing`, `mismatched`, `extra`), symlink/Windows-junction refusal, and unmanaged-directory protection. |
| **Efficient Agent Handoffs** | Concise 66-line `SKILL.md` with progressive-disclosure references, targeted queries, and structured factual handoff summaries. |
| **Optional NEUROVERSE Integration** | Works completely standalone using Python 3.11+ stdlib; optionally invokes read-only `neuroverse` CLI commands when installed. |

---

## Architecture

Project Guardian is organized into three integrated layers plus an optional intelligence integration:

```text
Layer A — Project Context (Source of Truth)
  NEUROVERSE.md + optional .neuroverse/*.yaml & decisions.jsonl
  Vision, milestones, constraints, decisions, state, policies, backlog

Layer B — Project Guardian Agent Skill (Procedural Guidance)
  .agents/skills/neuroverse-project-guardian/SKILL.md + on-demand references/ & assets/
  Orientation, scope-drift rubric, decision continuity, handoffs

Layer C — Git Integrity & Governance (Deterministic Verification)
  Zero-dependency Python 3.11+ stdlib scripts/
  Context check, Git preflight, scope check, ledger check, validator, adapter installer

Optional — NEUROVERSE Python Intelligence (No Hard Dependency)
  Read-only neuroverse CLI/API when installed (scan, analyze, diff-impact, deps, routes, dataflow, taint)
```

Canonical skill discovery path:

```text
.agents/skills/neuroverse-project-guardian/SKILL.md
```

---

## Installation

Requires **Git** and **Python 3.11+** (standard library only) to run the bundled helper scripts. No external Python packages are required.

### Option A: GitHub ZIP Download

Download the branch archive directly:

`https://github.com/CaptainThunderer/NeuroVerse/archive/refs/heads/feature/project-guardian-agent-skill.zip`

1. Extract the ZIP archive.
2. Copy the extracted folder:
   ```text
   NeuroVerse-feature-project-guardian-agent-skill/.agents/skills/neuroverse-project-guardian/
   ```
   into your own repository at:
   ```text
   <your-project>/.agents/skills/neuroverse-project-guardian/
   ```

### Option B: Git Clone

**Bash / macOS / Linux:**

```bash
git clone --depth 1 --single-branch \
  --branch feature/project-guardian-agent-skill \
  https://github.com/CaptainThunderer/NeuroVerse.git neuroverse-guardian

mkdir -p /path/to/your-project/.agents/skills
cp -r neuroverse-guardian/.agents/skills/neuroverse-project-guardian \
  /path/to/your-project/.agents/skills/
```

**Windows PowerShell:**

```powershell
git clone --depth 1 --single-branch `
  --branch feature/project-guardian-agent-skill `
  https://github.com/CaptainThunderer/NeuroVerse.git neuroverse-guardian

$dest = "C:\path\to\your-project\.agents\skills"
New-Item -ItemType Directory -Path $dest -Force | Out-Null
Copy-Item -Recurse -Path "neuroverse-guardian\.agents\skills\neuroverse-project-guardian" -Destination $dest
```

### Installing for Other Agent Paths (Optional Adapter)

For clients that look in a client-specific directory (e.g., `.claude/skills/`, `.github/skills/`, `.cursor/skills/`, `.gemini/skills/`):

```powershell
# Preview (dry run — makes no changes)
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo .

# Install managed copy with SHA-256 manifest
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --apply

# Verify copy matches canonical skill
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent claude --repo . --verify
```

---

## Usage Examples

Run from your target project root (replace `python` with `python3` if needed on macOS/Linux):

```powershell
# 1. Inspect project context files and .gitignore coexistence (read-only)
python .agents/skills/neuroverse-project-guardian/scripts/context_check.py --repo .

# 2. Run Git preflight (branch, divergence, dirty tree, secrets & artifacts enabled by default)
python .agents/skills/neuroverse-project-guardian/scripts/git_preflight.py --repo .

# 3. Check changed files against allowed and protected prefixes
python .agents/skills/neuroverse-project-guardian/scripts/scope_check.py --repo . `
  --allowed-prefix .agents/skills/neuroverse-project-guardian/ `
  --protected-prefix src/

# 4. Query prior decisions before repeating research
python .agents/skills/neuroverse-project-guardian/scripts/decision_ledger.py query --repo . --term "architecture"

# 5. Preview (dry-run) appending a new decision record (add --apply after review)
python .agents/skills/neuroverse-project-guardian/scripts/decision_ledger.py add --repo . `
  --id DEC-XXXX `
  --topic "Illustrative topic placeholder" `
  --status accepted `
  --rationale "Replace with verified rationale" `
  --evidence "path/or/reference" `
  --reconsider-when "Concrete condition justifying reconsideration"
```

---

## Available Scripts

| Script | Purpose |
| :--- | :--- |
| [scripts/context_check.py](.agents/skills/neuroverse-project-guardian/scripts/context_check.py) | Read-only check of `NEUROVERSE.md` and `.neuroverse/*` presence, schema validity, `unknown`/`unverified` markers, and `.gitignore` conflicts. |
| [scripts/git_preflight.py](.agents/skills/neuroverse-project-guardian/scripts/git_preflight.py) | Read-only Git status (`-z`), branch/divergence, secret heuristics, sensitive/artifact filename checks, and `--release-check` readiness. |
| [scripts/scope_check.py](.agents/skills/neuroverse-project-guardian/scripts/scope_check.py) | Deterministic changed-file boundary validation against allowed/protected prefixes, traversal, absolute paths, and symlink escapes. |
| [scripts/decision_ledger.py](.agents/skills/neuroverse-project-guardian/scripts/decision_ledger.py) | `validate`, `list`, `query`, and dry-run-by-default `add` for append-only `.neuroverse/decisions.jsonl`. |
| [scripts/validate_skill.py](.agents/skills/neuroverse-project-guardian/scripts/validate_skill.py) | Validates `SKILL.md` frontmatter, directory name match, relative Markdown links, and bundled YAML/JSONL templates. |
| [scripts/install_adapter.py](.agents/skills/neuroverse-project-guardian/scripts/install_adapter.py) | Safe, idempotent copy/verify installer for agent-specific skill paths with SHA-256 manifest tracking. |
| [scripts/_yaml_lite.py](.agents/skills/neuroverse-project-guardian/scripts/_yaml_lite.py) | Strict, BOM-safe stdlib YAML subset parser rejecting tabs, anchors, duplicate keys, and complex block scalars. |

---

## Configuration & Project Context

Adoption is incremental — never invent missing project facts:

- **Tier 0 (zero-config):** No files required; run `context_check.py` and `git_preflight.py` immediately.
- **Tier 1 (minimal):** Add `NEUROVERSE.md`, `.neuroverse/current-state.yaml`, and optional `.neuroverse/decisions.jsonl` from `assets/`.
- **Tier 2 (standard):** Add `project.yaml`, `roadmap.yaml`, `constraints.yaml`, `permissions.yaml`, and `backlog.yaml` from `assets/`.

Default Git policy in `permissions.yaml`:

- `read_only_git`: `allow`
- `commit`, `push`, `merge`, `rebase`, `reset`, `clean`, `branch_delete`, `tag`, `release_publish`: `confirm`
- `force_push`, `discard_uncommitted`: `deny`

If your repository already stores local runtime data under a gitignored `.neuroverse/` (such as `history.db`), `context_check.py` detects and warns about it without modifying `.gitignore` or existing files.

---

## Supported Agent Environments

| Platform | Path / Install | Verification Status |
| :--- | :--- | :--- |
| **Google Antigravity** | Native `.agents/skills/neuroverse-project-guardian/` | **Live verified** |
| **OpenAI Codex** | Native `.agents/skills/neuroverse-project-guardian/` | **Specification-based compatibility** (official path confirmed; runtime not live-tested here) |
| **Claude Code** | `install_adapter.py --agent claude --repo . --apply` | **Adapter validation only** (live runtime verification outstanding) |
| **Cursor** | `install_adapter.py --agent cursor --repo . --apply` | **Adapter validation only** (live runtime verification outstanding) |
| **GitHub Copilot** | `install_adapter.py --agent copilot --repo . --apply` | **Adapter validation only** (live runtime verification outstanding) |
| **Gemini CLI** | `install_adapter.py --agent gemini --repo . --apply` | **Adapter validation only** (live runtime verification outstanding) |
| **Other Agent Skills clients** | `install_adapter.py --target-dir <path> --apply` | **Not yet verified** |

---

## Security & Limitations

- **Procedural guidance, not a sandbox:** Project Guardian guides AI agents and runs deterministic checks, but cannot technically stop an LLM from ignoring instructions. Enforce hard guarantees with host permissions, branch protection, CI, and human review.
- **Heuristic secret detection:** Regex checks in `git_preflight.py` catch common patterns without printing raw values, and filter obvious placeholders only on `generic-secret-assign`. They are not a substitute for dedicated scanners or manual diff review.
- **Strict minimal YAML subset:** `_yaml_lite.py` intentionally rejects tabs, anchors, tags, duplicate keys, and complex block scalars to avoid silent misparsing.
- **No standalone CVE/SAST engine:** Deep static analysis, dependency reconciliation, and AST bug/taint checks come from the optional `neuroverse` Python library/CLI when installed.
- **External runtimes & `skills-ref`:** Live invocation outside Antigravity and checks with the official `skills-ref` CLI remain unverified in this environment.

---

## Validation & Tests

```powershell
# Validate skill package, links, and bundled templates
python .agents/skills/neuroverse-project-guardian/scripts/validate_skill.py

# Run all 19 regression tests (stdlib unittest, isolated temp repos)
python -m unittest discover -s ".agents/skills/neuroverse-project-guardian/tests" -v
```

GitHub Actions automatically executes both checks on pushes and pull requests targeting `feature/project-guardian-agent-skill` via [`.github/workflows/guardian-skill.yml`](.github/workflows/guardian-skill.yml).

---

## Documentation Navigation

- [SKILL.md](.agents/skills/neuroverse-project-guardian/SKILL.md) — Canonical 9-step operating procedure
- [Architecture, Security & Authority](.agents/skills/neuroverse-project-guardian/references/architecture.md)
- [Usage, Adoption & Troubleshooting](.agents/skills/neuroverse-project-guardian/references/usage-and-troubleshooting.md)
- [Project Context Schema](.agents/skills/neuroverse-project-guardian/references/context-schema.md)
- [Scope-Drift Detection](.agents/skills/neuroverse-project-guardian/references/scope-drift.md)
- [Decision Continuity & Ledger](.agents/skills/neuroverse-project-guardian/references/decision-continuity.md)
- [Git Governance & Safety Policy](.agents/skills/neuroverse-project-guardian/references/git-governance.md)
- [Context Efficiency & Agent Handoffs](.agents/skills/neuroverse-project-guardian/references/handoff-and-efficiency.md)
- [Optional NEUROVERSE Python Integration](.agents/skills/neuroverse-project-guardian/references/python-integration.md)
- [Agent Compatibility Matrix](.agents/skills/neuroverse-project-guardian/references/compatibility-matrix.md)
- [Changelog](CHANGELOG.md)

---

## License

MIT License — see [LICENSE](LICENSE) (identical copy bundled at [`.agents/skills/neuroverse-project-guardian/LICENSE`](.agents/skills/neuroverse-project-guardian/LICENSE)).
