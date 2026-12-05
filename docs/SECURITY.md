# Security Architecture

This document details NEUROVERSE's concrete technical security controls across static analysis, local HTTP/WebSocket serving, source retrieval, and persistent history.

## 1. Non-Executing Static Analysis

- **Python**: Parsed solely with stdlib `ast.parse()` (`src/neuroverse/analyzers/python_imports.py`, `routes_python.py`). Analyzed modules are never imported or executed.
- **JavaScript / TypeScript**: Parsed solely with `tree-sitter` native syntax grammars (`tree_sitter_js.py`) and lexical scanning (`js_api.py`).
- **Authorized Test Execution**: Running `neuroverse test` or `POST /api/tests/run` is blocked by default unless explicitly authorized (`--yes` on CLI, interactive confirmation, or `{"authorized": true}` over authenticated API).

## 2. Local Service Binding, CORS, and Token Auth

- **Loopback Enforcement**: `run_server` (`src/neuroverse/server/app.py`) restricts binding to `127.0.0.1`, `localhost`, or `::1` unless `allow_network=True` is explicitly supplied programmatically.
- **Per-Session Token**: Generated via `secrets.token_urlsafe(32)` and verified with constant-time `hmac.compare_digest` (`src/neuroverse/server/auth.py`).
- **URL Fragment Bootstrap & History Scrubbing**: `neuroverse visualize` (and `Project.visualize()`) opens `http://127.0.0.1:<port>/#token=<token>` rather than a `?token=` query parameter, preventing HTTP requests, `Referer` headers, and server logs from receiving the token. The frontend (`frontend/src/api/client.ts`) reads the token into per-tab `sessionStorage` and immediately removes it from the address bar with `window.history.replaceState`.
- **Origin Validation**: All authenticated HTTP endpoints and `/ws` WebSocket connections validate any `Origin` header via `is_allowed_origin`, rejecting cross-origin requests from non-loopback domains (`403` / WebSocket `4401`).

## 3. Repository Confinement, Symlinks, and Sensitive Files

- **Broad-Root Guard** (`src/neuroverse/scanner/paths.py`): `resolve_root` refuses filesystem roots unconditionally and refuses home directories/ancestors unless `allow_broad_root=True` / `--allow-broad-root`.
- **Symlink & Special File Safety**: Traversal uses `os.scandir` with `follow_symlinks=False` (`walker.py`), opens regular files with `O_RDONLY | O_NOFOLLOW`, and verifies every intermediate segment in `/api/source` (`source.py`) so symlinks escaping the repository root are never followed (`403`).
- **Sensitive Credential Exclusion** (`scanner/classify.py`): Blocks `.env`, `.env.*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.jks`, `*.keystore`, SSH keys (`id_rsa`, `id_ed25519`, ...), `.npmrc`, `.pypirc`, `.netrc`, `.git-credentials`, `.htpasswd`, `*credentials*.json`, `*service-account*.json`, and `secrets.yml`/`secrets.yaml` (preserving `*.example`, `*.sample`, `*.template`, and `*.dist`).
- **Secret Redaction**: Error messages, findings, test outputs, and reports pass through `redact_secrets` (`redaction.py`) to mask URL userinfo credentials, `Bearer` tokens, and `key=value` secrets.

## 4. Storage & Atomic Writes

- Local scan history and test baselines are stored per repository under `<repo>/.neuroverse/history.db` (`storage/db.py`) only when the optional server saves snapshots or tests run with history enabled. Read-only CLI `scan` / `diagnose` / `graph` commands do not create `.neuroverse/`.
- Atomic writes (`write_text_atomic` in `graph/serialization.py`) use `tempfile.NamedTemporaryFile` with exclusive creation in the target directory + `os.fsync` + `os.replace`, leaving zero stale `.tmp` artifacts.
