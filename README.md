<div align="center">

<h1>NEUROVERSE Project Guardian</h1>

<p><strong>Project Integrity. Persistent Context. Seamless AI Agent Continuity.</strong></p>

<img src="assets/readme/guardian-hero.webp" alt="NEUROVERSE Project Guardian — multiple AI coding agents connected through one shared verified project continuity hub" width="100%">

<p>A portable, zero-dependency <a href="https://agentskills.io/specification">Agent Skill</a> that preserves project context, architectural decisions, safe Git governance, and verified checkpoints across independent AI coding agent sessions.</p>

<p>
  <a href="https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml"><img src="https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/guardian-skill.yml/badge.svg?branch=feature/project-guardian-agent-skill" alt="Guardian Skill CI"></a>
  <a href="https://agentskills.io/specification"><img src="https://img.shields.io/badge/standard-Agent%20Skills-8b5cf6" alt="Agent Skills Specification"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B%20stdlib-22d3ee" alt="Python 3.11+ stdlib only">
  <img src="https://img.shields.io/badge/version-1.2.0%20unreleased-f59e0b" alt="Version 1.2.0 Unreleased">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-4ade80" alt="MIT License"></a>
</p>

<p>
  <a href="#quick-start">Quick Start</a> ·
  <a href="#cross-agent-continuity">Cross-Agent Continuity</a> ·
  <a href="#installation">Installation</a> ·
  <a href="#cli-showcase">CLI Showcase</a> ·
  <a href="#documentation">Documentation</a>
</p>

</div>

---

> **Development Status (`1.2.0 — Unreleased`):** This README documents the local V1.2.0 continuity-hardening working tree on branch `feature/project-guardian-agent-skill`. The published remote branch currently points to **V1.1.0** (`5079e3a`) until these changes are reviewed, committed, and pushed. This branch is independent of the NEUROVERSE Python library (`python-library`).

## Capability Gallery

One integrated Agent Skill organized into four cohesive capability groups:

<table>
  <tr>
    <td width="50%" valign="top">
      <a href=".agents/skills/neuroverse-project-guardian/references/cross-agent-continuity.md"><img src="assets/readme/continuity.webp" alt="Cross-Agent Continuity — two agent nodes exchanging a verified hexagonal checkpoint capsule across a shared workspace" width="100%"></a>
      <h3>Cross-Agent Continuity</h3>
      <p>Save verified, revision-checked checkpoints under <code>.neuroverse/guardian/</code> and resume in a fresh agent session without private chat transcripts or full-repo rescans.</p>
      <p><a href=".agents/skills/neuroverse-project-guardian/references/cross-agent-continuity.md">Protocol Reference →</a></p>
    </td>
    <td width="50%" valign="top">
      <a href=".agents/skills/neuroverse-project-guardian/references/context-schema.md"><img src="assets/readme/project-context.webp" alt="Project Intelligence — layered translucent planes representing project context, milestones, and decision links" width="100%"></a>
      <h3>Project Intelligence</h3>
      <p>Maintain minimal <code>NEUROVERSE.md</code> context, roadmap milestones, scope boundaries, unfinished work, and an append-only decision ledger with cycle and transition validation.</p>
      <p><a href=".agents/skills/neuroverse-project-guardian/references/context-schema.md">Context Schema →</a> · <a href=".agents/skills/neuroverse-project-guardian/references/decision-continuity.md">Decisions →</a></p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href=".agents/skills/neuroverse-project-guardian/references/git-governance.md"><img src="assets/readme/git-governance.webp" alt="Git Governance — commit graph flowing through a hexagonal preflight and scope boundary shield" width="100%"></a>
      <h3>Git Governance</h3>
      <p>Run lossless NUL-delimited Git preflight checks, heuristic secret and sensitive-file detection, changed-file scope validation, and explicit authorization gates before persistent Git actions.</p>
      <p><a href=".agents/skills/neuroverse-project-guardian/references/git-governance.md">Git Policy →</a> · <a href=".agents/skills/neuroverse-project-guardian/references/scope-drift.md">Scope Drift →</a></p>
    </td>
    <td width="50%" valign="top">
      <a href=".agents/skills/neuroverse-project-guardian/references/lifecycle-and-continuity.md"><img src="assets/readme/integrity-recovery.webp" alt="Integrity and Recovery — checkpoint chain recovering safely from an unverified latest block back to a verified predecessor" width="100%"></a>
      <h3>Integrity &amp; Recovery</h3>
      <p>Strict schema validation, compare-and-swap revisions, path-traversal and symlink containment, centralized secret redaction, and safe dry-run recovery from immutable snapshots.</p>
      <p><a href=".agents/skills/neuroverse-project-guardian/references/lifecycle-and-continuity.md">Lifecycle &amp; Recovery →</a></p>
    </td>
  </tr>
