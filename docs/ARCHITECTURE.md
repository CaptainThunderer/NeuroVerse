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
