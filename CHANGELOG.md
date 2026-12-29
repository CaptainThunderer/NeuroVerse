# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/);
versioning: [SemVer](https://semver.org/). The JSON schema has its own `schema_version`.

## [Unreleased]

### Added (NEUROVERSE Project Guardian V1 — Branch `feature/project-guardian-agent-skill`)
- **Portable Agent Skill (`.agents/skills/neuroverse-project-guardian/`, `metadata.version: "1.0.0"`):** Open Agent Skills-compatible project-integrity, scope-drift detection, decision-continuity, and Git safety governance layer developed independently of the NEUROVERSE Python library (`3.0.0`).
- **Three-layer design:** Minimal project context templates (`NEUROVERSE.md` + optional `.neuroverse/*.yaml` & `decisions.jsonl`), concise 66-line canonical `SKILL.md` with 9 progressive-disclosure references, and 7 zero-dependency Python 3.11+ stdlib scripts (`_yaml_lite.py`, `context_check.py`, `git_preflight.py`, `scope_check.py`, `decision_ledger.py`, `validate_skill.py`, `install_adapter.py`).
- **Safety & hardening:** Symlink/Windows-junction refusal and unmanaged-directory protection in `install_adapter.py`, prefix-boundary/traversal/absolute-path checks in `scope_check.py`, multi-node cycle and status-transition validation in `decision_ledger.py`, lossless NUL-delimited (`-z`) Git status parsing and unborn-HEAD secret scanning in `git_preflight.py`, strict minimal YAML subset parsing (BOM-safe, duplicate-key rejection) in `_yaml_lite.py`, and 18 regression tests in `tests/test_project_guardian.py`.
- **Documentation:** Added `docs/PROJECT_GUARDIAN.md` and updated `README.md`, `docs/INDEX.md`, and `docs/ARCHITECTURE.md` with Project Guardian V1 overview, installation, honest compatibility tiers (Antigravity live-verified; Codex spec-based; Claude Code/Cursor/Copilot/Gemini CLI adapter-validated only), and limitations.
- **Note:** Python library package version remains `3.0.0` independently.

## [3.0.0] - 2026-12-29

### Added (NEUROVERSE V3 Core — Runtime Observation, Native Isolation & Dynamic Intelligence)
- **Runtime Observation Foundation (M11, `2a8ae9f`):** Additive JSONL trace schema `1.1`, bounded `RuntimeEventCollector` with pre-persistence secret redaction, controlled synthetic Python observer (`sys.setprofile` + exception tracing) with `cProfile`-safe hook restoration and balanced per-frame call-depth accounting, per-import validation caching, resolved-root symlink containment, static/runtime correlation (`both`, `static_only`, `runtime_only`, `ambiguous`, `unresolved`), and `RuntimeTraceViewer` capability/provenance/truncation indicators.
- **Trusted Isolation Provider Contract & State Machine (M12.1, `2a6d2e0`):** Vendor-neutral `VerifiedRuntimeProvider` Protocol, 11-state `ProviderLifecycle` audit machine, independent 6-status capability verification model, 13-rule `IsolationPolicySpec`, centralized authorization gate, and optional read-only Docker/WSL diagnostic. `TRUSTED_ISOLATION_PROVIDERS` remains empty by default (fail-closed).
- **Safe Repository Snapshot Staging (M12.2, `51eb859`):** Deterministic, bounded, read-only repository snapshot staging (`src/neuroverse/testing/snapshot.py`) with mandatory sensitive-file exclusions, reparse-point/symlink rejection, `lstat`/`fstat` identity verification, canonical manifest SHA-256 integrity digest, and ownership-checked cleanup.
- **Windows-Native AppContainer + Job Object Adapter (M12.4):** Lazily imported pure-stdlib `ctypes` backend (`src/neuroverse/testing/native/_windows.py`) enforcing zero-capability ephemeral AppContainer isolation, minimal explicit DACLs, sanitized `lpEnvironment`, suspended process assignment to Win32 Job Objects (memory/PID/timeout/`KILL_ON_JOB_CLOSE`), and active live boundary probes (`read_staged`, `deny_write_staged`, `write_output`, `deny_read_sentinel`, `deny_ipv4`, `deny_ipv6`, `deny_localhost`, `no_host_secret_env`).
- **Node.js Runtime Capability Detection (M13):** Read-only detection (`src/neuroverse/intelligence/js_runtime_observer.py`) of already-installed Node.js runtimes and native TypeScript type-stripping support without installing external runtimes.
- **Dynamic Data-Flow & Conservative Taint Intelligence (M14):** Metadata-only dynamic source/sink observation analysis (`src/neuroverse/intelligence/dynamic_taint.py`) preserving advisory-only sanitizer policy and explicit provenance separation, exposed via authenticated `POST /api/intelligence/runtime/dynamic-taint`.

### Security & Compatibility Notes
- `SCHEMA_VERSION` remains `"1.1"`; all existing static analysis APIs and CLI commands remain fully compatible and work without any isolation provider.
- `TRUSTED_ISOLATION_PROVIDERS` remains empty (`frozenset()`) by default; untrusted repository execution fails closed unless an independently verified provider is explicitly registered.
- Zero Docker, WSL, Hyper-V, or additional runtime dependencies introduced.

## [2.2.1] - 2026-12-28

### Fixed
- **Global `--version` and `-V` options:** Added an eager global `--version` / `-V` callback in `src/neuroverse/cli/app.py` printing `neuroverse {__version__} (schema {SCHEMA_VERSION})` and exiting `0`, matching the `version` subcommand and reading directly from `neuroverse._version.__version__`.
- **Global `-h` help option:** Configured `context_settings={"help_option_names": ["-h", "--help"]}` on the root Typer app so `-h` and `--help` work consistently across the root CLI and all 22 public subcommands.
- **CLI documentation accuracy:** Corrected `README.md` command examples (`coverage --report coverage.json`, `trace --file trace.jsonl`, Markdown-only `report`), added PowerShell path-quoting examples and Windows troubleshooting commands (`Get-Command`, `where.exe`, `python -m pip show`).

### Added
- **CLI regression test suite:** Added `tests/test_cli_v3.py` covering global version/help options, ANSI-safe help output assertions, no-arg help, error exit codes, all 22 subcommands' `--help` / `-h`, `python -m neuroverse` from outside the repo, and lazy optional dependency safety.
- **CI packaging verification:** Extended the `python-distribution` wheel smoke test and added isolated Windows wheel CLI launcher verification (`neuroverse.exe` and `python -m neuroverse`) in the `windows-desktop` job, plus CI validation on `main`.

## [2.2.0] - 2026-12-28

### Added (Accuracy, Reliability, Data Flow, JS/TS Interprocedural & Module Resolution)
- **Function-Scoped Structural Call Extraction**: Replaced shared file-level call candidate lists across all 11 call-extracting structural adapters with balanced brace-body (`extract_brace_body`) and Ruby `def ... end` scoping.
- **Unified Evidence & Provenance Model**: Additive Schema `1.1`-compatible `Provenance`, `AnalysisCompleteness`, `Evidence` fields, and `ResolutionStatus` values (`resolved_structural`, `runtime_observed`, `unsupported`); `GraphBuilder` now labels structural import edges honestly as `polyglot-structural` / `PATTERN` / `structural`.
- **Offline Multi-Language Manifests, Stdlib Tables & Lockfiles**: Integrated `go.mod`, `Cargo.toml`, `pom.xml`, `composer.json`, `Gemfile`, `*.csproj`, and `Package.swift` into `ManifestAnalyzer` and `GraphBuilder`; added stdlib root tables for Go, Rust, C#, Ruby, Kotlin, Swift, Scala, and Node.js built-ins; added 12 offline lockfile parsers (`go.sum`, `Cargo.lock`, `composer.lock`, `Gemfile.lock`, `packages.lock.json`, `Package.resolved`, `package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`, `poetry.lock`, `uv.lock`, `pdm.lock`) and `reconcile_manifest_and_lockfiles()`.
- **Interface-Aware Diff Impact, Coverage Import & API Spec Matching**: Added `Project.diff_impact()`, `Project.import_coverage()` (`coverage.py` JSON & LCOV), `Project.api_specs()` (OpenAPI JSON, GraphQL SDL, `.proto`), `Project.match_api_specs()`, `Project.lockfiles()`, `Project.dependencies_reconciled()`, and CLI commands `deps`, `diff-impact`, `coverage`, and `api-specs`.
- **Evaluation Suite & Docs**: Added `tests/evaluation/` ground-truth tests plus `docs/ACCURACY_AUDIT.md`, `docs/ACCURACY_MODEL.md`, and `docs/IMPACT_ANALYSIS.md`.
- **Reliability, Snapshot & Execution Safety (Milestone 3)**:
  - Hardened `ScanCache` (`src/neuroverse/storage/cache.py`) to include `__version__` in `CACHE_FORMAT_VERSION` and added per-repo `config_fingerprint` invalidation via `ensure_repo_config()`.
  - Added `src/neuroverse/storage/snapshot.py` (`capture_snapshot`, `verify_snapshot`) for deterministic stat-based drift detection (explicitly not claiming OS-level atomic filesystem snapshots).
  - Added `src/neuroverse/testing/isolation.py` (`IsolationCapabilities`, `HostSubprocessProvider`, `ensure_enforced_isolation`, `filter_sensitive_env`) and wired `require_isolation` (fail-closed) + credential env filtering into `testing/runner.py`.
- **Intraprocedural Data-Flow, Taint & Runtime Traces (Milestone 4)**:
  - Added `src/neuroverse/intelligence/dataflow.py` (`analyze_python_dataflow` with versioned reassignment tracking `var#1`/`var#2`, conditional branch context, and `MAX_FLOWS_PER_FUNCTION=250`).
  - Added `src/neuroverse/intelligence/taint.py` (`analyze_python_taint` with context-sensitive sanitizers where `html.escape` clears `html` only, never `sql`/`shell`/`code`).
  - Added `src/neuroverse/intelligence/runtime_trace.py` (offline JSONL importer with hard size/event/field limits, path traversal rejection, schema check, and stale-revision flagging).
  - Exposed `Project.analyze_dataflow()`, `Project.analyze_taint()`, `Project.import_runtime_trace()`, and CLI commands `neuroverse taint` and `neuroverse trace`.
  - Bumped `ANALYZER_CACHE_VERSION` to `"2.2-dataflow-v1"` and added `docs/DATAFLOW_AND_TAINT.md` and `docs/RUNTIME_TRACE_FORMAT.md`.
- **Interprocedural Data-Flow & Taint Intelligence (Milestone 5)**:
  - Added `src/neuroverse/intelligence/interprocedural.py` (`FunctionSummary`, stable `path:scope` IDs, explicit import/alias call resolution, direct/mutual recursion detection, bounded fixed-point propagation).
  - Exposed `Project.analyze_interprocedural_dataflow()`, `Project.analyze_interprocedural_taint()`, and CLI `neuroverse interproc [path] [--json]`.
  - Bumped `ANALYZER_CACHE_VERSION` to `"2.2-interproc-v1"`.
- **Visual Intelligence & Interactive Analysis (Milestone 6)**:
  - Added authenticated, read-only, bounded server API endpoints in `src/neuroverse/server/app.py`: `GET /api/intelligence/dataflow`, `GET /api/intelligence/taint`, `GET /api/intelligence/interproc`, and `POST /api/intelligence/trace` (with scan-versioned caching and strict path-traversal rejection).
  - Fixed return-expression sink detection (`return cursor.execute(q)`, `return render_template_string(x)`) in `src/neuroverse/intelligence/taint.py` and `src/neuroverse/intelligence/interprocedural.py` (alongside direct sink calls in assignments for interprocedural summaries) without duplicating expression-statement findings or weakening advisory-only sanitizer policy.
  - Added interactive UI panels inside `IntelligenceDrawer`: `DataFlowExplorer.tsx` (intraprocedural SVG flow view + interprocedural atomic edge explorer, recursion badges, convergence/truncation warnings), `TaintExplorer.tsx` (advisory-only sanitizer policy banner, sink/confidence/scope filters), and `RuntimeTraceViewer.tsx` (offline JSONL import & chronological sequence view strictly separate from static analysis).
  - Added `tests/evaluation/test_milestone6_api.py` covering missing/invalid auth tokens, no-scan `404`, zero-execution, advisory sanitizers, return-expression sinks, interprocedural recursion/convergence, oversized/malformed trace inputs, and path-traversal rejection.
- **Product Completeness, Intelligence Workspaces & UX Polish (Milestone 7)**:
  - Added authenticated, read-only server API endpoints in `src/neuroverse/server/app.py`: `GET /api/intelligence/dependencies`, `GET /api/intelligence/diff-impact`, `POST /api/intelligence/coverage`, and `GET /api/intelligence/api-specs` (reusing existing analyzers and `reconcile_manifest_and_lockfiles` / `match_*_to_*` helpers with scan-versioned caching and strict path containment).
  - Added four workspace panels inside `IntelligenceDrawer`: `DependenciesWorkspace.tsx` (Manifests, Lockfiles, Reconciliation Inspector with distinct `DECLARES` vs `LOCKS` counts), `DiffImpactWorkspace.tsx` (read-only Git diff impact explorer), `CoverageWorkspace.tsx` (offline `coverage.py` JSON / LCOV importer), and `ApiSpecsWorkspace.tsx` (OpenAPI, GraphQL, and Proto structural match explorer).
  - Added persistent Dark / Light theme tokens and accessible toggle (`localStorage` key `neuroverse_theme`), Vite `manualChunks` code splitting (`react-vendor`, `three-vendor`, `icons-vendor`), P3 function-selector cap disclosure in `DataFlowExplorer.tsx`, zero-dependency Node test script (`frontend/tests/workspaces.test.mjs`), and `tests/evaluation/test_milestone7_api.py`.
- **Intelligence Depth, JS/TS Data Flow & Snapshot Hardening (Milestone 8)**:
  - Added `src/neuroverse/intelligence/js_dataflow.py` reusing the existing Tree-sitter JS/TS parsers (`_get_parser`) for intraprocedural JavaScript/TypeScript/TSX data flow (`param`, `assign`, `reassign` versioning, `return`, `if_statement` conditional context, `await_expression` unwrap, arrow/function expressions) and conservative taint analysis with advisory-only sanitizers (`DOMPurify.sanitize`, `escapeHtml`, `encodeURIComponent`, `path.basename`).
  - Exposed `Project.analyze_jsts_dataflow()`, `Project.analyze_jsts_taint()`, and extended `GET /api/intelligence/dataflow` and `GET /api/intelligence/taint` additively with JS/TS coverage and `jsts_files_analyzed`.
  - Hardened `verify_snapshot()` (`src/neuroverse/storage/snapshot.py`) and `scan_repository()` (`src/neuroverse/scanner/pipeline.py`) with post-analysis inventory re-walk to detect newly created files (`added_paths`) and renames (delete + add pairs), skipping cache publication on drift.
  - Bumped `ANALYZER_CACHE_VERSION` to `"2.2-jsts-dataflow-v1"` and added cross-language ground-truth evaluation + snapshot hardening tests in `tests/evaluation/test_milestone8_jsts_eval.py`.
- **JavaScript & TypeScript Interprocedural Intelligence (Milestone 9)**:
  - Added `src/neuroverse/intelligence/js_interprocedural.py` reusing `analyzers.tree_sitter_js`, `intelligence.js_dataflow`, and shared `interprocedural.py` models (`language` field added compatibly to `FunctionSummary`, `CallResolution`, `InterprocDataFlowEdge`, and `InterprocTaintFinding`).
  - Supports ES module named, aliased, default, and namespace imports/exports, relative `.js`/`.ts`/`.tsx` resolution, dynamic `import()` reported honestly as `unsupported`, bounded fixed-point propagation (`MAX_JS_FIXED_POINT_ROUNDS = 6`), direct/mutual recursion and cyclic-import termination, call-site isolation, and advisory-only sanitizers.
  - Added `Project.analyze_jsts_interprocedural_dataflow()`, `Project.analyze_jsts_interprocedural_taint()`, extended `GET /api/intelligence/interproc` with JS/TS coverage and distinct `language` fields, updated `DataFlowExplorer.tsx` and `TaintExplorer.tsx` with `[language]` badges on interprocedural items, bumped `ANALYZER_CACHE_VERSION` to `"2.2-jsts-interproc-v1"`, and added `tests/evaluation/test_milestone9_jsts_interproc.py`.
- **Advanced JS/TS Module Resolution Intelligence (Milestone 10)**:
  - Added `src/neuroverse/intelligence/js_modules.py` and integrated it into `js_interprocedural.py` for multi-level ES module barrel chains (`export { a as b } from`, `export { default } from`, `export * from`, `export * as ns from`, including namespace re-export member chaining) with strict `ambiguous` star-export conflict detection, cycle tracking, and `MAX_REEXPORT_DEPTH = 12` (11 intermediate barrels / 12 hops).
  - Added conservative offline CommonJS support (`require('./mod')`, destructured & aliased `const { a: b } = require('./mod')`, `exports.*`, `module.exports = { ... }`, `module.exports = fn`, with `module.exports` reassignment superseding prior named exports) and literal dynamic `await import('./mod')` resolution while keeping computed `import(expr)` flagged `unsupported`.
  - Preserved `resolution_strategy`, `resolution_chain`, `candidates`, and `reason` end to end through `CallResolution`, `GET /api/intelligence/interproc`, and the new **Resolution Chains & Ambiguity** section inside `DataFlowExplorer.tsx`.
  - Enforced repository-root containment against `..` traversal, bumped `ANALYZER_CACHE_VERSION` to `"2.2-jsts-modules-v1"`, and added `tests/evaluation/test_milestone10_modules.py` and `tests/evaluation/test_milestone10_gap_closure.py`.

### Known Limitations
- `tsconfig.json` `paths` aliases and full Promise/callback interprocedural propagation remain deferred.
- Dynamic/computed `require(expr)` and `import(expr)` specifiers remain unsupported/unresolved.
- All built-in taint sanitizers (Python and JS/TS) remain advisory-only (`confidence="low"` with context caveats).
- Static findings never prove runtime exploitability; runtime trace import and coverage remain strictly separate from static inference.

## [2.1.0] - 2026-12-27

### Added (Universal Multi-Language Intelligence & Documentation)
- **Extensible Language Adapter Registry (`src/neuroverse/analyzers/languages.py`)**: Centralized `LanguageAdapterSpec` and `DEFAULT_LANGUAGE_REGISTRY` driving honest `LanguageStat.analysis_capability` reporting in `pipeline.py` (with `supports_calls=False` accurately declared for Shell and SQL).
- **9 Additional Structural Language Adapters (`src/neuroverse/analyzers/polyglot_extended.py`)**: Zero-dependency, comment/string-aware structural parsing for **Go, Rust, C#, Ruby, Kotlin, Swift, Scala, Shell, and SQL** (alongside existing **Java, C, C++, and PHP**). Handles Go raw backtick strings, Rust lifetime tokens and `impl Trait for Type` base merging, Kotlin/Swift/Scala triple-quoted strings, and Shell function forms. No external SDKs or runtime code execution required; uncomputed complexity metrics remain `None`.
- **Multi-Language Benchmark & Tests**: Added `scripts/benchmark_polyglot.py` (16-language cold/warm/memory benchmark with reconciled 5-category `ImportResolution` accounting and `--scale small|medium` presets) and `tests/test_polyglot_extended.py` (including malformed-source, raw-string, lifetime, and capability-metadata regression tests).
- **Documentation**: Added `docs/LANGUAGE_SUPPORT.md` (capability matrix, structural limitations disclosure, `tree-sitter-language-pack` offline evaluation, and verified benchmark baseline) and `docs/MIGRATION_1_TO_2.md`; updated `docs/INDEX.md`.

### Known Limitations
- The 13 structural adapters perform comment/string-aware **structural** parsing (not full AST or semantic compilation); call extraction is file-level (capped at 25 callee names per file) for the 11 languages that support it, and stdlib tables currently cover Python, C, C++, and Java only.

## [2.0.0] - 2026-12-27

### Added (NEUROVERSE 2.0 — Explainability, Flows & Guided Tour)
- **Milestone 1 (Explainable Relationships & Impact)**: Replaced bare numerical edge bubbles with typed labels (e.g., `26 pkg imports`, `7 refs • 6 API calls`) and hover explanations; upgraded `AggregateEdgeInspector` with source-file/target counts, kind & resolution filters, and full list expansion (`Explore all N relationships`); clarified progressive Levels 1–4 (`Overview — X of Y components shown`); bridged framework nodes to matching package/route seeds in `analyze_impact()`.
- **Milestone 2 (Repository Overview & Intelligent Inspector)**: Added deterministic `repoInsights.ts` and `RepositoryOverviewPanel` (project identity, certainty, languages, frameworks, subsystems, entry points, databases, APIs, tests, and health risks); reorganized `InspectorPanel` into node-kind-aware sections with subtree-aggregated directory dependencies, dependents, internal links, and evidence-backed test associations.
- **Milestone 3 (Architecture Flows & Path Finder)**: Added `src/neuroverse/intelligence/flow.py`, authenticated `GET /api/intelligence/flows` and `POST /api/intelligence/path` endpoints with scan-versioned caching, and the `Architecture Flows` tab in `IntelligenceDrawer` with 3D highlighting and click-to-inspect steps.
- **Milestone 4 (Guided Repository Tour)**: Added deterministic `repoTour.ts` and `GuidedTourPanel` integrated with `RepositoryOverviewPanel`, 3D node highlighting, `InspectorPanel`, and Path Finder / Architecture Flows.
- **Onboarding & Visualization Reliability**: Automatic initial repository scanning on `neuroverse visualize` launch, `ErrorBoundary` and startup connection/auth recovery, and centralized searchable `Understanding NEUROVERSE` glossary & tooltips.

## [1.0.2] - 2026-12-08

### Fixed & Improved (Windows Onboarding, Visualization Reliability & Python 3.14)
- **Windows Application Control guidance**: Recommended `python -m pip install neuroverse` and `python -m pip install "neuroverse[viz]"` as primary Windows installation commands in `README.md`, `docs/INSTALLATION.md`, `docs/QUICKSTART.md`, and `docs/TROUBLESHOOTING.md`.
- **CLI & PATH discoverability**: Documented discovering the Windows `Scripts` directory via `sysconfig.get_path('scripts')`, safe User `PATH` setup, `python -m neuroverse <command>` fallback usage, and `neuroverse version` vs `neuroverse --help`.
- **Broad-root scan refusal**: Improved `resolve_root()` refusal messages in `src/neuroverse/scanner/paths.py` with beginner-friendly `cd` + `neuroverse scan .` / `neuroverse visualize .` examples while keeping `--allow-broad-root` as an explicit advanced override.
- **Frontend Error Boundary & startup recovery**: Added React `ErrorBoundary` (`frontend/src/components/ErrorBoundary.tsx`) wrapping `<App />` to prevent blank screens on unexpected WebGL or render errors.
- **API connection & authentication error handling**: Added status-aware `ApiError` handling in `frontend/src/api/client.ts` and explicit connecting/unreachable/authentication-error Retry UI states in `frontend/src/App.tsx`.
- **Missing static bundle fallback**: Added an actionable HTTP `503` HTML fallback on `/` in `src/neuroverse/server/app.py` when packaged frontend assets are unavailable.
- **Python 3.14 support**: Added Python `3.14` to the GitHub Actions CI test matrix and added `"Programming Language :: Python :: 3.14"` to `pyproject.toml`.
- **Regression coverage**: Added `tests/test_onboarding_and_viz_reliability.py` covering static asset serving, missing bundle `503` HTML fallback, health/token auth, home-directory refusal guidance, and `python -m neuroverse` invocation.

## [1.0.1] - 2026-12-07

### Documentation & Metadata
- Redesigned PyPI `README.md` with badges, installation instructions (`neuroverse` and `neuroverse[viz]`), Python API and CLI references, language-depth table, safety/accuracy boundaries, and full GitHub documentation links.
- Added central documentation index (`docs/INDEX.md`) organizing getting-started, architecture, security, performance, migration, and governance guides.
- Improved PyPI package description, `[project.urls]` (10 links), keywords, and classifiers in `pyproject.toml`.
- Documentation accessibility improvements without modifying analysis behavior or Schema `1.1`.

## [1.0.0] - 2026-12-07

### Added (Architecture, Intelligence, Multi-Language & Visualization 2.0)
- **Workstream A (Core Architecture & Reliability)**: `AnalyzerMetadata`, `depends_on` topological ordering and cycle validation in `AnalyzerRegistry`, cooperative `CancellationToken` / `ScanCancelledError` across `Project.scan()` and `scan_repository()`.
- **Workstream B (Advanced Static Intelligence)**: `DynamicRelationship` inference from source-code patterns (`dynamic-import`, `reflection`, `getattr-setattr`, `monkey-patch`, `decorator-registration`, `callback-registration`, `container-dispatch`, `di-pattern`, `inheritance-override`) with explicit `confirmed` / `heuristic` / `unresolved` status and explanations (no runtime code execution); expanded dead-code protections for container dispatch and subclass overrides; `ImpactReport` `affected_functions`, `affected_classes`, `dependency_depths`, and `evidence_summary`.
- **Workstream C (Scalability & Caching)**: `ScanCache` SQLite incremental fingerprint cache (`incremental_cache`, external `cache_dir` keeping target repos read-only, schema-aware invalidation, WAL + corruption recovery), `large_repo_warning_threshold`, and reproducible 100–20,000-file benchmark (`scripts/benchmark_scale.py`).
- **Workstream D & E (Multi-Language & Framework Adapters)**: Modular structural adapters (`PolyglotAnalyzer`) for **Java**, **C**, **C++**, and **PHP**; `LanguageStat.analysis_capability` reporting (`full_ast`, `structural`, `manifest_only`, `file_only`) preserving `None` for unsupported metrics; `JsRouteAnalyzer` for **Express.js** and **Next.js** App/Pages routers.
- **Workstream F (Diagnostics & Optional Security)**: Rule-based AST bug-pattern diagnostics (`NV-BUG-001`–`NV-BUG-005`) and optional offline security analysis (`Project.security_scan()`, `NV-SEC-001`–`NV-SEC-005`) with strict secret redaction.
- **Workstream G (Visualization 2.0)**: Multi-criteria graph filtering (language, node kind, edge kind, confidence, finding severity) and `/` + `Escape` keyboard navigation.
- **Documentation**: Added [0.2.0 to 1.0.0 Migration Guide](docs/MIGRATION_0.2_TO_1.0.md).

## [0.2.0] - 2026-12-06

### Changed (Python-First Architecture & Compatibility)
- Refocused NEUROVERSE on three clean tiers: **NEUROVERSE CORE** (`pip install neuroverse`), **NEUROVERSE VISION** (`pip install "neuroverse[viz]"` with `[server]` kept as a compatibility alias), and the optional **NEUROVERSE DESKTOP** companion (`desktop/`, with no mandatory Python dependency).
- Added canonical `Project` public class (`from neuroverse import Project`) with `@property Project.graph`, `Project.analyze()`, and `Project.visualize()`, while preserving backwards-compatible `Neuroverse` / `Neuron` subclass handles where `Neuroverse.graph()` remains a method.
- Added `neuroverse analyze` and `neuroverse visualize` CLI commands sharing unified helpers with `diagnose` and `launch` (and preserving `serve` for the optional desktop companion).
- Kept self-contained `_static/**` wheel/sdist frontend bundling (`scripts/sync_static.py`, `MANIFEST.in`, `importlib.resources` in `neuroverse.viz.resolve_static_dir()`), and streamlined `.github/workflows/ci.yml` to validate Python `3.11`/`3.12`/`3.13`, `frontend`, `python-distribution` (`[viz]`), and optional `windows-desktop`.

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
