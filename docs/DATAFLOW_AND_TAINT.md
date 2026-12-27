# Intraprocedural Data-Flow & Conservative Taint Analysis

**Status:** Unreleased development on `feat/2.2-accuracy-reliability` (Python stdlib `ast` only).

## Scope
- Tracks **intraprocedural** flows inside each function/method (`param`, `assign`, `reassign` with versioned `var#1`/`var#2`, `call_arg`, `return`, conditional branch context).
- Bounded at `MAX_FLOWS_PER_FUNCTION = 250` to prevent path/memory explosion.
- **Taint analysis** reports `potential` or `conditional` flows only — never claims exploitability or full interprocedural semantics.

## Context-Sensitive Sanitizers (All Advisory-Only)
No sanitizer unconditionally suppresses a finding because static AST analysis cannot verify every downstream context:
- `html.escape` / `bleach.clean` → **advisory only** (`confidence="low"`); covers HTML text/fragments only, never JS/CSS/URL contexts.
- `shlex.quote` → **advisory only** (`confidence="low"`); POSIX-shell-only and unsafe for `cmd.exe`/PowerShell.
- `os.path.basename` → **advisory only** (`confidence="low"`); does not guarantee symlink/reserved-name containment.
- Generic string methods (`.strip()`, `.lower()`) retain taint at normal confidence.

## Public API & CLI
- `Project.analyze_dataflow()`
- `Project.analyze_taint()`
- `Project.analyze_interprocedural_dataflow()`
- `Project.analyze_interprocedural_taint()`
- `neuroverse dataflow [path] [--json]`
- `neuroverse taint [path] [--json]`
- `neuroverse interproc [path] [--json]`

## Interprocedural Analysis (Milestone 5)
`src/neuroverse/intelligence/interprocedural.py` builds reusable `FunctionSummary` records keyed by stable `f"{path}:{scope}"` identities, resolves local and explicitly imported Python functions (leaving external/dynamic calls `unresolved`), supports positional and exact keyword argument bindings, detects direct & mutual recursion, and propagates parameter/return taint with bounded fixed-point iteration (`MAX_FIXED_POINT_ROUNDS = 6`, exposing `fixed_point_converged`). Summaries are computed on demand and are **not yet persisted** in SQLite (`ANALYZER_CACHE_VERSION = "2.2-interproc-v1"` handles cache compatibility invalidation only).

## Visual Intelligence APIs & UI (Milestone 6)
The local FastAPI server exposes authenticated, read-only, bounded endpoints (requiring `X-Neuroverse-Token` and an active scan):
- `GET /api/intelligence/dataflow` — intraprocedural Python AST flows, `unsupported_languages`, and truncation flags.
- `GET /api/intelligence/taint` — intraprocedural Python taint findings plus `advisory_sanitizers` and `sanitizer_policy`.
- `GET /api/intelligence/interproc` — summaries, call resolutions, atomic `arg_to_param` / `return_to_caller` edges, taint findings, `recursive_functions`, `fixed_point_converged`, and `persistence_note`.
- `POST /api/intelligence/trace` — safe offline JSONL trace import via validated repo-relative `trace_path` or bounded inline `content` (max 10 MB; never executes target code).

These power the **Data Flow**, **Taint**, and **Traces** tabs inside `frontend/src/components/IntelligenceDrawer.tsx` (with persistent Dark/Light theme tokens). Direct sink calls are detected in both expression statements (`ast.Expr`) and return expressions (`ast.Return`) without duplicate reporting; interprocedural summaries also detect direct sink calls assigned via `ast.Assign`.

## JavaScript & TypeScript Intraprocedural Analysis (Milestone 8)
`src/neuroverse/intelligence/js_dataflow.py` reuses NEUROVERSE's existing Tree-sitter JS/TS/TSX parsers (`analyzers.tree_sitter_js._get_parser`) with zero new dependencies:
- **Supported constructs:** `function_declaration`, `method_definition`, `arrow_function`, `function_expression`, `const`/`let`/`var` declarations, assignment/reassignment versioning (`name#1`, `name#2`), `return_statement`, `if_statement` conditional context, and `await_expression` unwrapping.
- **Advisory-only JS/TS sanitizers:** `DOMPurify.sanitize`, `escapeHtml`, `encodeURIComponent`, and `path.basename` never unconditionally suppress findings (`confidence="low"` with context caveats).
- **Public APIs:** `Project.analyze_jsts_dataflow()`, `Project.analyze_jsts_taint()`, and additive JS/TS support on `GET /api/intelligence/dataflow` and `GET /api/intelligence/taint`.
- **Scope:** Intraprocedural in `js_dataflow.py`; cross-function summaries live in `js_interprocedural.py`.

## JavaScript & TypeScript Interprocedural Analysis (Milestone 9)
`src/neuroverse/intelligence/js_interprocedural.py` extends interprocedural summaries, call resolution, data-flow edges, and conservative taint findings to JavaScript, TypeScript, and TSX using the shared `interprocedural.py` dataclasses (with additive `language` fields):
- **Call & module resolution:** Same-module calls plus ES module named, aliased, default, and namespace imports/exports and relative path resolution (`.ts`, `.tsx`, `.js`, `.jsx`, `.mts`, `.cts`, `.mjs`, `.cjs`, and `/index.*`). Dynamic `import()` is reported honestly as `unsupported`; CommonJS `require()` and dynamic property calls remain `unresolved`.
- **Bounds & recursion:** `MAX_JS_FIXED_POINT_ROUNDS = 6`, `MAX_JS_SUMMARIES = 1000`, `MAX_JS_CALL_RESOLUTIONS = 2000`, `MAX_JS_FINDINGS = 500`. Detects direct/mutual recursion and terminates safely on cyclic module imports.
- **Public API & Server:** `Project.analyze_jsts_interprocedural_dataflow()`, `Project.analyze_jsts_interprocedural_taint()`, and `GET /api/intelligence/interproc` (keeping Python, JS, TS, and TSX identities distinct). `ANALYZER_CACHE_VERSION = "2.2-jsts-modules-v1"`.

## Advanced JS/TS Module Resolution (Milestone 10)
`src/neuroverse/intelligence/js_modules.py` adds deterministic, offline, zero-execution module/export resolution consumed by `js_interprocedural.py`:
- **ES module re-exports & barrels:** Named, aliased, default, `export * from`, and `export * as ns from` (including namespace re-export member calls such as `utilities.runQuery()`) across multi-level barrel chains (`MAX_REEXPORT_DEPTH = 12`, i.e., up to 11 intermediate barrels / 12 re-export hops from importing module to leaf declaration; `MAX_MODULE_NODES = 2000`). Conflicting `export *` sources report `ambiguous` (never arbitrarily chosen); cyclic re-exports terminate cleanly as `unresolved`.
- **CommonJS:** `require('./mod')`, destructured/aliased `const { a: b } = require('./mod')`, `exports.fn`, `module.exports.fn`, `module.exports = { fn }`, and `module.exports = fn` (`module.exports` reassignment clears prior named exports).
- **Literal dynamic imports:** `await import('./mod')` resolves statically when the specifier is a plain string literal (no runtime loading); computed `import(expr)` remains `unsupported`.
- **Containment & evidence:** Relative specifiers escaping the repository root (`..`) return `None`. `CallResolution` preserves `resolution_strategy`, `resolution_chain` (every intermediate barrel hop), `candidates`, and `reason` end to end through `GET /api/intelligence/interproc` and `DataFlowExplorer.tsx`. `tsconfig.json` `paths` aliases remain deferred.
