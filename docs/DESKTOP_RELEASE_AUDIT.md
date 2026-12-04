# NEUROVERSE — Desktop Release & Distribution Audit

**Workspace:** `D:\Coding\NEUROVERSE`  
**Audit Baseline Commit:** `21907bec9ed53fed8c273186bbdfce7688779785`  
**Tauri Target Version:** Tauri v2 (`@tauri-apps/cli ^2.1.0`, `tauri = "2"`, `tauri-plugin-dialog = "2"`)

---

## 1. Local Toolchain & Prerequisite Audit

Verified directly on the local Windows host (`D:\Coding\NEUROVERSE`):

| Component | Status | Observed Version / Path |
|---|---|---|
| Git | Present | Branch `main`, clean working tree at `21907be` |
| Node.js | Present | `v24.16.0` (`C:\Program Files\nodejs\node.exe`) |
| npm | Present | `11.13.0` (`C:\Program Files\nodejs\npm.ps1`) |
| Python | Present | `Python 3.11.9` (`...\Python311\python.exe` and `.venv`) |
| Rust (`rustc` / `cargo` / `rustup`) | **Missing** | Not installed on host (`MISSING`) |
| Visual Studio / MSVC C++ Build Tools | **Missing** | Neither `Program Files\Microsoft Visual Studio` nor `(x86)` present |
| NSIS (`makensis.exe`) | **Missing** | Not installed on host (`False`) |
| `desktop/node_modules` | **Missing** | Not yet installed in `desktop/` |

**Implication:** Frontend bundling (`tsc -b && vite build`) and Python wheel/sdist builds work natively on this host, whereas compiling the native Rust/Tauri Windows binary and installer requires `rustc`/`cargo`, MSVC C++ Build Tools (with Windows SDK), and Tauri CLI dependencies — configured in GitHub Actions (`windows-latest`) and documented as a local prerequisite.

---

## 2. Configuration & Source Audit Findings

### 2.1 `desktop/src-tauri/Cargo.toml`
- `name = "neuroverse-desktop"`, `version = "0.2.0"`, `edition = "2021"`.
- `description = "NEUROVERSE — Offline, AI-Free 3D Software Repository Intelligence"`.
- Dependencies: `tauri = "2"`, `tauri-plugin-dialog = "2"`, `serde = "1"`, `serde_json = "1"`.

### 2.2 `desktop/src-tauri/tauri.conf.json`
- `productName = "NEUROVERSE"`, `version = "0.2.0"`, `identifier = "dev.neuroverse.desktop"`.
- Frontend build hooks: `beforeBuildCommand = "npm --prefix ../frontend run build"`, `frontendDist = "../../frontend/dist"`.
- Window defaults: `1440x900` (`minWidth: 1024`, `minHeight: 680`), title `"NEUROVERSE — Software Universe"`.
- Security CSP restricts origins to `'self'`, `http://127.0.0.1:*`, and `ws://127.0.0.1:*`.
- **Gap 1 — Missing Icons:** `desktop/src-tauri/icons/` does not exist and `bundle.icon` is not configured. Tauri Windows bundling fails without `icon.ico` and PNG icon assets.
- **Gap 2 — Broad Bundler Target:** `bundle.targets` is `"all"`. Configuring explicit Windows target (`["nsis"]`, or `["nsis", "msi"]`) ensures predictable Windows installer output (NSIS per-user `.exe` installer needs no UAC elevation and avoids WiX heat/harvest issues).

### 2.3 `desktop/src-tauri/src/lib.rs` (Python Sidecar Lifecycle)
- **Gap 3 — Indefinite Blocking Read:** `spawn_python_sidecar()` uses `for line in reader.lines()` synchronously without a timeout; if the Python child hangs prior to emitting `NEUROVERSE_READY`, desktop startup freezes indefinitely.
- **Gap 4 — Narrow Python Discovery:** Only checks `NEUROVERSE_PYTHON` or bare `"python"`; does not probe virtualenvs or the Windows `py -3` launcher.
- **Gap 5 — Unfriendly Startup Panic:** Failures call `panic!(...)` before Tauri's window/dialog system initializes, leaving GUI users with no visible error dialog when launched from a shortcut.
- **Gap 6 — Console Flash & Lost Stderr on Windows:** Spawning `python` on Windows without `CREATE_NO_WINDOW` (`0x08000000`) flashes a console window; `Stdio::inherit()` loses stderr diagnostics in GUI mode.
- **Gap 7 — Exit Cleanup:** `WindowEvent::Destroyed` kills the child, but hooking `RunEvent::Exit` / `RunEvent::ExitRequested` as well ensures zero orphaned Python processes across all exit paths.

### 2.4 Frontend & IPC (`frontend/src/api/client.ts`)
- `resolveConnection()` already checks `window.__TAURI_INTERNALS__.invoke("get_backend_connection")` first and falls back cleanly to `#token=` URL fragment + `sessionStorage` for standalone browser launches.
- `vite.config.ts` outputs production bundle to `frontend/dist` (`sourcemap: false`).

### 2.5 Self-Contained Python Packaging (`pyproject.toml`, `src/neuroverse/cli/app.py`)
- **Gap 8 — Wheel Lacks Dashboard Assets:** `src/neuroverse/_static` does not exist during `python -m build`, and `pyproject.toml` has no `[tool.setuptools.package-data]` rule for `_static/**`. Consequently, `pip install neuroverse[server]` outside the source repository falls back to API-only mode with a warning instead of serving the 3D web dashboard.
- **Gap 9 — Resource Discovery:** `_resolve_static_dir()` uses relative `Path(__file__).parents[...]` checks rather than `importlib.resources` first.

### 2.6 GitHub Actions (`.github/workflows/ci.yml`)
- **Gap 10 — Missing Release Validation Jobs:** Existing CI validates only Python (`3.11`, `3.12`, `3.13`) `ruff`, `mypy`, and `pytest`. It does not validate the frontend TypeScript/Vite build, self-contained wheel/sdist dashboard asset bundling in a clean isolated venv, or Windows Tauri installer generation.
