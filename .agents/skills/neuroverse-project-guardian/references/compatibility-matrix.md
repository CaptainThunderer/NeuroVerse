# Agent Compatibility Matrix

Canonical source of truth: `.agents/skills/neuroverse-project-guardian/` (Agent Skills open specification, `https://agentskills.io/specification`).

## Platform Discovery Paths & Status

Discovery paths are based on official documentation checked during design (2026-12-29). **Do not claim verified runtime compatibility for any agent not directly tested.**

| Platform | Project-Level Path(s) | User-Level Path(s) | Adapter Target (`install_adapter.py`) | Verification Tier | Notes |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Google Antigravity** | `.agents/skills/` | `~/.gemini/skills/`, `~/.agents/skills/` | `canonical` (native) | **Verified compatibility** | Discovered live in this workspace via `.agents/skills/neuroverse-project-guardian/SKILL.md` |
| **OpenAI Codex** | `.agents/skills/` (cwd to repo root) | `~/.agents/skills/`, `/etc/codex/skills` | `canonical` (native) | **Specification-based compatibility** | Official path confirmed; `codex` CLI binary not installed here (live runtime untested) |
| **Claude Code** | `.claude/skills/`, `.agents/skills/` | `~/.claude/skills/`, `~/.agents/skills/` | `claude` (`.claude/skills/neuroverse-project-guardian`) | **Adapter-only validation** | Copy, manifest, verify, and drift checks tested in temp dir; `claude` runtime not installed |
| **GitHub Copilot** | `.github/skills/`, `.agents/skills/`, `.claude/skills/` | `~/.copilot/skills/`, `~/.agents/skills/` | `copilot` (`.github/skills/neuroverse-project-guardian`) | **Adapter-only validation** | Copy, manifest, verify, and drift checks tested in temp dir; Copilot runtime not live-tested |
| **Cursor** | `.cursor/skills/`, `.agents/skills/`, `.claude/skills/`, `.codex/skills/` | `~/.cursor/skills/`, `~/.agents/skills/` | `cursor` (`.cursor/skills/neuroverse-project-guardian`) | **Adapter-only validation** | Copy, manifest, verify, and drift checks tested in temp dir; `cursor` runtime not installed |
| **Gemini CLI** | `.gemini/skills/`, `.agents/skills/` | `~/.gemini/skills/`, `~/.agents/skills/` | `gemini` (`.gemini/skills/neuroverse-project-guardian`) | **Adapter-only validation** | Copy, manifest, verify, and drift checks tested in temp dir; `gemini` runtime not installed |
| **Other Agent Skills clients** | `.agents/skills/` (standard convention) | `~/.agents/skills/` | `--target-dir <path>` | **Not yet verified** | Custom target copy supported; live client behavior unverified |

## Single Source of Truth With Adapters

Many modern clients natively read `.agents/skills/`. Only install an adapter copy when a specific client or version does **not** discover `.agents/skills/`.

Use `scripts/install_adapter.py`:

```text
# Dry run (default — makes no filesystem changes)
python scripts/install_adapter.py --agent claude --repo .

# Install copy with SHA-256 manifest (.guardian-adapter-manifest.json)
python scripts/install_adapter.py --agent claude --repo . --apply

# Verify installed copy matches canonical skill (detects drift)
python scripts/install_adapter.py --agent claude --repo . --verify
```

Adapter installs:
- Exclude `tests/` and `__pycache__/` to keep deployed bundles lean.
- Write `.guardian-adapter-manifest.json` recording source SHA-256 hashes so drift (`missing`, `mismatched`, and `extra` files) is detectable.
- Re-running `--apply` on an identical managed copy is idempotent (`up-to-date`).
- Refuse to overwrite or delete unmanaged directories lacking `.guardian-adapter-manifest.json`, filesystem roots, user home, or paths inside the canonical source directory.
- With `--force` on a managed copy, remove only obsolete files previously tracked in `.guardian-adapter-manifest.json` so unrelated user files remain intact.

## Documentation Sources Referenced

- Agent Skills Open Specification: `https://agentskills.io/specification`
- Antigravity Skills / Customizations: `antigravity.google`
- OpenAI Codex Skills: `developers.openai.com` / Codex `.agents/skills` docs
- Anthropic Claude Code Skills: `docs.anthropic.com` / `code.claude.com`
- Cursor Skills: `cursor.com/docs`
- Gemini CLI Skills: `geminicli.com`
- GitHub Copilot Skills: `docs.github.com`