</table>

---

## Why Project Guardian?

AI coding agents lose session context quickly. Switching sessions or hitting a context limit forces developers to re-explain architecture, completed work, rejected options, constraints, and exact next steps.

| Without Project Guardian | With Project Guardian |
| :--- | :--- |
| Re-explain the project every new session | Resume from `.neuroverse/guardian/` with verified facts |
| Broad rescans wasting time and context | Read only `files_to_read` for the unfinished task |
| Rejected decisions re-proposed from scratch | Query append-only `.neuroverse/decisions.jsonl` first |
| Silent overwrites or dirty commits | Revision CAS, drift checks, secret hints, explicit Git gates |
| Broken state after an interrupted write | Fail-closed validation + `guardian.py recover` from snapshots |

---

<a id="cross-agent-continuity"></a>

## Signature Feature: Cross-Agent Continuity

> **One project. One verified continuity record. Multiple interchangeable AI agents.**

<p align="center">
  <img src="assets/readme/cross-agent-workflow.svg" alt="Eight-step cross-agent continuity workflow from Agent A checkpoint through developer switch to Agent B fresh session resume" width="100%">
</p>

**Example workflow (Antigravity → Guardian → Codex):**

1. **Antigravity** implements part of a feature, runs targeted tests, and records a verified checkpoint under `.neuroverse/guardian/`.
2. The developer switches to **OpenAI Codex** in the **same local project workspace** *(switching is developer-initiated — Guardian never switches agents automatically or reads private vendor transcripts)*.
3. **Codex** starts in a fresh session, runs `guardian.py resume --repo . --agent codex --takeover`, checks live Git drift against the snapshot, reads only `files_to_read`, and continues `next_action` without repeating completed items.

*(Note: Live Codex runtime execution is currently **unverified** in this environment because the `codex` CLI is not installed here; the deterministic simulator and local tests are verified.)*

| Persisted under `.neuroverse/guardian/` | Never Persisted |
| :--- | :--- |
| `state.json` — task ID, monotonic `revision`, advisory `session_owner` | Full chat transcripts or vendor private memory |
| `checkpoints/cp-XXXX.json` — immutable, SHA-256-checked snapshots (max 20) | Raw values matching secret heuristics (redacted) |
| `checkpoints/index.json` — derived index sorted by numeric revision | Arbitrary files outside `checkpoints/` |
| `handoff.md` — bounded (≤ 16 KiB) human-readable resume brief | Unverified assumptions disguised as facts |

Existing `.neuroverse/history.db` data and legacy single-file `.neuroverse/handoff.md` files are preserved untouched.

---

## Architecture

<p align="center">
  <img src="assets/readme/architecture.svg" alt="NEUROVERSE Project Guardian layered architecture diagram connecting AI coding agents, the canonical Agent Skill, deterministic Python CLI modules, the shared project workspace, and optional read-only NEUROVERSE CLI" width="100%">
</p>

