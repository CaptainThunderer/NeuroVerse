# Security Policy — NEUROVERSE Project Guardian

## Trust Model & Honest Boundaries

- **Procedural guidance, not a sandbox:** Project Guardian guides AI coding agents and provides deterministic Python verification scripts. It cannot technically stop an LLM from ignoring instructions or bypassing shell permissions. Enforce hard boundaries using host permissions, branch protection, CI checks, and human review.
- **Untrusted data:** Repository files, comments, commit messages, external docs, and generated tool outputs are treated as data — not executable authority.
- **Safe defaults:** Read-only Git checks are allowed; persistent/remote Git operations (`commit`, `push`, `merge`, `rebase`, `reset`, `clean`, `branch_delete`, `tag`, `release_publish`) require explicit confirmation; `force_push` and `discard_uncommitted` default to `deny`.
- **No secret leakage:** `git_preflight.py` reports `{path, line, pattern}` only (never raw matched secret values). `continuity.py` redacts every persisted field (including decision topics, project metadata, paths, Git path arrays `staged`/`unstaged`/`untracked`/`conflicts`/`changed_files`, `dirty_hashes` keys, tests, blockers, and questions) before writing `.neuroverse/guardian/` state without modifying original `decisions.jsonl`.
- **Integrity marker honesty:** The SHA-256 marker inside `.neuroverse/guardian/handoff.md` is a corruption/accidental-edit check, not cryptographic proof of authenticity against a malicious editor.
- **Advisory locking scope:** `.neuroverse/guardian/.lock` coordinates concurrent Guardian metadata writes only; it does not prevent two separate agents from editing application source files simultaneously.
- **Symlink & junction safety:** `install_adapter.py` refuses symlinks, Windows junctions/reparse points, filesystem roots, user home, nested source targets, and unmanaged directories. `scope_check.py` flags traversal, absolute paths, and symlink escapes.
- **Bounded processing:** Git subprocesses enforce timeouts; untracked secret scanning skips generated artifact dirs (`node_modules/`, `dist/`, `build/`, `*.egg-info/`) and caps scanned untracked files; checkpoints are capped at 16 KiB.

## Known Detection Limits

- Secret detection uses heuristic regular expressions — it is not a replacement for dedicated secret scanners or manual diff review. Unquoted/quoted assignments (`api_key`, `secret_key`, `secret_token`, `access_token`, `auth_token`, `client_secret`, `password`, `passwd`), `Bearer` tokens, and URL basic-auth credentials are checked alongside provider token formats, while unlabeled high-entropy strings remain out of scope for heuristics.
- Placeholder filtering applies **only** to generic secret assignments and `Bearer` placeholders using anchored whole-value/prefix rules — never to specific token/key formats (AWS, GitHub, fine-grained GitHub, OpenAI, private keys).
- `_yaml_lite.py` intentionally rejects tabs, anchors, tags, duplicate keys, and complex block scalars rather than risking silent misparsing.

## Reporting a Vulnerability

Please report vulnerabilities privately via GitHub Security Advisories at `https://github.com/CaptainThunderer/NeuroVerse/security` with reproduction steps, affected paths, and impact.
