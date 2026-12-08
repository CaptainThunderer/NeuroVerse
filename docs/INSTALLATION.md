# Installation Guide

NEUROVERSE requires **Python 3.11 or newer**. End users installing built packages do not need Node.js.

## Option A — Core Python Library & CLI (Minimal, Offline)

Use this for programmatic Python analysis, CLI scans, JSON/graph exports, and Markdown diagnostic reports without HTTP server or visualization dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install neuroverse
# or editable from source:
python -m pip install -e .
```

Verify installation (note: the version subcommand is `version`, not `--version`):

```powershell
neuroverse version
neuroverse --help
# Or, if your Scripts folder is not on PATH:
python -m neuroverse version
python -m neuroverse --help
```

Core dependencies: `pydantic`, `typer`, `rich`, `pathspec`, `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`.  
FastAPI, Uvicorn, Watchdog, and AI frameworks are not installed or imported.

## Option B — Browser 3D Visualization (`[viz]`)

Use this to launch the local loopback (`127.0.0.1`) visualization server and 3D dashboard via `project.visualize()` or `neuroverse visualize`:

```powershell
python -m pip install "neuroverse[viz]"
```

If installing editable from a Git checkout rather than a packaged wheel, build the frontend bundle once:

```powershell
python -m pip install -e ".[viz]"
cd frontend
npm ci
npm run build
cd ..
```

Verify browser visualization:

```powershell
neuroverse visualize examples/api_fullstack
# or:
python -m neuroverse visualize examples/api_fullstack
```

*(Note: `neuroverse[server]` remains supported as an alias for `neuroverse[viz]`.)*

## Windows Onboarding Notes (PowerShell & VS Code Terminal)

- **Why `python -m pip` is recommended:** Windows Application Control or organizational security policies may block direct `pip.exe` execution. Running `python -m pip install ...` uses the trusted `python` interpreter directly without modifying or weakening security policies.
- **If `neuroverse` is not recognized:** When installing outside a virtual environment, Python may place console scripts in your user `Scripts` folder (for example `%APPDATA%\Python\Python3xx\Scripts`), which might not be on `PATH`.
  1. Inspect your active Scripts path:
     ```powershell
     python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
     ```
  2. Always available immediately without editing `PATH`:
     ```powershell
     python -m neuroverse version
     python -m neuroverse --help
     python -m neuroverse scan .
     python -m neuroverse visualize .
     ```
  3. Optionally add that `Scripts` directory to your user `PATH` in Windows *Environment Variables* (or temporarily for the current PowerShell session: `$env:Path += ";" + (python -c "import sysconfig; print(sysconfig.get_path('scripts'))")`), then restart your terminal. NEUROVERSE never modifies `PATH` automatically.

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