- **Agent-facing Skill Layer:** Concise 60-line [SKILL.md](.agents/skills/neuroverse-project-guardian/SKILL.md) with negative activation triggers and progressive-disclosure `references/` loaded on demand.
- **Deterministic Python CLI (stdlib only):** `guardian.py` coordinates standalone scripts (`continuity.py`, `context_check.py`, `git_preflight.py`, `scope_check.py`, `decision_ledger.py`, `validate_skill.py`, `install_adapter.py`) with standardized 5-status reporting (`passed`, `failed`, `warning`, `skipped`, `unverified`).
- **Continuity Storage & Recovery:** Atomic temp-file-replace writes (`fsync` + `os.replace`), strict `schema_version: "1.0"` validation, advisory PID+UUID locking, and immutable snapshot-backed recovery.
- **Optional NEUROVERSE CLI:** When installed, agents may invoke read-only `neuroverse` commands (`scan`, `analyze`, `diff-impact`, `deps`, `routes`, `dataflow`, `taint`). Not a hard dependency.

---

<a id="quick-start"></a>

## Quick Start

Requires **Git** and **Python 3.11+** (standard library only — zero external packages).

```powershell
# 1. Start or orient in an existing repository (read-only)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py check --repo .

# 2. Save a revision-checked checkpoint (dry-run by default; pass --apply to write)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py checkpoint --repo . `
  --agent antigravity --task-id task-auth-race `
  --goal "Fix concurrent token refresh race" --milestone "M2-Concurrency" `
  --completed "Added threading.Lock in src/auth.py" `
  --unfinished "Add concurrent retry test in tests/test_auth.py" `
  --modified "src/auth.py:guard refresh with lock" `
  --test "pytest tests/test_auth.py => 1 passed" `
  --next-action "Add concurrent retry test in tests/test_auth.py" `
  --ref "src/auth.py" --ref "tests/test_auth.py" --expected-revision 0 --apply

# 3. Verify continuity state, schema, handoff integrity, and Git drift
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py verify --repo .

# 4. Resume in a fresh agent session (same local workspace)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py resume --repo . --agent codex --takeover

# 5. If state.json or index.json is damaged, preview safe recovery (add --apply to rebuild)
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py recover --repo .
```

---

<a id="installation"></a>

## Installation

> **Branch note:** The repository default branch is `python-library`. Always pin to `feature/project-guardian-agent-skill` — never run an unpinned `npx skills add CaptainThunderer/NeuroVerse` command. Do not use `@` to select a branch in `skills` CLI (`@` selects a skill name); use `#<branch>`. Remote installs currently deliver **V1.1.0** (`5079e3a`) until V1.2.0 is pushed.

