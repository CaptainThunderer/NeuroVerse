# NEUROVERSE — Distribution Architecture

**NEUROVERSE** — *See your code. Understand its connections.*

NEUROVERSE ships in three cleanly separated distribution profiles sharing the same offline-first, AI-free deterministic Python engine:

| Profile | Artifact / Extra | Contents | Target Use Case |
|---|---|---|---|
| **1. Core Python Library & CLI** | `neuroverse` (`neuroverse-0.2.0-py3-none-any.whl`) | Static scanner, AST / Tree-sitter parsers, dependency/cycle/call-chain/dead-code/complexity/hotspot/boundary/impact engine, graph builder, Markdown/JSON reports, CLI (`scan`, `graph`, `routes`, `diagnose`, `report`, `test`, `health`, `validate`, `schema`) | CI/CD pipelines, offline scripts, Python library integration |
| **2. Self-Contained Server + Dashboard** | `neuroverse[server]` | Profile 1 + FastAPI, Uvicorn, Watchdog, and bundled production frontend assets under `neuroverse/_static/` | Local interactive 3D Software Universe (`neuroverse launch <repo>`) without cloning source or building Node |
| **3. Windows Desktop Application** | `NEUROVERSE_0.2.0_x64-setup.exe` (Tauri v2 NSIS) | Native WebView2 shell (`desktop/src-tauri/`) with bundled `frontend/dist` + IPC sidecar manager spawning `neuroverse serve --ephemeral` | Standalone Windows desktop application |

---

## Self-Contained Dashboard Discovery (`_static`)

1. During package builds (`scripts/sync_static.py`), built Vite production assets (`frontend/dist/`) are copied into `src/neuroverse/_static/` and included in both wheel (`.whl`) and source distribution (`.tar.gz`) via `pyproject.toml` `[tool.setuptools.package-data]` and `MANIFEST.in`.
2. At runtime, `_resolve_static_dir()` in [app.py](file:///D:/Coding/NEUROVERSE/src/neuroverse/cli/app.py) resolves `importlib.resources.files("neuroverse").joinpath("_static")` first (serving directly from `site-packages/neuroverse/_static` regardless of current working directory), falling back to `frontend/dist` only in editable source checkouts.
3. Importing `neuroverse` or calling `scan_repository()` never imports `fastapi`, `uvicorn`, or `watchdog`, keeping the Python core lightweight.

---

## Artifact Locations

- **Python Wheel:** `dist/neuroverse-0.2.0-py3-none-any.whl` (`python -m build`)
- **Python Source Distribution:** `dist/neuroverse-0.2.0.tar.gz` (`python -m build`)
- **Windows NSIS Installer (Tauri):** `desktop/src-tauri/target/release/bundle/nsis/NEUROVERSE_0.2.0_x64-setup.exe` (`cd desktop && npx tauri build`)
- **GitHub Actions Artifacts (`.github/workflows/ci.yml`):**
  - `python-dist` (`python-distribution` job)
  - `windows-desktop-installer` (`windows-desktop` job)

---

## Known Limitations

- Native Windows Tauri compilation requires `rustc`, `cargo`, MSVC C++ Build Tools, and NSIS; on hosts without Rust/MSVC, use the `windows-desktop` GitHub Actions job.
- The Windows desktop application spawns the local `neuroverse[server]` Python environment via `NEUROVERSE_PYTHON` / `.venv` / `py -3` / `python` rather than embedding a standalone Python interpreter binary.
- Never publish to PyPI or upload public GitHub Releases automatically without explicit release authorization.
