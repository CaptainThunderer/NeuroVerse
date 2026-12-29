# Context Efficiency & Agent Handoffs

## Token-Efficiency Rules

1. **Progressive disclosure.** Keep `SKILL.md` short; load `references/*.md` only for the active step.
2. **Targeted reads.** Read `NEUROVERSE.md`, `current-state.yaml`, and queried decision records instead of reading entire docs folders every turn.
3. **Reuse verified evidence.** Query `decisions.jsonl` before repeating architectural comparisons, library evaluations, or expensive research.
4. **Avoid redundant checks.** Do not re-run unchanged full test suites or repository-wide scans unless files changed, a prior check failed, or a release gate requires fresh verification.
5. **Filter script output.** Use `--json` or targeted queries (`decision_ledger.py query --term ...`) so only relevant records enter context.
6. **Narrow code inspection.** Locate the exact module/line range before reading; use optional `neuroverse diff-impact` / `call_chain` when installed rather than reading dozens of unrelated files.

## Concise Handoff Format

When pausing work or handing off to another AI coding agent, write (or update in `.neuroverse/current-state.yaml` with user approval) a short summary:

```markdown
## Handoff Summary
- **Goal / Milestone:** <active milestone or "unknown">
- **Branch / Base SHA:** `<branch>` @ `<short-sha>`
- **Working Tree:** clean | dirty (<count> modified, <count> untracked)
- **Completed & Verified:**
  - <change + exact check command + result>
- **Not Done / Open Issues:**
  - <item or "none">
- **Decisions Made / Referenced:**
  - <DEC-xxxx or "none">
- **Next Recommended Action:** <smallest concrete on-track step>
- **Authorizations Pending:** <commit / push / reprioritization / "none">
```

Keep handoffs factual and concise (typically under 25 lines). Separate **verified facts** from **unverified assumptions** or **pending work**.
