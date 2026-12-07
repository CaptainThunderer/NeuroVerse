# NEUROVERSE

> **See your code. Understand its connections.**

NEUROVERSE is an offline-first, AI-free **Python library for software repository intelligence, static code analysis, architecture discovery, relationship analysis, and interactive 3D browser visualization**.

## What Problems NEUROVERSE Solves

Large codebases hide cross-module coupling, unused code, circular imports, mismatched frontend-to-backend APIs, and risky refactor targets. NEUROVERSE analyzes any repository **read-only and without executing target code** to map its structure, trace real relationships with source evidence, and let you explore the system interactively in a 3D browser workspace.

## Architecture

```
Repository (Read-Only)
  → Safe Scanner (.gitignore pruning, hashing, incremental cache, symlink/secret protection)
  → Language & Framework Discovery (Python AST, Tree-sitter JS/TS, Java/C/C++/PHP structural adapters, manifests)
  → Dependency & API Analysis (imports, cycles/SCCs, Flask/FastAPI/Django/Express/Next.js routes, fetch/axios matching)
  → Static Code Intelligence (call chains, dynamic relationship inference, dead code, complexity, hotspots, boundaries, impact, diagnostics)
  → Evidence-Backed Architecture Graph (nodes, edges, source references)
  → Interactive 3D Browser Visualization 2.0 (optional `neuroverse[viz]` FastAPI + React/Three.js bundle)
```

## Installation

NEUROVERSE requires **Python 3.11+**. End users installing built distributions do **not** need Node.js.

### Core Python Library & CLI (Minimal, Offline)

```powershell
pip install neuroverse
```

Core dependencies: `pydantic`, `typer`, `rich`, `pathspec`, `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`. Core imports never load FastAPI, Uvicorn, Watchdog, or web server modules.

### With Interactive 3D Browser Visualization

```powershell
pip install "neuroverse[viz]"
```

Includes `fastapi`, `uvicorn`, `watchdog`, and the pre-built Three.js web dashboard (`neuroverse/_static`). See [Installation Guide](docs/INSTALLATION.md) for source/editable and development setups.

## Python API

```python
from neuroverse import Project

project = Project("D:/Coding/MyProject")
result = project.scan()

# Evidence-backed architecture graph
graph = project.graph
print(f"{len(graph.nodes)} nodes, {len(graph.edges)} edges")

# Static code intelligence, change impact & optional offline security checks
impact = project.impact("src/app.py")
chain = project.call_chain("handle_request", direction="both", max_depth=4)
sec_findings = project.security_scan()
report_md = project.report()

# Launch local loopback (127.0.0.1) browser visualization (requires neuroverse[viz])
project.visualize()
```

*(Backwards-compatible aliases `Neuroverse` and `Neuron` remain exported alongside `Project`.)*

## CLI Usage

```powershell
neuroverse scan .                       # read-only repository scan & summary tables
neuroverse analyze .                    # full static intelligence (cycles, dead code, hotspots, boundaries, APIs)
neuroverse visualize .                  # start 127.0.0.1 server and open 3D Universe in browser (requires [viz])
neuroverse routes examples/api_fullstack
neuroverse graph . -o graph.json
neuroverse health .
neuroverse report . -o report.md        # Markdown diagnostic report
neuroverse test . --yes --baseline      # explicitly authorized test execution
neuroverse watch .                      # live file watcher (requires [viz])
neuroverse version
```

`neuroverse diagnose` and `neuroverse launch` remain supported aliases for `analyze` and `visualize`.

## Supported Languages & Frameworks

- **Full AST Analysis (`full_ast`):** Python (`ast`), JavaScript, TypeScript, JSX, TSX (`tree-sitter`)
- **Structural Analysis (`structural`):** Java, C, C++, PHP (comment/string-aware structural parsing; unsupported full-AST complexity metrics remain `None`)
- **Manifest & File Classification (`manifest_only` / `file_only`):** `pyproject.toml`, `requirements*.txt`, `package.json`, JSON, YAML, TOML, INI, HTML, CSS, Markdown
- **Framework & API Route Discovery:** Flask, FastAPI, Django, Express.js, Next.js (App & Pages Routers), and JS/TS frontend clients (`fetch`, `axios`)

## Static Analysis Capabilities

- Multi-level caller/callee tracing (`Call Chains`) with cycle & unresolved call tracking
- Circular dependency & Tarjan Strongly Connected Component (SCC) detection
- Conservative dead-code detection with framework, test, and decorator protections
- Deterministic complexity metrics (cyclomatic complexity, nesting depth, LOC, parameter/method counts)
- Structural coupling & complexity hotspot scoring (`0–100`)
- Configurable architecture boundary & layering rule analysis
- Transitive change-impact simulation across files, modules, routes, features, and tests
- Syntax-highlighted Source Viewer & Progressive 3D Holographic Visualization

## Limitations & Accuracy Boundaries

- Static analysis never executes scanned repository code; dynamic dispatch, runtime monkey-patching, or reflection calls are flagged conservatively as heuristic or unresolved rather than fabricated as confirmed edges.
- Built-in security diagnostics (`Project.security_scan()`, `NV-SEC-001`–`NV-SEC-005`) are conservative offline pattern checks and are not a substitute for dedicated SAST/penetration testing.
- Optional Tauri desktop companion (`desktop/`) targets Windows only; macOS and Linux desktop builds are not supported in 1.0.0.
- Repository `health` remains `unknown` / `not_tested` for runtime dimensions until tests are explicitly authorized (`--yes` / `authorized=True`).
- On repositories exceeding `10,000` dense modules, enable `ScanConfig(incremental_cache=True, cache_dir=...)` or `--exclude` for faster repeat scans.

## Bundled Examples

Explore ready-made sample repositories under `examples/`:
- `examples/api_fullstack` — Multi-framework Flask + FastAPI + Django + React JS/TS app
- `examples/flask_react_app` — Flask backend with React frontend & tests
- `examples/problem_repo` — Deliberate parse errors, undeclared imports, and secret-redaction fixtures
- `examples/src_layout_package` — Standard Python `src/` layout package

## Safety Guarantees

- Read-only scanning; `.gitignore` rules respected; symlinks outside the repository root are never followed.
- Sensitive credential files (`.env`, `*.pem`, `*.key`, `*.jks`, `.git-credentials`, etc.) are blocked from snippet/Source Viewer access while `.env.example`/sample templates remain inspectable; manifest values and Bearer tokens are redacted.
- Local browser visualization server binds strictly to `127.0.0.1` (`allow_network=False`), validates loopback `Origin` headers, and passes per-session tokens via URL fragment (`#token=...`) scrubbed immediately from browser history.

## Documentation

- [Installation Guide](docs/INSTALLATION.md)
- [Quickstart Workflow](docs/QUICKSTART.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Security Model](docs/SECURITY.md) & [SECURITY.md](SECURITY.md)
- [Performance & Scaling](docs/PERFORMANCE.md)
- [Migration Guide (0.2.0 to 1.0.0)](docs/MIGRATION_0.2_TO_1.0.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Release Guide](docs/RELEASE_GUIDE.md) & [CONTRIBUTING.md](CONTRIBUTING.md)
