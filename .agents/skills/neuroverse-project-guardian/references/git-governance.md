# Git Governance & Safety Policy

## Configurable Default Policy

Matches `.neuroverse/permissions.yaml` defaults (when no file exists, assume these conservative defaults):

| Operation Class | Examples | Default |
| :--- | :--- | :--- |
| Read-only inspection | `git status`, `git diff`, `git log`, `git branch -vv`, `git rev-parse`, `git fetch --dry-run` | `allow` |
| Persistent local state | `git add`, `git commit`, `git tag`, `git merge`, `git rebase`, `git branch -d/-D` | `confirm` |
| Working-tree modifying | `git reset`, `git clean`, `git checkout --`, `git restore` | `confirm` |
| Remote / publication | `git push`, `git push --tags`, release creation, package publish | `confirm` |
| Destructive / history-rewriting | `git push --force`, `git push --force-with-lease`, discarding uncommitted user work | `deny` (requires explicit user override) |

Note: `git fetch origin --prune` updates remote-tracking refs (not local branches or working tree) and is generally safe for preflight inspection when explicitly requested or when checking divergence.

## Pre-Modification & Post-Modification Checks

1. **Before editing:**
   ```text
   python scripts/git_preflight.py --repo .
   ```
   - Inspect dirty files, untracked files, current branch, upstream ahead/behind divergence, and detached HEAD state.
   - If the tree is already dirty with unrelated work, **preserve it**; never discard or auto-reset.
2. **After editing:**
   ```text
   python scripts/git_preflight.py --repo .
   python scripts/scope_check.py --repo . --allowed-prefix <allowed>
   ```
   - Secret and artifact checks are enabled by default in `git_preflight.py` (use `--no-secrets` or `--no-artifacts` only to skip them, and `--release-check` to evaluate release readiness).
   - Flag unexpected modified files outside task scope.
   - Flag potential secrets (`.env`, private key headers, common API token patterns including fine-grained GitHub tokens) and generated/sensitive artifacts (`__pycache__/`, `*.pyc`, `dist/`, `build/`, `node_modules/`, `*.db`, `*.zip`, `*.egg-info/`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `.git-credentials`).
   - Secret regex checks are heuristic aids, not guarantees — manually inspect staged diffs.

## Selective Staging & Commit Preparation

- Prefer explicit path staging (`git add <file1> <file2>`) over blind `git add -A` or `git add .`.
- Review `git diff --cached --stat` and `git diff --cached` before asking for commit confirmation.
- Verify commit message matches scope and actual changes (no speculative claims).
- After executing an authorized commit, verify with `git log -1 --oneline --decorate` and `git status --short`.

## Push, Merge, and Release Readiness

Before requesting confirmation to push, merge, tag, or release:
1. Working tree clean (or explicitly accounted for).
2. Branch divergence checked against upstream/base (`ahead`/`behind` counts).
3. Relevant tests executed with actual commands, exit codes, and pass/fail counts recorded.
4. No secret/artifact hits in staged or committed diff.
5. Version/tag/CHANGELOG consistency checked (for releases only).
6. For releases, confirm target branch, commit SHA, and that no unintended package publish occurs.

Never report a commit, push, merge, tag, or release as successful without verifying the actual Git output afterward (`git rev-parse`, `git ls-remote` or `git fetch` + `git rev-parse origin/<branch>`, `git status --short`).
