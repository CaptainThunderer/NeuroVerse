# Contributing to NEUROVERSE Project Guardian

Thank you for helping improve Project Guardian. Keep changes focused, dependency-free (Python 3.11+ standard library only), and strictly aligned with the open [Agent Skills specification](https://agentskills.io/specification).

## Local Development & Verification

```powershell
# 1. Validate SKILL.md frontmatter, relative links, and templates
python .agents/skills/neuroverse-project-guardian/scripts/validate_skill.py

# 2. Run all unit & regression tests (isolated temp repos)
python -m unittest discover -s ".agents/skills/neuroverse-project-guardian/tests" -v

# 3. Run deterministic behaviour evaluations
python .agents/skills/neuroverse-project-guardian/evals/run_evals.py

# 4. Run coordinated Guardian preflight & scope check
python .agents/skills/neuroverse-project-guardian/scripts/guardian.py check --repo .
```

## Contribution Rules

- **No external runtime dependencies:** Bundled scripts must remain Python 3.11+ stdlib only.
- **No silent destructive actions:** Default new write operations to dry-run (`--apply` to write) and use atomic file replacement (`_io_safe.atomic_write_text`).
- **Keep `SKILL.md` concise:** Put detailed procedures in `references/` and link on demand.
- **No invented claims:** Add regression tests for every fix and mark unverified runtimes/evaluations honestly.
- **Branch isolation:** Keep Project Guardian work on `feature/project-guardian-agent-skill`; never modify `python-library` or its PyPI release workflow from here.

## Compatibility Verification Policy

Only label an agent runtime **Live verified** after actually discovering and running the skill inside that client. Use **Specification-based compatibility** when only official path/format docs were verified, and **Adapter validation only** when only copy/verify/drift tests were executed.

## Release Procedure

1. Confirm all cross-platform CI jobs (`ubuntu-latest`, `windows-latest`, `macos-latest`) pass.
2. Update `metadata.version` in `.agents/skills/neuroverse-project-guardian/SKILL.md` and `CHANGELOG.md`.
3. Create a dedicated skill tag (never bare `v*`, which triggers PyPI publishing for the Python library), e.g., `neuroverse-project-guardian-v1.1.0`.
4. Verify package extraction, checksums, and pinned install commands before announcing.
