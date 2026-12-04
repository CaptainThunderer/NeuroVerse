# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/);
versioning: [SemVer](https://semver.org/). The JSON schema has its own `schema_version`.

## [0.2.0] - Unreleased (milestone M2)

### Added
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
