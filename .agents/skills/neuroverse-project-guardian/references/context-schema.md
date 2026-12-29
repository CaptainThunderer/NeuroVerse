# Project Context Schema

Project Guardian uses a minimal, portable context structure. **Do not create or populate every file blindly.** Start with the smallest set that captures verified project facts.

## Proposed Layout

```text
NEUROVERSE.md                # Concise human-facing overview & agent entrypoint
.neuroverse/
    project.yaml             # Vision, goals, scope boundaries, repo metadata
    roadmap.yaml             # Milestones, active milestone, acceptance criteria
    constraints.yaml         # Architectural invariants, accepted/rejected tech, limits
    decisions.jsonl          # Append-only decision ledger (one JSON object per line)
    current-state.yaml       # Latest verified state, branch, blockers, next step
    permissions.yaml         # Configurable Git & action authorization policy
    backlog.yaml             # Deferred ideas and out-of-scope parking lot
```

## Minimal Adoption Tiers

| Tier | Files | When to Use |
| :--- | :--- | :--- |
| 0 (Zero-config) | None | Read-only orientation & Git preflight on an uninitialized repo |
| 1 (Minimal) | `NEUROVERSE.md`, `.neuroverse/current-state.yaml`, `.neuroverse/decisions.jsonl` | Small repos or solo work wanting continuity |
| 2 (Standard) | Tier 1 + `project.yaml`, `roadmap.yaml`, `constraints.yaml`, `permissions.yaml`, `backlog.yaml` | Multi-agent or long-running projects |

## Handling Missing, Unknown, and Unverified Facts

Never invent project objectives, decisions, completion status, or test results.

- Use explicit sentinel values:
  - `"unknown"` — fact has not been established or confirmed by the user/source.
  - `"unverified"` — claim exists (e.g., in docs) but has not been verified in this session.
  - `[]` — explicitly confirmed empty list.
  - Omit optional fields instead of guessing.
- Include `schema_version: "0.1"` in YAML files so future migrations remain explicit.
- Keep `source` or `verified_at` fields when recording key claims where practical.

## Minimal File Contracts

Only these minimal keys are validated by `scripts/context_check.py`:

### `project.yaml`
```yaml
schema_version: "0.1"
name: "example-project"
vision: "unknown"
objectives: []
non_goals: []
status: "unknown"
```
Required keys: `schema_version`, `name`.

### `roadmap.yaml`
```yaml
schema_version: "0.1"
active_milestone: "unknown"
acceptance_criteria: []
milestones: []
```
Required keys: `schema_version`, `active_milestone`.

### `constraints.yaml`
```yaml
schema_version: "0.1"
architectural_invariants: []
accepted_technologies: []
rejected_technologies: []
known_limitations: []
```
Required keys: `schema_version`.

### `current-state.yaml`
```yaml
schema_version: "0.1"
updated_at: "unknown"
branch: "unknown"
summary: "unknown"
verified_checks: []
blockers: []
next_step: "unknown"
```
Required keys: `schema_version`, `updated_at`, `summary`.

### `permissions.yaml`
```yaml
schema_version: "0.1"
read_only_git: "allow"
commit: "confirm"
push: "confirm"
merge: "confirm"
rebase: "confirm"
reset: "confirm"
clean: "confirm"
branch_delete: "confirm"
tag: "confirm"
release_publish: "confirm"
force_push: "deny"
discard_uncommitted: "deny"
```
Allowed policy values: `allow`, `confirm`, `deny`.
Required keys: `schema_version`.

### `backlog.yaml`
```yaml
schema_version: "0.1"
items: []
```
Required keys: `schema_version`, `items`.

### `decisions.jsonl`
See [decision-continuity.md](decision-continuity.md) for the full line-delimited JSON contract.

## Important: Coexistence With Existing `.neuroverse/history.db`

In repositories that already run the NEUROVERSE Python library (including NEUROVERSE itself), `.neuroverse/` may already exist, contain local runtime state (`history.db`), and be listed in `.gitignore`.

Before adding tracked Project Guardian files under `.neuroverse/`:
1. Run `python scripts/context_check.py --repo .` — it inspects `.gitignore` via `git check-ignore` and flags ignored paths.
2. **Do not** silently edit `.gitignore`, delete `history.db`, or force-add ignored files.
3. Choose explicitly with the user between:
   - Keeping local runtime DB ignored and allowing specific context files in `.gitignore`, e.g.:
     ```gitignore
     .neuroverse/*
     !.neuroverse/project.yaml
     !.neuroverse/roadmap.yaml
     !.neuroverse/constraints.yaml
     !.neuroverse/decisions.jsonl
     !.neuroverse/current-state.yaml
     !.neuroverse/permissions.yaml
     !.neuroverse/backlog.yaml
     ```
   - Or keeping Project Guardian context purely in `NEUROVERSE.md` (tracked) and leaving `.neuroverse/` untouched for local runtime artifacts.

## Minimal YAML Subset Rule

To keep bundled scripts dependency-free (Python stdlib only), `.neuroverse/*.yaml` files parsed by `scripts/context_check.py` should use a clean YAML subset: UTF-8, `#` comments, string/bool/int/null scalars, `key: value` mappings, and `- item` block lists (plus JSON-compatible inline `[]` / `{}`).
