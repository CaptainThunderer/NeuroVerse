# NEUROVERSE M13 — Deep Code Exploration & Developer Intelligence

## 1. Architecture Overview

M13 transforms NEUROVERSE from a 3D repository architecture visualizer into a synchronized code exploration environment while keeping all M1–M12 capabilities intact:

`3D Holographic Node / Edge → Inspector (Relationships & Impact) → Secure /api/source → Integrated Source Viewer`

---

## 2. Backend & Security ([source.py](file:///d:/Coding/NEUROVERSE/src/neuroverse/server/source.py), [app.py](file:///d:/Coding/NEUROVERSE/src/neuroverse/server/app.py))

### `GET /api/source?path=<rel_path>&max_bytes=<limit>`
- **Authentication**: Requires valid per-session `X-Neuroverse-Token` (or `Authorization: Bearer`).
- **Path Traversal & Symlink Protection**:
  - Rejects empty paths, null bytes, absolute paths, `~`, and `..` segments (`403`).
  - Validates every intermediate path segment is not a symlink and verifies `resolved.is_relative_to(repo_root)`.
  - Uses `open_regular_file()` (`O_NOFOLLOW`) from `scanner/paths.py`.
- **Sensitive Files**: Rejects credential-like files (`.env`, `*.pem`, `*.key`, etc.) via `is_sensitive()` (`403`).
- **Binary & Large File Protection**: Detects NUL bytes in the file header (`is_binary: true`, empty content) and caps reads at `512 KB` default (`1 MB` hard ceiling) with `truncated: true`.

### Enhanced `ImpactReport` ([models/intelligence.py](file:///d:/Coding/NEUROVERSE/src/neuroverse/models/intelligence.py), [impact.py](file:///d:/Coding/NEUROVERSE/src/neuroverse/intelligence/impact.py))
- Traverses `IMPORTS`, `IMPORTS_PACKAGE`, `DECLARES`, `DEFINES_ROUTE`, `CALLS_API`, `CALLS`, `INHERITS`, `REFERENCES`, and `DEPENDS_ON` edges.
- Reports `direct_dependents`, `direct_dependencies`, `transitive_dependents`, `callers`, `callees`, `inheritance`, `affected_files`, `affected_routes`, `affected_features`, `affected_tests`, `confirmed_count`, and `heuristic_count`.

### Exact Symbol & Route Ranges ([builder.py](file:///d:/Coding/NEUROVERSE/src/neuroverse/graph/builder.py))
- Symbol nodes (`class`, `function`, `method`) now include `attributes.end_line`, and `route` nodes include `line` so source navigation highlights exact symbol definitions and route decorators.

---

## 3. Frontend Code Exploration ([SourceViewerPanel.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/SourceViewerPanel.tsx), [syntaxHighlight.ts](file:///d:/Coding/NEUROVERSE/frontend/src/utils/syntaxHighlight.ts), [InspectorPanel.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/InspectorPanel.tsx))

- **Integrated Source Code Viewer**:
  - Zero-dependency tokenizer supporting Python, JavaScript, TypeScript, JSX, TSX, HTML, CSS, JSON, and Markdown.
  - Line numbers, symbol header (`kind`, `name`, `signature`, `parent`, `Lstart–end`), range highlighting, smooth scroll-to-line, in-file search (`Previous`/`Next` match jump), large-file chunked rendering (`1500` lines initial cap with expand button), and Split / Focus / Close view controls.
- **Code Relationship Inspector & Impact Explorer**:
  - Categorizes relationships into **Callers**, **Callees**, **Imports / Dependencies**, **Imported By**, **Inheritance**, **Class Methods**, **API Connections**, and **References**, with `confirmed` / `heuristic` / `unresolved` badges.
  - Every relationship row allows clicking the peer node (navigating 3D selection + synchronized Source Viewer) OR clicking `@ path:line` (jumping directly to the import statement, call site, inheritance declaration, route decorator, or API call).
  - **Impact Explorer** tab displays confirmed vs heuristic edge counts, direct/transitive dependents, callers/callees, inheritance, affected files, and affected test suites with explicit static-analysis limitations.

---

## 4. Verification Results

- **Python Test Suite** (`pytest -q`, including [test_m13_code_exploration.py](file:///d:/Coding/NEUROVERSE/tests/test_m13_code_exploration.py)): **364 passed, 4 skipped** in `10.63s`.
- **Frontend TypeScript + Vite Build** (`npm run build`): `tsc -b && vite build` exited with code `0` (`6.85s`, 2176 modules).
- **Live Browser Verification (`1440×900`)**:
  - **`D:\Coding\ChronoKeep`**: Located `expiry_status`, opened `ChronoKeep_Basic/app.py` (`PYTHON`, `421 lines`, `FUNCTION expiry_status(expiry_date) L49–69`), tested in-file search (`return`, `1/39`), followed caller link to `ChronoKeep_Basic/tests/test_expiry.py:60` and `test_valid_status` (`L60–65`), and verified Impact Explorer (`Confirmed edges: 7`, `Direct Dependents (6)`, `Affected Test Suites (1)`).
  - **`D:\Coding\NEUROVERSE`**: Scanned (`1007 nodes`), opened `frontend/src/App.tsx` (`TSX`, `700 lines • 27.0 KB`) with **0 console/page errors** and **0 HTTP `>= 400` errors**.
