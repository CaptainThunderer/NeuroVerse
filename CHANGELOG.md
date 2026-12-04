# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/);
versioning: [SemVer](https://semver.org/). The JSON schema has its own `schema_version`.

## [0.2.0] - Unreleased

### Added (Windows Desktop Release & Self-Contained Distribution)
- **Self-Contained Python Dashboard**: Added `scripts/sync_static.py`, `MANIFEST.in`, and `[tool.setuptools.package-data]` bundling `neuroverse/_static/**` into wheel and sdist artifacts, resolved at runtime via `importlib.resources` in `_resolve_static_dir()`.
- **Windows Desktop Hardening**: Added NEUROVERSE PNG/ICO desktop icons (`desktop/src-tauri/icons/`), NSIS `currentUser` installer configuration in `tauri.conf.json`, and hardened `desktop/src-tauri/src/lib.rs` with multi-candidate Python discovery, `CREATE_NO_WINDOW`, `20s` non-blocking readiness timeout, native error dialogs, stderr capture, non-breaking stdout draining, and clean shutdown across `WindowEvent::Destroyed` / `RunEvent::Exit`.
- **Extended CI Release Pipeline**: Added independent `Frontend Build`, `Python Distribution`, and `Windows Desktop (Tauri)` validation jobs in `.github/workflows/ci.yml` alongside the Python `3.11`/`3.12`/`3.13` matrix.
- **Distribution & Desktop Docs**: Added `docs/DESKTOP_RELEASE_AUDIT.md`, `docs/DESKTOP_INSTALLATION.md`, and `docs/DISTRIBUTION.md`, and updated `docs/RELEASE_GUIDE.md`, `README.md`, and `CHANGELOG.md`.

### Added (Production Readiness & Release Hardening)
- Clean wheel (`py3-none-any.whl`) and source (`tar.gz`) package verification plus complete `[project.urls]` metadata.
- Security hardening: `#token=` URL fragment authentication with `window.history.replaceState` scrubbing, HTTP `Origin` validation, `run_server` loopback host enforcement (`allow_network=False`), Bearer redaction in `redact_secrets`, expanded sensitive credential patterns, and race-free exclusive `NamedTemporaryFile` atomic writes.
- Performance & reliability: threaded file hashing (`ThreadPoolExecutor`) yielding ~3× speedup at 5,000 files, web-framework-gated Python route parsing, $O(1)$ cross-module dead-code reference index, and graceful recovery for corrupted SQLite history DBs or missing `[server]` extras.
- Governance & operations docs: `CONTRIBUTING.md`, `SECURITY.md`, `docs/INSTALLATION.md`, `docs/QUICKSTART.md`, `docs/SECURITY.md`, `docs/PERFORMANCE.md`, `docs/TROUBLESHOOTING.md`, `docs/RELEASE_GUIDE.md`, `docs/PRODUCTION_READINESS_AUDIT.md`, and `docs/PRODUCTION_READINESS_REPORT.md`.

### Added (Static Analysis & Code Intelligence)
- **M14.1 Call Chain Exploration**: Multi-level caller/callee tracing (`call_chains.py`), route-to-handler resolution, recursive cycle detection, and unresolved call separation (`POST /api/intelligence/call-chain`, `Neuroverse.call_chain()`).
- **M14.2 Conservative Dead-Code Detection**: Unused imports, functions, classes, methods, exports, and modules (`dead_code.py`) with `confirmed` / `likely` / `uncertain` confidence and framework/entry-point/test/decorator protections.
- **M14.3 Cycles & SCCs**: Elementary cycles with import line/statement evidence and Tarjan Strongly Connected Components across Python and JS/TS.
- **M14.4 Deterministic Complexity Metrics**: Python AST & JS/TS Tree-sitter cyclomatic complexity, logical nesting depth, LOC, parameter count, class method count, and configurable thresholds (`ScanConfig`), omitting unsupported metrics (`None`) rather than reporting zeros.
- **M14.5 Code Hotspots**: Deterministic `0–100` structural coupling/complexity ranking (`hotspots.py`) with itemized indicator breakdowns.
- **M14.6 Architecture Boundary Analysis**: Configurable `BoundaryRule` & `layer_order` rules, cross-subsystem private import checks, subsystem SCCs, high coupling, and excessive responsibility findings (`boundaries.py`).
- **M14.7 Change Impact Simulation**: Extended `ImpactReport` with circular dependency involvement, related complexity metrics, and target hotspot score.
- **M14.8 Frontend Integration**: 7-tab `IntelligenceDrawer` synchronized with the 3D holographic universe and M13 `SourceViewerPanel`, plus interactive SVG call-chain visualization.

### Added (M2–M13)
- Route discovery: Flask (`route`, verb decorators, blueprints, `register_blueprint`), FastAPI
  (`APIRouter`, `include_router`, nested routers, `api_route`), Django (`urlpatterns`, `include`, `re_path`).
- Frontend API discovery (`fetch`, `axios`, `axios.create`, `axios.defaults.baseURL`, constants,
  templates, concatenation, env-based bases reported as unresolved) with a small lexer that ignores comments and strings.
- Matching with `confirmed` / `heuristic` / `method_mismatch` and an explicit reason.
- Findings with stable, line-independent IDs: unmatched API call, unreferenced route, method mismatch, dynamic endpoint.
- Graph: `route` nodes, `defines_route` and `calls_api` edges (all evidenced); warning-level findings set node health to `warning`.
- `neuroverse routes` command; schema version 1.1 (additive: `api`, `findings`; 1.0 documents still load).
- `api_fullstack` example (Flask + FastAPI + Django + React JS/TS).

### Fixed
- Suffix matching of calls with unresolved base URLs matched any route ending in a parameter; it now requires an equal literal segment.

## [0.1.0] - Unreleased (milestone M1)

### Added
- Safe repository scanner: `.gitignore` (nested, negation), built-in excludes, venv detection,
  symlinks never followed, file-count and file-size limits, refusal of filesystem root / home.
- Language, file-role and sensitive-file classification; SHA-256 hashing.
- Python module/import discovery via `ast`, with resolution confidence and ambiguity reporting.
- Manifest discovery: `pyproject.toml`, `requirements*.txt`, `package.json`.
- Evidence-based framework detection (Flask, FastAPI, Django, React, Vue, ... see `scanner/frameworks.py`).
- Evidence-backed architecture graph with integrity validation.
- Versioned JSON output (`schema_version` 1.0): scan result and standalone graph document.
- Conservative health model: unknown/not-tested can never aggregate to healthy.
- Typer CLI: `scan`, `graph`, `health`, `validate`, `schema`, `version`.
- Analyzer extension point and registry; `Neuron` facade; example repositories.

### Not included (planned)
Route analysis, test execution, regression detection, dependency health, diagnostics, AI,
desktop application, `launch`/`diagnose`/`report`/`test` commands, lockfile parsing, JS/TS import analysis.
