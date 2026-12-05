# NEUROVERSE — Production Readiness Audit

> **Historical Note:** Point-in-time audit snapshot recorded prior to the Python-first (`[viz]`) packaging consolidation; see `README.md` and `docs/INSTALLATION.md` for current installation profiles.

**Audit target:** `D:\Coding\NEUROVERSE` (`HEAD` at audit start: `64923565bb7423815f96023beaa456c555c55e2b`)  
**Scope:** Complete evaluation across architecture, packaging, core/optional/frontend dependencies, Tauri desktop shell, local API security, configuration, persistence, error handling, CI, automated tests, and documentation.

---

## Executive Architecture Summary

- **Core Python library (`src/neuroverse/`)**: Offline, AI-free static scanner using `pydantic`, `typer`, `rich`, `pathspec`, and `tree-sitter` (+ JS/TS grammars). Never executes scanned source code; uses `os.scandir`, `.gitignore` pruning, `O_NOFOLLOW`, and AST/Tree-sitter parsing.
- **Optional server (`neuroverse[server]`)**: Loopback `127.0.0.1` FastAPI + Uvicorn + Watchdog service (`src/neuroverse/server/`), authenticated with a random 256-bit URL-safe per-session token and protected against directory traversal, symlink escapes, and credential reads (`source.py`).
- **Web dashboard (`frontend/`)**: React 18 + TypeScript + Vite + Tailwind + Three.js (`@react-three/fiber`, `@react-three/drei`) with progressive LOD visualization, Source Viewer, and Code Intelligence panels.
- **Optional desktop shell (`desktop/`)**: Tauri v2 wrapper spawning `python -m neuroverse serve --ephemeral` as a child process and querying connection metadata via IPC.

---

## Findings by Severity

### Critical Issues

1. **Inaccurate AI Claim in Desktop Package Metadata** (`desktop/src-tauri/Cargo.toml:4`)
   - `description` currently reads `"NEUROVERSE — AI-Powered 3D Software Repository Intelligence"`, contradicting NEUROVERSE's strict AI-free, deterministic design rule.
   - **Action**: Update description to reflect AI-free, offline repository intelligence.
2. **Wheel/Non-Editable `neuroverse launch` Static Dashboard Gap** (`pyproject.toml`, `src/neuroverse/cli/app.py:452`)
   - `launch` checks `Path(__file__).resolve().parents[3] / "frontend" / "dist"`, which only exists inside a source repository checkout (editable install), not inside a wheel installed via `pip install`.
   - When `frontend/dist` is absent, `launch` still spawns the server and opens a browser tab to `/` returning `404 {"detail":"Not Found"}` without clear guidance.
   - **Action**: Package built static web assets or support bundled static asset discovery cleanly, and warn explicitly with clear dashboard/API-only messaging when static assets are unavailable.

### High-Priority Issues

3. **Session Token Exposure in Launch Query String** (`src/neuroverse/cli/app.py:454`, `frontend/src/api/client.ts`)
   - `neuroverse launch` currently constructs `http://127.0.0.1:<port>/?token=<secret>`, placing the bearer secret in URL query parameters and browser history.
   - **Action**: Use URL hash fragment (`#token=<secret>`) so HTTP requests/logs/`Referer` headers never carry the token, and immediately scrub it via `window.history.replaceState` in `client.ts` while retaining query fallback only where explicitly passed.
4. **Loopback Binding Enforcement** (`src/neuroverse/server/app.py`)
   - `run_server(host=...)` relies on caller default `"127.0.0.1"` without actively rejecting non-loopback hosts unless explicitly authorized.
   - **Action**: Enforce loopback host validation (`127.0.0.1`, `localhost`, `::1`) by default (`allow_network: bool = False`).
5. **Missing Optional Extras Error Handling in CLI** (`src/neuroverse/cli/app.py`)
   - Running `neuroverse launch`, `serve`, or `watch` in a core-only installation raises a raw Python `ModuleNotFoundError` traceback if `fastapi`/`uvicorn`/`watchdog` are absent.
   - **Action**: Catch `ImportError` on optional dependencies cleanly and exit with actionable `pip install "neuroverse[server]"` instructions.
6. **Persistent SQLite Corruption / Read-Only Recovery** (`src/neuroverse/storage/db.py`, `src/neuroverse/server/app.py`)
   - Corrupted `.neuroverse/history.db`, invalid stored JSON, or read-only target roots can raise unhandled `sqlite3.DatabaseError` / `OSError` during `/api/scan`, `/api/history`, or `api/history/{id}`.
   - **Action**: Gracefully catch DB corruption and read-only filesystem errors with safe logging and structured HTTP/CLI error handling without crashing active scans.
7. **Tauri Sidecar Startup Hanging Risk** (`desktop/src-tauri/src/lib.rs`)
   - `spawn_python_sidecar()` panics via `.expect()` on missing Python and reads stdout indefinitely if the child process exits before emitting `NEUROVERSE_READY`.
   - **Action**: Guard child startup cleanly (note: native Rust compilation requires Rust toolchain, absent in the local environment).

### Medium-Priority Improvements

8. **Credential Pattern & Secret Redaction Gaps** (`src/neuroverse/scanner/classify.py`, `src/neuroverse/redaction.py`)
   - Add common credential filenames (`.git-credentials`, `.htpasswd`, `*.jks`, `*.keystore`, `*service-account*.json`, `secrets.yml`, `secrets.yaml`) to `_SENSITIVE_PATTERNS` (preserving `.example`/`.sample`/`.template`/`.dist` exemptions), and redact `Bearer <token>` strings in `redact_secrets`.
9. **Temp File Uniqueness During Atomic Writes** (`src/neuroverse/graph/serialization.py`)
   - `write_text_atomic` uses deterministic `<name>.tmp` rather than an exclusive temp file via `tempfile.NamedTemporaryFile(dir=..., delete=False)`.
10. **Deleted/Vanishing File Resilience Mid-Scan** (`src/neuroverse/scanner/pipeline.py`, `analyzers/`)
    - Explicitly audit/test disappearing files or permission errors between discovery (`walk`) and hashing/parsing (`_describe_file` / analyzers).
11. **Missing Governance & Release Documentation**
    - Root lacks `CONTRIBUTING.md` and `SECURITY.md`; `docs/` lacks dedicated `INSTALLATION.md`, `QUICKSTART.md`, `SECURITY.md`, `PERFORMANCE.md`, `TROUBLESHOOTING.md`, `RELEASE_GUIDE.md`, and `cli/app.py` module docstring still references pre-release M1 notes.
12. **Clean Wheel & Core-Only Packaging Verification**
    - Build `sdist` and `wheel` cleanly (`python -m build`) and validate isolated virtual environment installation (`core` vs `[server]` vs `[dev]`).

### Low-Priority Cleanup

13. **`PytestCollectionWarning` on Enums** (`src/neuroverse/models/testing.py`)
    - Setting `__test__ = False` on `TestFramework` and `TestCaseStatus` suppresses benign pytest collection warnings cleanly without modifying behavior.
14. **Verify Optional Server Imports Isolation**
    - Confirm automated check guarantees importing `neuroverse` and running `scan_repository` never imports `fastapi`, `uvicorn`, `watchdog`, or `httpx`.
