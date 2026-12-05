# Installation Guide

NEUROVERSE requires **Python 3.11 or newer**. End users installing built packages do not need Node.js.

## Option A — Core Python Library & CLI (Minimal, Offline)

Use this for programmatic Python analysis, CLI scans, JSON/graph exports, and Markdown diagnostic reports without HTTP server or visualization dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install neuroverse
# or editable from source:
pip install -e .
```

Verify installation:

```powershell
neuroverse version
neuroverse --help
```

Core dependencies: `pydantic`, `typer`, `rich`, `pathspec`, `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`.  
FastAPI, Uvicorn, Watchdog, and AI frameworks are not installed or imported.

## Option B — Browser 3D Visualization (`[viz]`)

Use this to launch the local loopback (`127.0.0.1`) visualization server and 3D dashboard via `project.visualize()` or `neuroverse visualize`:

```powershell
pip install "neuroverse[viz]"
```

If installing editable from a Git checkout rather than a packaged wheel, build the frontend bundle once:

```powershell
pip install -e ".[viz]"
cd frontend
npm ci
npm run build
cd ..
```

Verify browser visualization:

```powershell
neuroverse visualize examples/api_fullstack
```

*(Note: `neuroverse[server]` remains supported as an alias for `neuroverse[viz]`.)*

## Option C — Development & Test Suite

Installs `pytest`, `pytest-cov`, `ruff`, `mypy`, `build`, `httpx`, and `[viz]`:

```powershell
pip install -e ".[dev]"
```

## Option D — Building Self-Contained Wheel & Source Archive

```powershell
cd frontend
npm ci
npm run build
cd ..
python scripts/sync_static.py
python -m build
```

Artifacts are written to `dist/neuroverse-<version>-py3-none-any.whl` and `dist/neuroverse-<version>.tar.gz`, with production dashboard assets bundled under `neuroverse/_static/`.
