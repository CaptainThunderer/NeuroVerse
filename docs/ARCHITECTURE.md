# Architecture (Initial Core Design)

> **Historical Note:** This document describes the initial core scanner and graph layout; subsequent visualization, code exploration, and static intelligence modules live under `src/neuroverse/server/`, `src/neuroverse/intelligence/`, and `frontend/`.

## Layout

```
src/neuroverse/
  models/      Pydantic data contract (frozen, extra="forbid")
  scanner/     paths (safe IO), ignore rules, walker, classify, frameworks, gitinfo, pipeline
  analyzers/   Analyzer ABC + registry; python_imports, manifests
  graph/       builder (+ integrity validation), serialization (versioned JSON)
  health/      conservative aggregation; M1 reports "unknown"
  cli/         Typer app + Rich rendering
  project.py   `Neuron` facade
```

Dependency direction is one-way: `models` <- `scanner`/`analyzers` <- `graph` <- `cli`.
The engine never imports anything UI-related; the future 3D app will consume `GraphDocument` JSON only.

## Pipeline

`scan_repository()`: validate root -> walk -> classify + hash each file -> run analyzers (isolated; a crash
becomes an `analyzer-failed` warning) -> detect frameworks -> build graph (validated) -> health -> result.

## Evidence model

`Evidence(analyzer, kind, path, line, detail, confidence)`. `GraphEdge.evidence` has `min_length=1`
(enforced by Pydantic on construction *and* load) and `validate_graph()` re-checks it. Edges between the same
pair are merged, accumulating evidence. Edge confidence is the strongest evidence confidence.
Absence is never inferred: unresolved/ambiguous imports create **no edge**; they stay on the `ImportInfo`.

## Python module resolution (heuristic; documented limits)

- Primary module name: dotted path from repo root (from `src/` for files under `src`).
- Aliases additionally include the name relative to the nearest ancestor that is not a regular package,
  because scripts/tests are commonly imported that way.
- Relative imports resolve by exact path. Absolute imports use the alias index; a unique primary-name match is
  HIGH confidence, a match via a non-primary alias is MEDIUM, several matches are `ambiguous` (no guess).
- Stdlib detection uses the *scanning* interpreter's `sys.stdlib_module_names`.
- Known limits: namespace packages nested inside regular packages, `sys.path` manipulation, dynamic imports,
  `__all__`/re-exports, conditional imports (all imports are recorded regardless of conditions).
- Imports of undeclared third-party packages become `external_package` nodes, **not** "missing dependency"
  findings. That judgement (transitive deps, environments) belongs to M4.

## Route and API intelligence (M2)

`python-routes` (needs `python-imports` results via `AnalyzerContext.prior`) tracks `Flask`/`Blueprint`/`FastAPI`/`APIRouter`
objects by variable name, follows imports to register blueprints/routers across files, and composes URL prefixes.
`js-api` is a **lexical** analyzer: a lexer blanks comments and string text, call sites are found in the masked code, and
arguments are split with bracket/string awareness. It is not a JavaScript parser; tree-sitter is the planned upgrade.
Matching (`analyzers/api_matching.py`) is static: `confirmed` requires an explicit equal method and fully aligned
segments; anything weaker is `heuristic` with a stated reason; same path but different method is `method_mismatch`.
Known limits: no Django REST routers, no `add_url_rule`, no class-based Flask views, no proxy/rewrite configuration, no
cross-file JS constant resolution except unique names, no JS import resolution (instances are matched by name).

## Security model

Read-only (nothing is written unless `-o` is given; atomic writes). No execution/import of scanned code.
Symlinks never followed; files opened with `O_NOFOLLOW` where available. Sensitive files never opened or hashed.
Secrets redacted (`redaction.py`) from manifest values and error text. Git info read from `.git` files only
(no subprocess). Per-file failures are warnings, never crashes. Home/filesystem-root scans refused.
Not yet addressed (later milestones): sandboxed test execution, local API token/origin checks, AI prompt redaction.

## Deliberate M1 decisions

- Build backend is setuptools (verifiable offline); hatchling is equally valid if you prefer it.
- No SQLite yet: nothing needs persistence until M3 (baselines).
- JS/TS parsing (tree-sitter) deferred to M2 where route/API extraction needs it.
- `Neuron` follows the blueprint example; the class/product name is provisional.

---

## NEUROVERSE 2.0 — Explainability & Architecture Intelligence (Milestones 1–4)