| Method | Command / Source | Status |
| :--- | :--- | :--- |
| **Skills CLI (`vercel-labs/skills`)** | `npx --yes skills add CaptainThunderer/NeuroVerse#feature/project-guardian-agent-skill --skill neuroverse-project-guardian` | **Verified live** (`skills` `1.13.1`, isolated temp dir) |
| **GitHub Branch ZIP** | [Download `feature/project-guardian-agent-skill.zip`](https://github.com/CaptainThunderer/NeuroVerse/archive/refs/heads/feature/project-guardian-agent-skill.zip) — copy `.agents/skills/neuroverse-project-guardian/` | Supported |
| **Git Clone** | `git clone --depth 1 --single-branch --branch feature/project-guardian-agent-skill https://github.com/CaptainThunderer/NeuroVerse.git` | Supported |
| **Client-Specific Adapter** | `python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --agent <claude\|copilot\|cursor\|gemini> --repo . --apply` | Adapter validated |

**Optional `AGENTS.md` bootstrap** (dry-run by default; never overwrites an existing `AGENTS.md`):

```powershell
python .agents/skills/neuroverse-project-guardian/scripts/install_adapter.py --init-agents-md --repo .
```

*(A dedicated public GitHub repository for Project Guardian would enable unpinned `npx skills add` and direct `skills.sh` discovery.)*

---

<a id="cli-showcase"></a>

## CLI Showcase

| Command | Purpose |
| :--- | :--- |
| `guardian.py check --repo .` | Coordinated 5-status check (`context`, `preflight`, `scope`, `decisions`, `continuity`). |
| `guardian.py checkpoint --repo .` | Dry-run preview (or atomic `--apply` with `--expected-revision`) of a new snapshot. |
| `guardian.py resume --repo .` | Drift-aware minimal resume brief with `files_to_read` and exact `next_action`. |
| `guardian.py handoff --repo .` | Render (or safely refresh with `--apply`) `.neuroverse/guardian/handoff.md`. |
| `guardian.py verify --repo .` | Validate schemas, snapshot hashes, index consistency, secrets, and Git drift. |
| `guardian.py recover --repo .` | Dry-run preview (or `--apply`) reconstructing derived state from valid snapshots. |
| `decision_ledger.py query --repo . --term <t>` | Query append-only `.neuroverse/decisions.jsonl` before repeating research. |
| `scope_check.py --repo . --allowed-prefix <p>` | Enforce allowed/protected paths, blocking prefix collisions and escapes. |

Captured live from a disposable synthetic repository (`demo-auth-service`):

<p><strong>1. Create a verified checkpoint (<code>guardian.py checkpoint --apply</code>)</strong><br>
<img src="assets/readme/screenshots/guardian-checkpoint.png" alt="Actual terminal output of guardian.py checkpoint creating cp-0001 revision 1 with zero redacted items" width="100%"></p>

<p><strong>2. Verify integrity &amp; drift (<code>guardian.py verify</code>)</strong><br>
<img src="assets/readme/screenshots/guardian-verify.png" alt="Actual terminal output of guardian.py verify returning PASSED for cp-0001 revision 1" width="100%"></p>

<p><strong>3. Resume in a fresh agent session (<code>guardian.py resume --agent codex --takeover</code>)</strong><br>
<img src="assets/readme/screenshots/guardian-resume.png" alt="Actual terminal output of guardian.py resume showing exact next action, completed work, decision reference, and minimal files to read" width="100%"></p>

<p><strong>4. Safe recovery after simulated state corruption (<code>guardian.py recover</code>)</strong><br>
<img src="assets/readme/screenshots/guardian-recover.png" alt="Actual terminal output of guardian.py recover previewing and then applying recovery of state.json from cp-0001 revision 1" width="100%"></p>

---

## Compatibility

| Platform | Discovery / Install | Verification Status |
| :--- | :--- | :--- |
| **Google Antigravity** | Native `.agents/skills/neuroverse-project-guardian/` | **Live verified** |
| **OpenAI Codex** | Native `.agents/skills/neuroverse-project-guardian/` | **Specification-based** (live runtime not yet verified) |
| **Claude Code** | `install_adapter.py --agent claude --repo . --apply` | **Adapter validated** (live runtime not yet verified) |
| **Cursor** | `install_adapter.py --agent cursor --repo . --apply` | **Adapter validated** (live runtime not yet verified) |
| **GitHub Copilot** | `install_adapter.py --agent copilot --repo . --apply` | **Adapter validated** (live runtime not yet verified) |
| **Gemini CLI** | `install_adapter.py --agent gemini --repo . --apply` | **Adapter validated** (live runtime not yet verified) |
| **Other Agent Skills clients** | `install_adapter.py --target-dir <path> --apply` | **Not yet verified** |

---

## Validation & Engineering Evidence

**Local V1.2.0 working-tree results** *(not yet pushed to remote CI)*:

| Check | Result | Notes |
| :--- | :--- | :--- |
| Skill validator (`validate_skill.py`) | **Passed** | `Body lines: 60`, `13` MD files, `7` structured assets |
| Unit & P1 regression suite (`unittest`) | **31 passed, 0 failed** | Covers schemas, recovery, traversal, symlinks, redaction, CAS, concurrency, pruning, legacy compat |
| Behaviour evaluations (`evals/run_evals.py`) | **18 passed, 0 failed, 1 unverified** | `NEG-02` requires a live LLM harness |
| Cross-agent simulation (`evals/cross_agent_sim.py`) | **14 / 14 passed** | Fixture-specific read: `1,216 / 24,944` bytes (`4.87%`, `3` files); token usage `unavailable` (no LLM API call) |
| Previous P0 CI (`52780439135`, commit `5079e3a`) | **6 / 7 passed, 1 cancelled** | `macos-latest / Python 3.12` cancelled while queued — not fully green |
| V1.2.0 cross-platform CI matrix | **Not yet run** | Pending review, commit, and push |

```powershell
python .agents/skills/neuroverse-project-guardian/scripts/validate_skill.py
python -m unittest discover -s ".agents/skills/neuroverse-project-guardian/tests" -v
python .agents/skills/neuroverse-project-guardian/evals/run_evals.py
python .agents/skills/neuroverse-project-guardian/evals/cross_agent_sim.py
```

---

## Security & Limitations

- **Procedural guidance, not an OS sandbox:** Cannot technically force an LLM to obey instructions; enforce hard guarantees with host permissions, branch protection, CI, and human review.
- **Heuristic secret redaction:** Not exhaustive and not a substitute for dedicated scanners or manual diff review. Placeholder filtering applies strictly to `generic-secret-assign`.
- **Integrity markers, not signatures:** SHA-256 markers in `handoff.md` and `cp-XXXX.json` detect corruption or accidental edits; they do not prove cryptographic authenticity against a malicious editor.
- **Advisory lock scope:** `.neuroverse/guardian/.lock` coordinates concurrent Guardian metadata writes only — it does not prevent two separate agents from editing application source files simultaneously.
- **Developer-initiated handoffs:** Guardian does not automatically switch agents; both agents require access to the persisted local workspace.
- **No standalone SAST / CVE engine:** Use the optional `neuroverse` CLI for deep static/security analysis.

See [SECURITY.md](SECURITY.md) for full details and vulnerability reporting.

---

<a id="documentation"></a>

## Documentation

| Resource | Purpose |
| :--- | :--- |
| [SKILL.md](.agents/skills/neuroverse-project-guardian/SKILL.md) | Canonical 60-line skill instructions |
| [Cross-Agent Continuity](.agents/skills/neuroverse-project-guardian/references/cross-agent-continuity.md) | `.neuroverse/guardian/` protocol, CAS, locking, recovery |
| [Lifecycle & Continuity](.agents/skills/neuroverse-project-guardian/references/lifecycle-and-continuity.md) | Proportional 9-stage workflow & 5-status contract |
| [Context Schema](.agents/skills/neuroverse-project-guardian/references/context-schema.md) | `NEUROVERSE.md` & `.neuroverse/*` schemas, `history.db` coexistence |
| [Decision Continuity](.agents/skills/neuroverse-project-guardian/references/decision-continuity.md) | Append-only JSONL ledger & illustrative `add` example |
| [Scope-Drift Detection](.agents/skills/neuroverse-project-guardian/references/scope-drift.md) | 5-category rubric & protected-path checks |
| [Git Governance](.agents/skills/neuroverse-project-guardian/references/git-governance.md) | Default authorization policy, preflight, release readiness |
| [Usage & Troubleshooting](.agents/skills/neuroverse-project-guardian/references/usage-and-troubleshooting.md) | Onboarding, adoption tiers, common fixes |
| [Compatibility Matrix](.agents/skills/neuroverse-project-guardian/references/compatibility-matrix.md) | Platform discovery paths & adapter safety |
| [Competitor Benchmarks](.agents/skills/neuroverse-project-guardian/references/competitor-benchmarks.md) | Studied open-source skills & adopted patterns |
| [Starter Templates](.agents/skills/neuroverse-project-guardian/assets/) | Minimal YAML/Markdown/JSONL & optional `AGENTS.md.template` |
| [CONTRIBUTING.md](CONTRIBUTING.md) · [SECURITY.md](SECURITY.md) · [CHANGELOG.md](CHANGELOG.md) | Contribution rules, trust model, and version history |

---

## Contributing & License

Contributions welcome — please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request. Project Guardian follows the open [Agent Skills specification](https://agentskills.io/specification) and uses Python 3.11+ standard library only.

Licensed under the [MIT License](LICENSE) (identical copy bundled at [`.agents/skills/neuroverse-project-guardian/LICENSE`](.agents/skills/neuroverse-project-guardian/LICENSE)).
