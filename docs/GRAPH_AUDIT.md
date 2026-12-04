# NEUROVERSE Graph Accuracy & 3D Visualization Audit

## 1. End-to-End Data Flow Traced

`Source Code → Analyzers → Graph Builder → Serialized Graph → Frontend Adapter → 3D Renderer`

1. **Scanner (`scanner/walker.py`, `classify.py`, `pipeline.py`)**: Safely walks repository, respects `.gitignore`, hashes files, detects languages/roles.
2. **Analyzers (`analyzers/registry.py`)**:
   - `manifests`: Parses `pyproject.toml`, `requirements*.txt`, `package.json`.
   - `python-imports`: Parses Python AST for imports and top-level `SymbolInfo` (`class`, `function`, `method`).
   - `python-routes`: Extracts Flask/FastAPI/Django routes.
   - `js-api`: Lexical `fetch`/`axios` call extraction.
3. **Graph Builder (`graph/builder.py`)**: Builds `ArchitectureGraph` (`nodes`, `edges`) and validates invariants (`validate_graph`).
4. **Serialization (`graph/serialization.py`)**: Versioned JSON (`ScanResult` / `GraphDocument`).
5. **Frontend (`frontend/src/`)**: `layout.worker.ts` computes 3D coordinates off-thread; `UniverseCanvas.tsx` renders nodes and edges; `InspectorPanel.tsx` displays node details.

## 2. Identified Gaps & Inaccuracies

| Area | Finding | Impact | Fix Plan |
|---|---|---|---|
| **Graph Models (`models/graph.py`)** | Missing `class`, `function`, `method`, `api_call` in `NodeKind`; missing `calls`, `inherits`, `depends_on`, `implements`, `references` in `EdgeKind`; `GraphEdge` lacks `resolution_status` (`confirmed`/`heuristic`/`unresolved`). | Symbols and frontend API calls cannot be first-class graph nodes; heuristic vs confirmed vs unresolved edges are not explicitly typed on edges. | Upgrade `NodeKind`, `EdgeKind`, `ResolutionStatus`, and `GraphEdge` (preserving backward-compatible defaults for schema 1.x). |
| **Python AST Analysis (`python_imports.py`)** | Extracts `SymbolInfo` names/lines only; does not extract parameters, class inheritance (`bases`), static calls (`ast.Call`), class references, `__all__` re-exports, or dynamic imports (`importlib.import_module`). | `inherits`, `calls`, and `references` relationships are missing; inspector cannot show function parameters or parent classes. | Extend `SymbolInfo` with `bases`, `parameters`, `calls`, `references`; resolve static internal calls/inheritance in `builder.py`. |
| **JS/TS Analysis (`tree_sitter_js.py`)** | `extract_js_symbols` was never wired into `AnalyzerRegistry`; JS/TS `import`/`export` statements (named, default, namespace, relative resolution) and `extends` are not extracted into `ModuleInfo`. | JS/TS files appear as plain `FILE` nodes with no symbols, no internal JS/TS import graph, and no inheritance. | Register a `js-ts-ast` `Analyzer` using Tree-sitter for JS/TS/JSX/TSX imports, exports, classes, functions, methods, parameters, and `extends`. |
| **Graph Builder (`graph/builder.py`)** | Does not emit `CLASS`, `FUNCTION`, `METHOD`, or `API_CALL` nodes; `CALLS_API` links `file:` directly to `route:` instead of `file -> api_call -> route`; `External Dependency` vs `Dependency` naming. | Code-level hierarchy is invisible in the graph; unmatched frontend API calls have no `API_CALL` node in the graph. | Emit `CLASS`, `FUNCTION`, `METHOD`, `API_CALL` nodes with `CONTAINS`, `INHERITS`, `CALLS`, `REFERENCES`, `DEPENDS_ON`, `CALLS_API` edges and honest `resolution_status`. |
| **3D Hierarchy & Interaction (`frontend/`)** | No breadcrumb drill-down (Repository → Subsystem → Directory → File/Module → Class/Function/Method); incoming vs outgoing edges not visually distinguished on selection; no "Isolate Component" mode; no `InstancedMesh` LOD for large graphs. | Large repos can clutter the 3D scene; users cannot progressively drill into a file's classes/functions and step back up. | Add breadcrumb drill-down, progressive LOD (`InstancedMesh` for large node counts), distinct incoming (purple) vs outgoing (cyan) edge colors, and component isolation. |