1. **Explainable Relationships & Progressive Levels (Milestone 1)**
   - Aggregated graph edges compute typed summaries (`summarizeAggregatedEdge` in `frontend/src/utils/progressiveGraph.ts`) displaying human-readable labels (e.g., `26 pkg imports`, `7 refs • 6 API calls`) with hover explanations and an expandable `AggregateEdgeInspector` (`Explore all N relationships`, kind/confidence filters, source-file & unique-target counts).
   - Progressive HUD indicator (`Overview — X of Y components shown`) includes an interactive Levels 1–4 guide clarifying that collapsed nodes remain in the graph.
   - `analyze_impact()` (`src/neuroverse/intelligence/impact.py`) bridges `framework:<lang>:<slug>` nodes to matching package/route nodes when evidence-backed links exist, without double-counting dependents.

2. **Deep Repository Understanding & Intelligent Inspector (Milestone 2)**
   - Deterministic frontend aggregation (`frontend/src/utils/repoInsights.ts`) builds `RepositoryOverviewPanel` (project type with certainty level, languages, frameworks, manifests, subsystems, entry points, databases from observed dependencies, API surface, test suites, and health risks).
   - `InspectorPanel` adapts sections by node kind and aggregates directory-level relationships from descendant files/modules (`Subtree Dependencies`, `Subtree Dependents`, `Internal Subsystem Relationships`, and `API Connections`), using trailing-slash path boundaries to prevent prefix leaks (e.g., `src/api/` vs `src/api_v2/`).

3. **Architecture Flow Engine & Component Path Finder (Milestone 3)**
   - `src/neuroverse/intelligence/flow.py` provides `discover_architecture_flows()` and bounded cycle-free BFS `find_component_paths()` (`directed`, `reverse`, `both`) over static architectural edges (`CALLS_API`, `DEFINES_ROUTE`, `CALLS`, `IMPORTS`, `IMPORTS_PACKAGE`, `INHERITS`, `REFERENCES`, `DEPENDS_ON`), exposed via authenticated `GET /api/intelligence/flows` and `POST /api/intelligence/path` with scan-versioned caching.
   - `IntelligenceDrawer` adds the **Architecture Flows** tab with 3D highlighting and click-to-inspect steps.

4. **Guided Repository Tour (Milestone 4)**
   - `frontend/src/utils/repoTour.ts` deterministically generates sequential tour steps from `ScanResult` (Repository Overview → Entry Point → Core Architecture Hub → Internal Dependencies → API & Request Surface → Data & Persistence → Configuration & Manifests → Testing Architecture), omitting unsubstantiated stages and noting uncertainty when entry points or tests are absent.

---

## Companion Track — Project Guardian V1 (Agent Skill)

A separate, dependency-free Agent Skill (`.agents/skills/neuroverse-project-guardian/`) provides project context continuity, scope-drift detection, append-only decision tracking, and Git integrity checks for AI coding agents. It requires no changes to the Python core and invokes `neuroverse` CLI commands strictly optionally and read-only. See [Project Guardian V1](PROJECT_GUARDIAN.md) for architecture and compatibility details.
   - `GuidedTourPanel` provides `Previous`/`Next`, keyboard navigation (`ArrowLeft`/`ArrowRight`/`Escape`), optional autoplay (`Pause`/`Resume`), `Restart`, `Exit Tour`, 3D node + neighbor highlighting, and direct links to `InspectorPanel`, **Path Finder**, and **Architecture Flows**.

### Limitations & Fallbacks
- All flows, paths, responsibilities, and tour steps are derived strictly from static graph evidence and never execute target code or fabricate runtime traces.
- Directories without identifiable static signals report `"Responsibility could not be determined confidently from static evidence."`
- Related tests reflect static import/call/feature associations, not runtime test coverage.

---

## NEUROVERSE 2.1.0 — Language Adapter Registry & Multi-Language Dispatch

- **`DEFAULT_LANGUAGE_REGISTRY` (`src/neuroverse/analyzers/languages.py`):** Centralizes `LanguageAdapterSpec` metadata (`language`, `extensions`, `capability_level`, `parser_backend`, `supports_*` flags) and replaces the hardcoded capability map in `scanner/pipeline.py`.
- **Analyzer Dispatch:** `PolyglotAnalyzer` (`src/neuroverse/analyzers/polyglot.py`) calls `get_all_adapters()` to lazily merge the 9 extended adapters (`src/neuroverse/analyzers/polyglot_extended.py`) alongside the 4 core structural adapters (`Java`, `C`, `C++`, `PHP`). Python uses stdlib `ast`; JS/TS use pinned `tree-sitter` grammars.
- **AST vs Structural Guarantees:** All structural adapters execute zero repository code, require no external SDKs/compilers, leave uncomputed complexity metrics as `None`, and use safe file reads (`read_bytes_safe`). Call extraction on the 11 structural languages with `supports_calls=True` is file-level (capped at 25 callee names per file); Shell and SQL declare `supports_calls=False`.
