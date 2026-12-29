# Scope-Drift Detection

Scope-drift detection protects project intent before code is edited, without taking authority away from the developer.

## Pre-Task Checklist

Before implementing a non-trivial task, gather only the minimum relevant facts:

1. **Current project goal** (`NEUROVERSE.md` / `project.yaml`)
2. **Active milestone & acceptance criteria** (`roadmap.yaml`)
3. **Requested task** (verbatim from user prompt)
4. **Architectural constraints** (`constraints.yaml`)
5. **Relevant prior decisions** (`scripts/decision_ledger.py query --repo . --term "<topic>"`)
6. **Current repo state** (`scripts/git_preflight.py --repo .`)

If any of items 1, 2, or 4 are missing/`unknown`, note the gap rather than inventing criteria. Proceed conservatively and do not expand scope beyond the explicit user request.

## Task Classification Rubric

Assign exactly one primary classification:

| Classification | Definition | Action |
| :--- | :--- | :--- |
| `on-track` | Directly advances the active milestone, respects constraints, and does not conflict with accepted/rejected decisions. | Proceed normally with minimal scoped edits. |
| `adjacent` | Useful improvement closely related to current work, but not required to satisfy active milestone acceptance criteria. | Recommend completing the on-track task first (or ask whether to include it now vs backlog). |
| `out-of-scope` | Unrelated to the active milestone or listed under `non_goals`. | Do not implement silently. Explain briefly, propose smallest on-track action, offer to log in `backlog.yaml`. |
| `decision-conflict` | Contradicts an `accepted` constraint/decision or re-proposes a `rejected` technology/approach without documented changed conditions. | Stop before implementing. Cite the decision ID, explain why it matters, check if conditions genuinely changed, and ask the user. |
| `reprioritization-required` | Reasonable new direction that shifts the active milestone, acceptance criteria, or release scope. | Present trade-off briefly and request explicit user reprioritization before changing files. |

## Required Response Protocol on Deviation

When classification is anything other than `on-track`:

1. **State the classification and conflict briefly** (1–2 sentences, citing file/decision ID when available).
2. **Explain why it matters** (cost, risk, architectural invariant, broken release boundary, or wasted work).
3. **Recommend the smallest on-track action** that preserves progress toward the active milestone.
4. **Offer backlog capture** for unrelated or deferred ideas (do not silently modify `backlog.yaml` unless requested or agreed).
5. **Respect explicit user authority.** If the user confirms reprioritization:
   - Record the change explicitly (e.g., update `roadmap.yaml` / `backlog.yaml` and/or append a `supersedes` entry in `decisions.jsonl` with user confirmation).
   - Proceed strictly within the newly approved scope.

## Post-Edit Changed-File Scope Check

After edits and before committing, verify that touched files match the approved scope:

```text
python scripts/scope_check.py --repo . --allowed-prefix <path> --protected-prefix <path>
```

Example: when working on a skill branch without modifying released library core:

```text
python scripts/scope_check.py --repo . --allowed-prefix .agents/skills/neuroverse-project-guardian/ --protected-prefix src/
```

Unexpected modifications outside the allowed scope must be explained, reverted only with authorization (never discard unrelated user work), or explicitly approved.
