# NEUROVERSE Project Guardian V1

> Any AI agent can help build software. NEUROVERSE helps ensure that it builds the right software, follows the intended architecture, respects approved decisions, and completes work with evidence.

**Project Guardian V1** (`metadata.version: "1.0.0"`) is a portable, agent-agnostic **Agent Skill** ([agentskills.io specification](https://agentskills.io/specification)) living at [`.agents/skills/neuroverse-project-guardian/`](../.agents/skills/neuroverse-project-guardian/SKILL.md).

It is versioned and developed **independently** of the NEUROVERSE Python library (`3.0.0` on `python-library`).

---

## Why It Exists

AI coding agents can generate code quickly, yet frequently drift off-milestone, re-debate previously rejected options, overwrite unrelated work, or run persistent Git commands without approval. Project Guardian gives developers a lightweight, dependency-free continuity and governance layer that works alongside AI coding agents without forcing users to re-explain their entire project every session.

---

## Three-Layer Architecture

1. **Layer A — Project Context (Source of Truth):** Minimal `NEUROVERSE.md` and optional `.neuroverse/*.yaml` + `.neuroverse/decisions.jsonl` files preserving vision, milestones, constraints, decisions, current state, policies, and backlog. Unknown facts stay explicitly marked `"unknown"` or `"unverified"`.
2. **Layer B — Project Guardian Agent Skill (Procedural Guidance):** Concise canonical `SKILL.md` with progressive-disclosure `references/` and starter `assets/` loaded only when relevant to the active step.
3. **Layer C — Git Integrity & Governance (Deterministic Checks):** Zero-dependency Python 3.11+ standard-library scripts (`context_check.py`, `git_preflight.py`, `scope_check.py`, `decision_ledger.py`, `validate_skill.py`, `install_adapter.py`) producing reproducible verification results.
4. **Optional NEUROVERSE Intelligence Integration:** When the `neuroverse` Python library/CLI is installed, agents may invoke read-only commands (`scan`, `analyze`, `diff-impact`, `deps`, `routes`, `dataflow`, `taint`) for architectural correlation. Project Guardian never requires the Python package or its runtime isolation subsystem.

Deep architectural and schema details live in the canonical skill:
- [`references/architecture.md`](../.agents/skills/neuroverse-project-guardian/references/architecture.md)
- [`references/context-schema.md`](../.agents/skills/neuroverse-project-guardian/references/context-schema.md)
- [`references/scope-drift.md`](../.agents/skills/neuroverse-project-guardian/references/scope-drift.md)
- [`references/decision-continuity.md`](../.agents/skills/neuroverse-project-guardian/references/decision-continuity.md)
- [`references/git-governance.md`](../.agents/skills/neuroverse-project-guardian/references/git-governance.md)
- [`references/handoff-and-efficiency.md`](../.agents/skills/neuroverse-project-guardian/references/handoff-and-efficiency.md)
- [`references/usage-and-troubleshooting.md`](../.agents/skills/neuroverse-project-guardian/references/usage-and-troubleshooting.md)

---

## Capabilities

- **Project onboarding & context discovery:** Tier 0 (zero-config), Tier 1 (minimal), and Tier 2 (standard) adoption with `.gitignore` / `.neuroverse/history.db` coexistence warnings.
- **Scope & protected-path validation:** Five-category drift rubric (`on-track`, `adjacent`, `out-of-scope`, `decision-conflict`, `reprioritization-required`) plus deterministic path checks blocking prefix collisions, traversal, absolute paths, and symlink escapes.
- **Append-only decision ledger & continuity:** Validated JSONL records (`accepted`, `rejected`, `deferred`, `superseded`) with cycle detection, status-transition checks, dry-run preview before `--apply`, and automatic `[superseded-by: ...]` query annotations.
- **Git preflight & integrity checks:** Lossless NUL-delimited (`-z`) status parsing (spaces, Unicode, renames), unborn-HEAD checks, divergence detection, artifact/sensitive-filename flags, heuristic secret scanning, and `--release-check` gating.
- **Safe commit & push governance:** Read-only Git allowed by default; persistent/remote actions (`commit`, `push`, `merge`, `rebase`, `reset`, `clean`, `branch_delete`, `tag`, `release_publish`) require explicit confirmation; `force_push` and `discard_uncommitted` default to `deny`.
- **Agent handoffs & token efficiency:** Progressive-disclosure `SKILL.md` (66-line body), targeted reads/queries, and concise factual handoff summaries.
- **Safe, idempotent adapter installation:** Dry-run by default, SHA-256 manifest verification (`missing`, `mismatched`, `extra`), idempotent re-install (`up-to-date`), symlink/Windows-junction refusal, and protection of unmanaged directories and unrelated user files.
- **Documentation & state maintenance:** Keeps `current-state.yaml`, `backlog.yaml`, and continuity records factual and user-approved.

---

## Installation & Compatibility

Canonical source path: `.agents/skills/neuroverse-project-guardian/` (requires Git and Python 3.11+ stdlib only for scripts; no external runtime dependencies).

| Platform | Discovery / Install | Verification Tier |
| :--- | :--- | :--- |
| **Google Antigravity** | Native `.agents/skills/neuroverse-project-guardian/` | **Live verified** (discovered natively in this workspace) |
| **OpenAI Codex** | Native `.agents/skills/neuroverse-project-guardian/` | **Specification-based compatibility** (official path confirmed; runtime not installed here) |
| **Claude Code** | `install_adapter.py --agent claude --repo . --apply` | **Adapter-only validation** (runtime not installed here) |
| **GitHub Copilot** | `install_adapter.py --agent copilot --repo . --apply` | **Adapter-only validation** (runtime not live-tested here) |
| **Cursor** | `install_adapter.py --agent cursor --repo . --apply` | **Adapter-only validation** (runtime not installed here) |
| **Gemini CLI** | `install_adapter.py --agent gemini --repo . --apply` | **Adapter-only validation** (runtime not installed here) |
| **Other Agent Skills clients** | `install_adapter.py --target-dir <path> --apply` | **Not yet verified** |

Run without `--apply` to preview first, or pass `--verify` to detect drift against the canonical skill. Full matrix: [`references/compatibility-matrix.md`](../.agents/skills/neuroverse-project-guardian/references/compatibility-matrix.md).

---

## Quick Verification Commands

```powershell
# Validate the skill package and bundled assets
python .agents/skills/neuroverse-project-guardian/scripts/validate_skill.py

# Inspect project context and Git state (read-only)
python .agents/skills/neuroverse-project-guardian/scripts/context_check.py --repo .
python .agents/skills/neuroverse-project-guardian/scripts/git_preflight.py --repo .

# Run Project Guardian regression tests
python -m unittest discover -s ".agents/skills/neuroverse-project-guardian/tests" -v
```

---

## Limitations & Security Model

- **Not a security sandbox:** Project Guardian is procedural guidance plus deterministic helper scripts. It cannot technically stop an LLM from ignoring instructions; real enforcement requires host permissions, CI checks, branch protection, and human review.
- **Heuristic secret scanning:** `git_preflight.py` secret checks are regex hints (not guarantees or substitutes for dedicated scanners/manual diff review).
- **Strict minimal YAML subset:** `_yaml_lite.py` intentionally rejects tabs, anchors, tags, duplicate keys, and complex block scalars to avoid silent misparsing.
- **Unverified external runtimes:** Live runtime behavior in Codex, Claude Code, Cursor, GitHub Copilot, and Gemini CLI still requires independent verification where those tools are installed.
- **Official `skills-ref` CLI:** Not installed in the validation environment; validation was performed with bundled `scripts/validate_skill.py`.
