# Competitor Benchmarks & Adopted Engineering Patterns

Factual summary from public repository/documentation inspection (2026-12-30). Do not claim superiority without measured evidence.

| Repository / Standard | Primary Focus | Proven Pattern Adopted in V1.1 | Deliberately Not Copied |
| :--- | :--- | :--- | :--- |
| `obra/superpowers` | Strict agentic SDLC (`brainstorming`, `writing-plans`, `verification-before-completion`) | Proportional entry ceremony + proof-over-promise verification gate before declaring completion | Heavy mandatory multi-step brainstorming on trivial requests |
| `cloudflare/security-audit-skill` | Structured multi-agent security auditing (SARIF, verification sub-agent) | Standardized 5-status reporting contract (`passed`/`failed`/`warning`/`skipped`/`unverified`) with explicit evidence & bounded timeouts | Turning Guardian into a full SAST / exploit-reproduction harness |
| `mattpocock/skills` | Modular engineering skills, repo-local docs, `writing-for-agents` | Sharp negative activation triggers in `SKILL.md` + opt-in `AGENTS.md` bootstrap template | Multi-skill meta-router sprawl |
| `Midnight-Kyo/project-continuity` | Session continuity concept (not directly indexed in web search) | Bounded local checkpoint/handoff design goal | Unverified claims about uninspected code |
| `SpillwaveSolutions/project-memory` | Institutional knowledge across sessions (`docs/project_notes/`) | Repository-local, transcript-free `.neuroverse/guardian/` checkpoints (`guardian.py checkpoint/resume`) | Mandatory heavy note hierarchy for tiny repos |
| `jonocbell/agent-decision-log` | Capturing *why* choices/tradeoffs were made in agent loops | Retaining append-only `decisions.jsonl` and auto-linking recent decision IDs in checkpoints | Logging raw tool-call transcripts |
| `anthropics/skills` | Reference Agent Skills library & progressive disclosure | Concise `SKILL.md` (< 100 lines) with on-demand `references/` | Proprietary extensions outside open spec |
| `vercel-labs/skills` / `skills.sh` | Open CLI installer (`npx skills add ...`) & registry | `.agents/skills/` canonical layout + documented pinned-tag install flow once tagged | Claiming an unverified `skills.sh` listing or badge |
| `agentskills.io` / `skills-ref` | Open specification & reference validator | Frontmatter compliance + graceful CI probe for `skills-ref` alongside bundled `validate_skill.py` | Hard external dependency on `skills-ref` |
