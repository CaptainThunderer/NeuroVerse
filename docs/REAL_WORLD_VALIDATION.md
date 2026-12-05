# Real-World Repository Validation

> **Historical Note:** Point-in-time validation snapshot recorded prior to the Python-first (`[viz]`) packaging consolidation.

## 1. Target Repositories

1. **Primary Target**: `D:\Coding\ChronoKeep` (read-only scan; target repository untouched).
   - Saved artifacts inside workspace: `validation_outputs/chronokeep_scan.json`, `validation_outputs/chronokeep_graph.json`, `validation_outputs/chronokeep_report.md`.
2. **Secondary Multi-Language Target**: `D:\Coding\NEUROVERSE` (self-scan of Python + TypeScript/React + Rust workspace).

---

## 2. Scan Statistics (`D:\Coding\ChronoKeep`)

| Metric | Observed Value |
|---|---|
| Files scanned | 19 |
| Directories | 6 |
| Languages | HTML (7), Python (3), Markdown (2), CSS (1), JavaScript (1), Text (1) |
| Frameworks detected | Flask (`python`, `high` confidence) |
| Modules (`ModuleInfo`) | 4 (3 Python + 1 JS) |
| Classes | 2 |
| Functions | 22 |
| Methods | 12 |
| Declared dependencies | 2 |
| External packages (undeclared) | 1 (`werkzeug`) |
| Backend routes | 15 |
| Frontend API calls | 0 |
| Graph nodes | 81 |
| Graph edges | 100 (`99 confirmed`, `1 heuristic`, `0 unresolved`) |
| Discovered test suites | 1 (`unittest` / `ChronoKeep_Basic/tests/test_expiry.py`) |
| Findings | 1 (`undeclared-dependency`: `werkzeug` imported in `ChronoKeep_Basic/app.py:12`) |

### Secondary Target (`D:\Coding\NEUROVERSE`)

- **169 files**, **130 modules**, **960 nodes**, **2,261 edges** (`638 calls`, `325 imports`, `48 inherits`, `201 references`, `24 routes`, `12 api_call`, `7 calls_api`).

---

## 3. Graph Accuracy Observations (`ChronoKeep`)

- **Routes**: All 15 Flask routes in `ChronoKeep_Basic/app.py` were discovered with exact HTTP methods, paths, handler names, and line numbers (e.g., `GET /`, `GET /api/health` @ L407, `POST /documents/<int:document_id>/renew` @ L330).
- **Python Imports & Uncertainty**:
  - `ChronoKeep_Basic/app.py:14 -> ChronoKeep_Basic/db.py` resolved as `confirmed`.
  - `ChronoKeep_Basic/tests/test_expiry.py:16 -> ChronoKeep_Basic/db.py` resolved as `heuristic` because `test_expiry.py` resides in a nested `tests/` directory and resolves `db` via a non-primary alias.
- **Static Call Edges**:
  - `func:ChronoKeep_Basic/app.py:add_document -> func:ChronoKeep_Basic/db.py:get_db` (`confirmed`, `ChronoKeep_Basic/app.py:208`).
  - `func:ChronoKeep_Basic/app.py:dashboard -> func:ChronoKeep_Basic/app.py:expiry_status` (`confirmed`, `ChronoKeep_Basic/app.py:168`).
  - `TestExpiryStatusLogic.*` methods in `test_expiry.py` linked to `func:ChronoKeep_Basic/app.py:expiry_status` with exact test method line numbers.
- **Frontend API Calls**:
  - Inspected `ChronoKeep_Basic/static/js/app.js` directly: it is a server-rendered Jinja2/DOM script (`renewForm.action = ...`) with no `fetch`/`axios` calls. `API_CALLS: 0` is accurate and no speculative API edges were fabricated.
- **JS/TS AST Parsing**:
  - `ChronoKeep_Basic/static/js/app.js` was parsed by `js-ts-ast` (Tree-sitter), extracting 4 JS functions (`updateThemeIcon`, `applyFilters`, `openRenewModal`, etc.).

---

## 4. 3D Visualization & Live Interaction Observations

Launched the local FastAPI/WebSocket server on `http://127.0.0.1:8765/?token=nv-val-token` serving `frontend/dist` and verified in a live browser:

- **3D Canvas**: Rendered (`862x746`) with zero uncaught console or page errors.
- **Metrics Pill**: Displayed `ChronoKeep`, `19 files • 4 modules • 15 routes`, `81 nodes • 100 edges • 1 findings`.
- **Modes**: Switched cleanly across **Universe**, **Explorer**, **Diagnostic**, and **Timeline** (showing saved SQLite historical snapshot).
- **Search**: Typing `app.py` highlighted `app.py` and its 15 connected Flask route nodes in the 3D scene.

---

## 5. Performance Measurements

| Operation | Target | Observed Duration |
|---|---|---|
| Full Scan + Graph Build | `ChronoKeep` (19 files, 81 nodes) | **0.2739s** (`pipeline`: `0.2379s`) |
| JSON Serialization (`ScanResult` + `GraphDocument`) | `ChronoKeep` (154.7 KB / 106.4 KB) | **0.0012s** |
| Full Scan + Graph Build | `NEUROVERSE` (169 files, 960 nodes, 2,261 edges) | **2.8452s** |
| Synthetic Scale Benchmark | 200 Python modules (400+ nodes) | **< 10.0s** |

---

## 6. Bugs Found & Fixed During Validation

1. **Top-Bar Overlap on Narrow Viewports (`frontend/src/App.tsx`)**:
   - *Observed*: At `862x746`, post-scan top-bar controls caused the `"Locate node..."` search input to overlap part of the `"Scan"` button.
   - *Fix*: Made the top command bar responsive (`flex-wrap`, `min-h-[3.5rem]`, responsive input widths `w-36 md:w-48 lg:w-56` and `w-24 md:w-32 lg:w-36`, `shrink-0` on action buttons) and verified clean `vite build`.

---

## 7. Remaining Limitations

- **HTML `<script>` / Jinja Form Actions**: Server-rendered HTML `<form action="...">` targets are not treated as `fetch`/`axios` SPA API calls.
- **Dynamic Dispatch**: Python `getattr`/`setattr` or runtime-computed callbacks are intentionally not guessed as static `calls` edges.
- **Tauri Binary Compilation**: `cargo`/`rustc` are not installed in this environment, so the Tauri desktop shell was verified at the frontend + FastAPI/WebSocket layer rather than compiled into a Windows `.exe` installer here.
