# Installation Guide

NEUROVERSE requires **Python 3.11 or newer**. The interactive 3D web dashboard requires **Node.js 18+** when building from source.

## Option A — Core Python Library & CLI (Minimal, Offline)

Use this when you only need CLI scanning, JSON/Markdown reports, graph exports, or programmatic Python static analysis without running a local HTTP server:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

Verify installation:

```powershell
neuroverse version
neuroverse --help
```

Core dependencies: `pydantic`, `typer`, `rich`, `pathspec`, `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`.  
No FastAPI, Uvicorn, Watchdog, AI frameworks, or network services are installed or imported.

## Option B — Full Dashboard & Local Server

Use this to run `neuroverse launch` and the interactive 3D visualization interface:

```powershell
pip install -e ".[server]"
cd frontend
npm install
npm run build
cd ..
```

Verify dashboard launch:

```powershell
neuroverse launch examples/api_fullstack
```

## Option C — Development & Test Suite

Installs `pytest`, `ruff`, `mypy`, `build`, `httpx`, and `[server]`:

```powershell
pip install -e ".[dev]"
```

## Option D — Building Distributable Wheel & Source Archive

```powershell
pip install build
python -m build
```

Artifacts are written to `dist/neuroverse-<version>-py3-none-any.whl` and `dist/neuroverse-<version>.tar.gz`.
*(Note: Pre-built `frontend/dist` assets are generated separately via `npm run build` in `frontend/` and are not bundled inside the lightweight core Python wheel.)*

## Option E — Optional Tauri Desktop Companion (Windows)

The optional native shell in `desktop/` requires:
1. Built Python environment with `neuroverse[server]` installed on `PATH` (or `NEUROVERSE_PYTHON` pointing to `.venv\Scripts\python.exe`).
2. Built `frontend/dist` (`cd frontend && npm install && npm run build`).
3. [Rust toolchain](https://rustup.rs/) (`rustc` and `cargo`) and Microsoft Edge WebView2 Runtime.

```powershell
cd desktop
npm install
npx tauri build
```
