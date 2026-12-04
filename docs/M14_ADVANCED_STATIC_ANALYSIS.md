# NEUROVERSE M14 — Advanced Static Analysis & Code Intelligence

## Overview

M14 introduces deterministic, offline, AI-free static analysis and code intelligence across both Python (`ast`) and JavaScript/TypeScript (`tree-sitter`) codebases without importing or executing analyzed repository files.

## Architecture & Implementation

```text
Analyzers (python-imports, js-ts-ast)
  ├─ Symbol AST metrics: cyclomatic complexity, nesting depth, LOC, decorators, calls, references
  └─ Module AST usage: line_count, used_names, imported_bindings, has_dynamic_dispatch
       │
       ▼
Intelligence Engine (`src/neuroverse/intelligence/`)
  ├─ call_chains.py      -> Multi-level caller/callee tracing, route-to-handler linking, cycle & unresolved tracking
  ├─ dead_code.py        -> Conservative unused import/symbol/export/module detection with entry-point protection
  ├─ dependencies.py     -> Elementary import cycles with edge evidence + Tarjan Strongly Connected Components
  ├─ complexity.py       -> Deterministic complexity metrics, configurable thresholds, null for unsupported fields
  ├─ hotspots.py         -> Weighted structural concentration & coupling scoring (0–100 scale)
  ├─ boundaries.py       -> Layering rules, cross-subsystem private imports, subsystem cycles, high coupling
  └─ impact.py           -> Extended M14.7 Impact Simulation (cycles, complexity metrics, hotspot ranking)
       │
       ▼
Pipeline & FastAPI (`scanner/pipeline.py`, `server/app.py`)
  └─ ScanResult.static_analysis + cached `/api/intelligence/*` endpoints + `/api/source`
       │
       ▼
Frontend (`IntelligenceDrawer.tsx`, `InspectorPanel.tsx`, `SourceViewerPanel.tsx`)
  └─ 7 synchronized tabs (Call Chains, Dead Code, Cycles, Complexity, Hotspots, Boundaries, Impact)
```

## Analysis Algorithms & Metric Definitions

### 1. Call Chain Exploration (`call_chains.py`)
- Combines graph `CALLS`, `CALLS_API`, `REFERENCES` (to classes), route-to-handler line matching, and raw AST `sym.calls`.
- Performs BFS distance assignment (`depth`) and depth-bounded DFS path enumeration up to `max_depth` (`1..12`, capped at `60` paths per direction).
- Detects direct self-recursion (via AST calls) and mutual/multi-step cycles, setting `is_recursive=True` and terminating cyclic branches cleanly.
- Filters standard builtins/common container methods from unresolved call noise while flagging dynamic/unlinked calls explicitly with `resolution_status="unresolved"`.

### 2. Dead Code & Unused Symbols (`dead_code.py`)
- **Confidence levels**:
  - `confirmed`: Verified unused module import bindings with zero references outside import declarations (excluding `__future__`, `*`, `_`-prefixed imports, and `__init__.py` re-exports).
  - `likely`: Internal unused functions/classes/methods/exports with no dynamic dispatch detected in the repository.
  - `uncertain`: Candidates where package `__init__.py`, entry-point scripts, reflection (`getattr`/`globals`/`locals`/`eval`/`importlib`), or unlinked module imports exist.
- **Protections**: Never flags test files/fixtures, dunder methods (`__*__`), `@app`/`@router`/`@pytest.fixture`/`@property`/`@command`/`@validator`/`@errorhandler`/`@before_request` decorated functions, route-line handlers, or subclasses overriding `BaseModel`/`Analyzer`/`Enum`/`Protocol`/`ABC`.

### 3. Circular Dependencies & SCCs (`dependencies.py`)
- Computes elementary dependency cycles across Python and JS/TS internal imports with `CycleEdge` provenance (`source`, `target`, `line`, `statement`, `resolution_status`, `confidence`) and `all_confirmed`.
- Implements Tarjan's Strongly Connected Components algorithm (`O(V + E)`) for clusters of size `>= 2`.

### 4. Deterministic Complexity (`complexity.py`)
- Computes **cyclomatic complexity** (McCabe branches), **logical nesting depth** (`if/elif` chains kept flat so `elif` chains do not over-count depth), **line count**, **parameter count**, **class method count**, and **structural complexity**:
  - Callable `structural_complexity = CC * 1.5 + nesting * 2.0 + LOC / 15.0 + params * 0.8`
  - Class `structural_complexity = sum(method_scores) + method_count * 1.2`
  - Module `structural_complexity = sum(callable_scores) + symbol_count * 0.6 + import_count * 0.4 + LOC / 40.0`
- Unsupported metrics remain `None` (rendered as `—` in UI), never `0`.
- Default thresholds (`ScanConfig`): `cyclomatic > 10`, `function LOC > 50`, `nesting > 4`, `params > 5`, `class methods > 12`, `module LOC > 400`.

### 5. Code Hotspots (`hotspots.py`)
- Weighted bounded `0..100` structural index combining incoming dependencies (`*2.5`, cap `22`), outgoing dependencies (`*1.4`, cap `14`), call relationships (`*1.2`, cap `18`), max cyclomatic (`*1.5`, cap `20`), cycle/SCC participation (`*6.0`, cap `12`), symbol density (`*0.5`, cap `10`), and unresolved links (`*2.0`, cap `8`).
- Represents structural coupling/concentration only — explicitly documented as **not** a runtime performance benchmark or bug probability prediction.

### 6. Architecture Boundary Analysis (`boundaries.py`)
- Evaluates configurable `BoundaryRule` entries and `layer_order` rules plus built-in conservative layering rules (`models` independent of `cli`/`server`/`analyzers`/`frontend`, `analyzers` independent of `server`/`cli`).
- Identifies cross-subsystem private imports (`_...`), circular subsystem components via Tarjan SCC, highly coupled modules (`fan_in + fan_out >= 10` or both `>= 4`), and excessive responsibility modules (`>= 16` symbols, or `>= 12` symbols across `>= 350` lines and `>= 5` internal imports).

## API Additions (`src/neuroverse/server/app.py`)

All endpoints require the session `X-Neuroverse-Token` header and reuse cached `ScanResult` data:
- `POST /api/intelligence/call-chain` (`target`, `direction`, `max_depth`, `include_unresolved`) — server-cached per scan
- `GET /api/intelligence/static-analysis` (`limit`)
- `GET /api/intelligence/dead-code` (`confidence`, `kind`, `limit`)
- `GET /api/intelligence/cycles` (`limit`)
- `GET /api/intelligence/complexity` (`only_warnings`, `kind`, `limit`)
- `GET /api/intelligence/hotspots` (`limit`)
- `GET /api/intelligence/boundaries` (`kind`, `limit`)
- `POST /api/impact` (extended with `circular_dependencies`, `complexity_metrics`, `hotspot`, and server caching)

## UI Changes (`frontend/src/`)

- Added `IntelligenceDrawer.tsx` with 7 synchronized tabs (`Call Chains`, `Dead Code`, `Cycles`, `Complexity`, `Hotspots`, `Boundaries`, `Impact`) accessible via the top-bar `Intelligence` toggle or `Call Chain` button inside `InspectorPanel.tsx`.
- `Call Chains` renders both an interactive layered SVG call graph (`confirmed` cyan, `heuristic` amber dashed, `unresolved` rose dotted, `recursive` violet) and clickable execution path hierarchies.
- Clicking any item across M14 tabs synchronizes 3D Universe node selection/highlighting and opens the exact file/line in the M13 `SourceViewerPanel`.

## Limitations

- Purely static AST/graph analysis cannot resolve Python dynamic dispatch (`getattr`, callbacks stored in containers, reflection), monkey-patching, or dynamically computed module names.
- JS/TS dead-import analysis operates cleanly on ES module `import` declarations (`imported_bindings`); CommonJS `require()` bindings are not flagged as dead imports.
- Hotspot and complexity scores measure structural size, branching, and coupling — never runtime execution cost or actual defect likelihood.

## Verification

- Verified automated M14 suite in `tests/test_m14_static_analysis.py` plus full M1–M14 regression suite (`pytest -q`).
- Live verified in browser (`http://127.0.0.1:8777`) against both `D:\Coding\ChronoKeep` and `D:\Coding\NEUROVERSE` with 0 console errors and 0 HTTP errors.
