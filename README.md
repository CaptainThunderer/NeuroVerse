# NEUROVERSE

> **See your code. Understand its connections.**

[![Latest Release](https://img.shields.io/github/v/release/CaptainThunderer/NeuroVerse?label=release)](https://github.com/CaptainThunderer/NeuroVerse/releases/tag/v3.0.0)
[![PyPI version](https://img.shields.io/pypi/v/neuroverse.svg)](https://pypi.org/project/neuroverse/)
[![Python versions](https://img.shields.io/pypi/pyversions/neuroverse.svg)](https://pypi.org/project/neuroverse/)
[![CI](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/ci.yml/badge.svg?branch=python-library)](https://github.com/CaptainThunderer/NeuroVerse/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/LICENSE)

NEUROVERSE is an offline-first, AI-free **Software Engineering Intelligence Platform** (Python library, CLI, and optional 3D architecture visualization) for read-only repository understanding, static code analysis, architecture and dependency discovery, data-flow & conservative taint analysis, flow tracing, and change-impact simulation.

### Highlights in 3.0.0
- **Runtime Observation & Dynamic Intelligence:** Additive JSONL trace schema `1.1`, bounded privacy-preserving `RuntimeEventCollector` (zero raw arguments/returns/secrets), controlled synthetic Python observer (`sys.setprofile` + exception tracing), static/runtime identity correlation (`both`, `static_only`, `runtime_only`, `ambiguous`, `unresolved`), Node.js runtime capability detection, and metadata-only dynamic taint analysis (`POST /api/intelligence/runtime/dynamic-taint`).
- **Trusted Isolation Architecture:** Vendor-neutral `VerifiedRuntimeProvider` contract and 11-state audit machine, safe read-only repository snapshot staging (`src/neuroverse/testing/snapshot.py`), and a lazily imported pure-stdlib Windows-native AppContainer + Job Object adapter (`src/neuroverse/testing/native/_windows.py`) verified by live boundary probes on Windows 11 Home — zero Docker, WSL, or extra dependencies. `TRUSTED_ISOLATION_PROVIDERS` remains empty by default (fail-closed) until independently registered.

### Highlights in 2.2.1
- **CLI Reliability & Discoverability:** Restored global `--version` / `-V` and added global `-h` / `--help` across the root CLI and all 22 public subcommands, backed by isolated wheel launcher verification on Linux and Windows CI, corrected `README.md` command signatures (`coverage --report`, `trace --file`, Markdown-only `report`), and ANSI-safe regression tests in `tests/test_cli_v3.py`.

### Highlights in 2.2.0
- **Python & JS/TS Data-Flow and Taint Intelligence:** Intraprocedural and interprocedural data-flow & conservative taint analysis across Python (`ast`), JavaScript, TypeScript, and TSX (Tree-sitter), with **advisory-only** sanitizers (`confidence="low"` with context caveats).
- **Advanced JS/TS Module Resolution:** Multi-level ES module barrel chains (named, aliased, default, star, namespace re-export member chaining), strict `ambiguous` star-export detection, offline CommonJS (`require`, `exports.*`, `module.exports`), literal `await import('./mod')` resolution, and end-to-end `resolution_chain` evidence.
- **Unified Intelligence Workspaces & Theme System:** Interactive Dependencies (manifest/lockfile reconciliation), Diff Impact, Coverage (`coverage.py` JSON / LCOV), API Specs (OpenAPI / GraphQL / Proto), Data Flow (with Resolution Chains & Ambiguity), Taint, and Runtime Traces tabs with persistent Dark / Light themes and fail-closed optional test execution.
- **Known Limitations:** `tsconfig.json` `paths` aliases, full Promise/callback propagation, and computed `require()`/`import()` specifiers remain unsupported or deferred; static analysis never executes target repository code or proves runtime exploitability.

---

## What Is NEUROVERSE?

- **Offline-first & AI-free:** Runs locally with deterministic static analyzers and zero cloud or LLM dependencies.
- **Read-only during scanning:** Inspects repository files safely without modifying or executing target code.
- **Python library & CLI:** Use `neuroverse` programmatically via `Project` or from the terminal.
- **Architecture & dependency discovery:** Maps modules, imports, manifests, backend routes, and frontend API calls into an evidence-backed graph.
- **Interactive 3D visualization:** Explore software universes locally in the browser with the optional `[viz]` extras.

---

## Why NEUROVERSE?

Growing repositories hide structural risks that slow down engineering teams:

- **Hidden module dependencies** and tightly coupled subsystems.
- **Circular dependencies** and Strongly Connected Components (SCCs) across packages.
- **Unused code** (imports, functions, classes, methods, and exports).
- **Frontend/backend API mismatches** (unmatched `fetch`/`axios` calls, wrong HTTP methods, unreferenced routes).
- **Complex call chains** spanning handlers, services, and helper modules.
- **Architecture boundary violations** where layers import private internals.
- **Risky refactoring** without visibility into direct and transitive change impact.

---

## Installation

NEUROVERSE requires **Python 3.11+**. End users installing published distributions do **not** need Node.js.

### Core Library & CLI (Minimal, Offline)

```powershell
python -m pip install neuroverse
```

Installs the read-only scanner, Python AST & JS/TS Tree-sitter analyzers, extensible `LanguageAdapterRegistry` with 13 zero-SDK structural multi-language adapters, static intelligence engine, and CLI (`pydantic`, `typer`, `rich`, `pathspec`, `tree-sitter`, `tree-sitter-javascript`, `tree-sitter-typescript`). No external language SDKs or compilers are required for structural scanning. Core imports never load FastAPI, Uvicorn, or Watchdog.

### With Interactive 3D Visualization (`[viz]`)

```powershell
python -m pip install "neuroverse[viz]"
```

Adds the optional local loopback server and live watcher (`fastapi`, `uvicorn[standard]`, `watchdog`) along with the pre-built React + Three.js dashboard bundled inside the package. (`neuroverse[server]` is retained as a compatibility alias.)

> **Windows Note:** `python -m pip` is recommended on Windows (PowerShell and VS Code terminals) because Application Control or organizational policies may block direct `pip.exe` execution. If `neuroverse` is not recognized after installation, invoke it as `python -m neuroverse` (for example `python -m neuroverse version`) or add your Python Scripts directory to `PATH` (see [Installation Guide](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/INSTALLATION.md)).

---

## Quickstart

```powershell
python -m pip install "neuroverse[viz]"

# Check version (`--version`, `-V`, and `version` all work)
python -m neuroverse --version
neuroverse --version

# View available commands and options (`--help` and `-h` work everywhere)
python -m neuroverse --help

# Navigate into a specific project folder (never your home directory)
cd "path\to\your\project"

# Scan a repository read-only and print summary tables
python -m neuroverse scan .

# Run full static intelligence (cycles, dead code, hotspots, boundaries, APIs)
python -m neuroverse analyze .

# Launch the local 127.0.0.1 3D Architecture Universe in your browser (requires [viz])
python -m neuroverse visualize .
```

---

## Python API

```python
from neuroverse import Project

project = Project("./my-project")
result = project.scan()

# Evidence-backed architecture graph
graph = project.graph
print(f"{len(graph.nodes)} nodes, {len(graph.edges)} edges")

# Transitive change-impact simulation and multi-level call chains
impact = project.impact("src/app.py")
chain = project.call_chain("handle_request", direction="both", max_depth=4)

# Optional offline security-pattern checks (separate from core scan)
sec_findings = project.security_scan()

# Generate a Markdown diagnostic report
report_md = project.report()
```

Backwards-compatible aliases `Neuroverse` and `Neuron` remain exported alongside `Project`.

---

## Command-Line Usage

Both the `neuroverse` console script and `python -m neuroverse` support identical options and subcommands. Global options include `--version` / `-V`, `--help` / `-h`, and `--verbose` / `-v`.

### Verify Installation

```powershell
neuroverse --version
neuroverse -V
neuroverse version
python -m neuroverse --version
neuroverse --help
neuroverse -h
```

### PowerShell Examples (Including Paths With Spaces)

```powershell
# Scan a path containing spaces
neuroverse scan "D:\My Projects\sample-app"

# Export scan and graph JSON documents
neuroverse scan "D:\My Projects\sample-app" -o scan.json --graph-output graph.json

# Validate an exported JSON file
neuroverse validate scan.json

# Inspect a specific subcommand's options
neuroverse analyze -h
neuroverse visualize --help
```

### CLI Reference

| Command | Purpose | Extra / Authorization |
| :--- | :--- | :--- |
| `neuroverse scan <path>` | Read-only repository walk, language stats, and summary tables | Core |
| `neuroverse analyze <path>` | Full static intelligence (cycles, SCCs, dead code, hotspots, boundaries, APIs) | Core |
| `neuroverse routes <path>` | Discover backend routes, frontend API calls, and cross-stack matches | Core |
| `neuroverse graph <path>` | Export evidence-backed architecture graph (`json` / stdout or `-o`) | Core |
| `neuroverse health <path>` | Compute conservative repository health summary | Core |
| `neuroverse report <path>` | Generate Markdown diagnostic report (stdout or `-o`) | Core |
| `neuroverse validate <file>` | Validate a scan result or graph JSON file against the schema | Core |
| `neuroverse schema <name>` | Print JSON Schema for `scan-result` or `graph-document` | Core |
| `neuroverse version` | Print package and JSON schema versions (same as `--version` / `-V`) | Core |
| `neuroverse deps <path>` | Inspect manifests, lockfiles, and dependency reconciliation | Core |
| `neuroverse diff-impact <path>` | Simulate direct and transitive impact for changed files | Core |
| `neuroverse coverage --report coverage.json` | Import `coverage.py` JSON or LCOV report (`-r` / `--report`, `--json`) | Core |
| `neuroverse api-specs <path>` | Inspect offline OpenAPI, GraphQL, or Proto specifications | Core |
| `neuroverse dataflow <path>` | Run intraprocedural data-flow analysis | Core |
| `neuroverse interproc <path>` | Run interprocedural data-flow analysis | Core |
| `neuroverse taint <path>` | Run conservative intraprocedural Python taint analysis (advisory sanitizers) | Core |
| `neuroverse trace --file trace.jsonl` | Validate external JSONL runtime trace (`-f` / `--file`, optional `--expected-rev`, `--json`) | Core |
| `neuroverse visualize <path>` | Start `127.0.0.1` local server and open the 3D UI | Requires `[viz]` |
| `neuroverse watch <path>` | Watch repository files and trigger live rescans | Requires `[viz]` |
| `neuroverse test <path> --yes` | Run discovered `pytest` / Playwright suites and track regressions | Requires explicit `--yes` |

`neuroverse diagnose` and `neuroverse launch` remain supported aliases for `analyze` and `visualize`.

### CLI Troubleshooting (Windows PowerShell)

```powershell
# Confirm which executable PowerShell resolves
Get-Command neuroverse
where.exe neuroverse

# Verify installed package version and installed console scripts
python -m pip show neuroverse
python -m pip show -f neuroverse

# Always works even if Scripts\ is not on PATH or blocked by policy
python -m neuroverse --version
python -m neuroverse --help
```

---

## Features

| Area | Capabilities |
| :--- | :--- |
| **Repository Scanner** | `.gitignore`-aware pruning, explicit excludes, symlink-safe traversal, SHA-256 fingerprinting, large-repo warnings |
| **Dependency Analysis** | Internal/stdlib/external/unresolved import classification, `pyproject.toml` / `requirements*.txt` / `package.json` manifests, elementary cycles, Tarjan SCCs |
| **Static Code Intelligence** | Dynamic relationship inference, conservative dead-code detection, cyclomatic complexity, nesting depth, `0–100` hotspots, architecture boundaries, call chains |
| **API Discovery & Matching** | Route extraction and frontend `fetch`/`axios` matching with `confirmed`, `heuristic`, and `method_mismatch` statuses |
| **Change Impact** | Direct vs transitive dependents, dependency depth map, affected files/functions/classes/routes/tests, evidence summaries |
| **Diagnostics** | AST bug-pattern rules (`NV-BUG-001`–`NV-BUG-005`) and optional offline security-pattern checks (`NV-SEC-001`–`NV-SEC-005`) |
| **Incremental SQLite Cache** | Content-hash & `ModuleInfo` SQLite cache (`ScanConfig(incremental_cache=True, cache_dir=...)`) with WAL & corruption recovery |
| **Graph Exports** | Deterministic Schema `1.1` JSON serialization (`ScanResult`, `GraphDocument`) with integrity validation |
| **Interactive 3D Visualization** | Automatic initial scan, progressive Levels 1–4 with explainable edge labels and `AggregateEdgeInspector`, **Repository Overview**, subtree-aggregated **Intelligent Inspector**, **Architecture Flows & Path Finder**, **Guided Repository Tour**, searchable **Glossary**, and Source Viewer |

---

## NEUROVERSE 2.0 Explainability Features

- **Repository Overview:** Summarizes project type (with certainty badges), languages, frameworks, subsystems, entry points, database packages, API surface, test suites, and structural risks.
- **Intelligent Directory & Node Inspector:** Adapts sections by node kind and aggregates directory-level dependencies, dependents, and internal subsystem links from descendant files and modules with exact `file:line` evidence.
- **Explainable Aggregated Edges:** Replaces bare numeric bubbles with typed relationship labels (such as `26 pkg imports` or `7 refs • 6 API calls`), hover explanations, and an expandable `AggregateEdgeInspector`.
- **Architecture Flows & Component Path Finder:** Discovers static flows across frontend API calls, backend routes, handlers, and entry points (`GET /api/intelligence/flows`) and traces directed, reverse, or bidirectional paths between components (`POST /api/intelligence/path`).
- **Guided Repository Tour:** Generates an interactive, step-by-step architectural walkthrough from static scan evidence with 3D highlighting, keyboard navigation, and direct links to the Inspector and Path Finder.

## Supported Languages & Capabilities (NEUROVERSE 2.1.0)

NEUROVERSE explicitly distinguishes **full AST analysis** from **structural analysis** via `DEFAULT_LANGUAGE_REGISTRY` (`src/neuroverse/analyzers/languages.py`) and `LanguageStat.analysis_capability`:

| Language / Ecosystem | Analysis Depth | Extracted Facts |
| :--- | :--- | :--- |
| **Python** | Full AST (`full_ast`, stdlib `ast`) | Modules, imports, classes, functions, methods, calls, decorators, complexity metrics, dynamic relationship inference |
| **JavaScript / TypeScript / JSX / TSX** | Full AST (`full_ast`, `tree-sitter`) | Modules, imports/exports, classes, functions, methods, calls, complexity metrics |
| **Go, Rust, Java, C, C++, C#, PHP, Ruby, Kotlin, Swift, Scala** | Structural (`structural`) | Comment/string-aware packages/namespaces, imports/`#include`s, types/classes/structs/traits, functions/methods, inheritance (where supported), and **file-level** call candidates (capped at 25/file). Complexity remains `None`. |
| **Shell/Bash, SQL** | Structural (`structural`) | Shell `source`/`.` includes & functions; SQL `CREATE TABLE/VIEW/FUNCTION/PROCEDURE` & `REFERENCES/JOIN/FROM`. Calls are **not** extracted (`supports_calls=False`). Complexity remains `None`. |
| **JSON, YAML, TOML, INI** | Manifest (`manifest_only`) | `pyproject.toml`, `requirements*.txt`, `package.json`, and configuration parsing |

> **Important Honesty Note:** The 13 structural adapters perform heuristic, comment- and string-aware structural parsing — **not** full AST or compiler-grade semantic analysis. The 9 newer structural adapters (`Go`, `Rust`, `C#`, `Ruby`, `Kotlin`, `Swift`, `Scala`, `Shell`, `SQL`) currently classify standard-library imports (e.g., `fmt`, `std::fmt`, `System`, `Foundation`) as `external`. See [`docs/LANGUAGE_SUPPORT.md`](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/LANGUAGE_SUPPORT.md) for the complete matrix and benchmark baseline.

**Framework & API Support:**
- **Backend routes:** Flask, FastAPI, Django, Express.js, Next.js (App Router & Pages Router).
- **Frontend API clients:** React and JS/TS `fetch` / `axios` call discovery.

---

## Architecture Overview

```text
Repository (Read-Only)
  -> Safe Scanner (.gitignore pruning, hashing, incremental cache, symlink/secret guards)
  -> Language & Framework Discovery (DEFAULT_LANGUAGE_REGISTRY: Python AST, Tree-sitter JS/TS, 13 structural adapters, manifests)
  -> Dependency & API Analysis (imports, cycles/SCCs, backend routes, fetch/axios matching)
  -> Static Code Intelligence (call chains, dynamic relationship inference, dead code, complexity, hotspots, boundaries, impact, diagnostics)
  -> Evidence-Backed Architecture Graph (Schema 1.1 nodes, edges, source references)
  -> Interactive 3D Visualization & Reports (optional [viz] FastAPI + React/Three.js dashboard, Markdown/JSON reports)
```

---

## Safety & Accuracy

- **Zero target-code execution:** Ordinary scanning, parsing, and static analysis never import or execute repository code. Test execution runs only when explicitly authorized (`--yes` / `authorized=True`).
- **Static inference of dynamic code:** Dynamic imports, `getattr`/`setattr`, reflection (`globals`/`locals`), monkey-patching, callbacks, decorators, and dependency injection are inferred statically from source-code patterns—never observed via runtime execution.
- **Explicit confidence levels:** Relationships carry `confirmed`, `heuristic`, or `unresolved` statuses with source evidence and human-readable explanations.
- **Conservative dead-code detection:** Uses framework, decorator, entry-point, test-fixture, container-dispatch, and inheritance protections to minimize false positives.
- **Security check boundaries:** Built-in `NV-SEC-001`–`NV-SEC-005` checks (`Project.security_scan()`) are conservative offline pattern indicators and are not a substitute for dedicated SAST tools or penetration testing.
- **Secret & filesystem protections:** Sensitive credential files (`.env`, `*.pem`, `*.key`, `*.jks`, `.git-credentials`) are blocked from snippet/Source Viewer access; manifest values and Bearer tokens are redacted; symlinks escaping the repository root are never followed.
- **Loopback-only server:** `neuroverse visualize` binds strictly to `127.0.0.1` by default (`allow_network=False`), validates loopback `Origin` headers, and scrubs `#token=` URL fragments from browser history.

---

## NEUROVERSE Project Guardian V1 (Agent Skill)

Alongside the Python library (`3.0.0` on `python-library`), this branch (`feature/project-guardian-agent-skill`) ships **NEUROVERSE Project Guardian V1** ([`.agents/skills/neuroverse-project-guardian/`](.agents/skills/neuroverse-project-guardian/SKILL.md)) — a portable, dependency-free, Agent Skills-compatible governance and continuity layer for AI coding agents.

- **Three layers:** Project Context (`NEUROVERSE.md` / optional `.neuroverse/*`), concise canonical `SKILL.md` with progressive-disclosure references, and stdlib Python Git/scope/decision verification scripts.
- **Optional integration:** Works standalone without the `neuroverse` Python package; optionally leverages read-only `neuroverse` CLI commands when installed.
- **Compatibility:** Live verified in **Google Antigravity**; specification-based for **OpenAI Codex**; adapter-only validation for **Claude Code**, **Cursor**, **GitHub Copilot**, and **Gemini CLI** (external runtimes not live-tested in this environment).
- **Guide & details:** See [Project Guardian V1 Documentation](docs/PROJECT_GUARDIAN.md).

---

## Desktop Companion

An optional Tauri desktop companion is available under [`desktop/`](https://github.com/CaptainThunderer/NeuroVerse/tree/python-library/desktop). In **1.0.0**, the desktop companion is **Windows-only** and separate from the PyPI `neuroverse` Python distribution. macOS and Linux desktop builds are planned for a future release.

---

## Examples

Explore ready-to-scan sample repositories included in the repository:

- [`examples/api_fullstack`](https://github.com/CaptainThunderer/NeuroVerse/tree/python-library/examples/api_fullstack) — Multi-framework Flask + FastAPI + Django + React JS/TS application
- [`examples/flask_react_app`](https://github.com/CaptainThunderer/NeuroVerse/tree/python-library/examples/flask_react_app) — Flask backend with React frontend and `pytest` suite
- [`examples/problem_repo`](https://github.com/CaptainThunderer/NeuroVerse/tree/python-library/examples/problem_repo) — Deliberate parse errors, undeclared imports, and secret-redaction fixtures
- [`examples/src_layout_package`](https://github.com/CaptainThunderer/NeuroVerse/tree/python-library/examples/src_layout_package) — Standard Python `src/` layout package

---

## Documentation Directory

Browse the complete [Documentation Index](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/INDEX.md) or jump directly to a guide:

| Document | Description |
| :--- | :--- |
| [Documentation Index](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/INDEX.md) | Categorized hub linking all user, architecture, security, performance, and release guides |
| [Project Guardian V1](docs/PROJECT_GUARDIAN.md) | Portable Agent Skill for project context, scope-drift checks, decision continuity, and Git governance |
| [Installation Guide](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/INSTALLATION.md) | Core, `[viz]`, editable development, and offline installation instructions |
| [Quickstart Guide](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/QUICKSTART.md) | End-to-end first scan, CLI commands, and 3D visualization walkthrough |
| [Architecture Overview](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/ARCHITECTURE.md) | Pipeline stages, analyzer registry, intelligence modules, and graph model |
| [Security Model](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/SECURITY.md) | Read-only guarantees, redaction, symlink protections, and local server security |
| [Performance Guide](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/PERFORMANCE.md) | Scalability benchmarks, incremental SQLite caching, and large-repository tuning |
| [Language Support Matrix](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/LANGUAGE_SUPPORT.md) | Full AST vs structural vs manifest-only capability matrix, limitations, and polyglot benchmark baseline |
| [Migration Guide (2.0.0 to 2.1.0)](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/MIGRATION_2_0_TO_2_1.md) | New `LanguageAdapterRegistry`, 9 structural adapters, Schema `1.1` compatibility |
| [Migration Guide (1.x to 2.0.0)](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/MIGRATION_1_TO_2.md) | 2.0.0 explainability features, flows, path finder, and guided tour |
| [Migration Guide (0.2.0 to 1.0.0)](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/MIGRATION_0.2_TO_1.0.md) | Schema `1.1` compatibility, new `Project` methods, and analyzer metadata changes |
| [Troubleshooting](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/docs/TROUBLESHOOTING.md) | Solutions for common installation, scanning, and visualization issues |

---

## Project Links & License

- **PyPI:** https://pypi.org/project/neuroverse/
- **Source Repository:** https://github.com/CaptainThunderer/NeuroVerse
- **Issue Tracker:** https://github.com/CaptainThunderer/NeuroVerse/issues
- **Changelog:** https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/CHANGELOG.md
- **Contributing:** https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/CONTRIBUTING.md
- **Security Policy:** https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/SECURITY.md
- **License:** [MIT License](https://github.com/CaptainThunderer/NeuroVerse/blob/python-library/LICENSE)
