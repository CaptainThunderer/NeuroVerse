# NEUROVERSE

> **See your code. Understand its connections.**

NEUROVERSE is an offline-first, AI-free **Python library, CLI, 3D web dashboard, and Windows desktop application for software repository structure analysis, code relationship discovery, and architecture intelligence**.

It scans software repositories **read-only**, discovers languages, frameworks, Python and JS/TS classes/functions, internal & external dependencies, circular imports & SCCs, multi-level call chains, conservative dead-code candidates, deterministic complexity & hotspot scores, architecture boundaries, backend routes (Flask, FastAPI, Django), frontend API calls (JS/TS `fetch`/`axios`), feature clusters, and change-impact relationships, and renders the resulting evidence-backed graph as an interactive **3D Software Universe**.

## Architecture

```
Repository
  → Scanner (safe traversal, .gitignore, hashing, language & framework detection)
  → Language Parsers & Symbol Extraction (Python AST, Tree-sitter JS/TS, Complexity)
  → Import & Dependency Analysis (internal modules, declared vs installed, cycles & SCCs)
  → Route / API Analysis (Flask/FastAPI/Django + JS/TS matching)
  → Static Intelligence (Call Chains, Dead Code, Hotspots, Architecture Boundaries, Impact)
  → Relationship Engine & Graph Builder (evidence-backed nodes & edges)
  → 3D Visualization (React + TypeScript + Three.js + Source Viewer + Code Intelligence)
```

- **Option A — Python Library & Self-Contained Dashboard** (`neuroverse`, `neuroverse[server]`): Zero AI dependencies, zero network requirements; bundled `_static` dashboard works from wheel installs without cloning source. See [DISTRIBUTION.md](file:///D:/Coding/NEUROVERSE/docs/DISTRIBUTION.md).
- **Option B — Windows Desktop Application** (`desktop/`): Native Tauri v2 (`Microsoft Edge WebView2`) shell with NSIS installer (`NEUROVERSE_0.2.0_x64-setup.exe`) and loopback Python sidecar management. See [DESKTOP_INSTALLATION.md](file:///D:/Coding/NEUROVERSE/docs/DESKTOP_INSTALLATION.md).

## Windows Installation (PowerShell)

### Core Python Library & CLI

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
```

### With Optional Server, 3D Web UI & Dev Tools

```powershell
pip install -e ".[server,dev]"

cd frontend
npm install
npm run build
cd ..

neuroverse launch .
```

### Optional Tauri Desktop App (Windows)

Requires the Rust toolchain (`winget install Rustlang.Rustup`) and Microsoft Edge WebView2:

```powershell
cd desktop
npm install
npx tauri build
```

## CLI Usage

```powershell
neuroverse scan .                       # summary tables
neuroverse scan . -o scan.json          # full versioned JSON
neuroverse routes examples/api_fullstack
neuroverse graph . -o graph.json
neuroverse health .
neuroverse diagnose .                   # static architecture & API diagnostics
neuroverse test . --yes --baseline      # explicitly authorized test run
neuroverse report . -o report.md        # Markdown diagnostic report
neuroverse watch .                      # live Watchdog file monitor (requires [server])
neuroverse launch .                     # local FastAPI/WS + 3D Universe UI (requires [server])
neuroverse version
neuroverse schema scan-result
```

## Public Python API

```python
from neuroverse import Neuroverse

project = Neuroverse(".")
scan = project.scan()
diagnostics = project.diagnose()
impact = project.impact("src/neuroverse/project.py")
chain = project.call_chain("Neuroverse.scan")
print(scan.health.status, len(diagnostics), len(scan.static_analysis.hotspots), impact.summary)
```

## Safety Guarantees

- Read-only static scanning by default; repository code is never imported or executed during scans.
- Explicit user authorization required before executing any test suite (`--yes` / `authorized=True`).
- Loopback-only (`127.0.0.1`) server binding with random session tokens passed via URL fragments (`#token=...`) and path-confined `/api/source` access blocking `.env` and credential files.

## Documentation

- [Installation Guide](docs/INSTALLATION.md) (core, `[server]`, wheel builds, optional Tauri desktop)
- [Quickstart Workflow](docs/QUICKSTART.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Security Model](docs/SECURITY.md) & [SECURITY.md](SECURITY.md)
- [Performance & Scaling](docs/PERFORMANCE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Release Guide](docs/RELEASE_GUIDE.md) & [CONTRIBUTING.md](CONTRIBUTING.md)
- Symlinks outside the repository root are never followed.
- Credential-like files (`.env`, `*.pem`, `*.key`) are never opened; secrets are redacted from manifest values and error messages.
- Local API binds to `127.0.0.1` with ephemeral ports, per-session random tokens, and WebSocket Origin validation.
