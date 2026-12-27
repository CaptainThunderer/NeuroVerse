# NEUROVERSE 2.2.0 — Evidence, Confidence & Provenance Model

**Status:** Unreleased development on `feat/2.2-accuracy-reliability` (Schema `1.1` preserved via additive optional fields).

## Core Principle
NEUROVERSE never presents an inference as an established fact.

## Resolution Statuses (`src/neuroverse/models/graph.py`)
- `confirmed` — Direct AST or verified cross-stack match.
- `resolved_structural` — Resolved by comment/string-aware structural analysis without full compiler semantics.
- `heuristic` — Plausible inference requiring developer review.
- `runtime_observed` — Derived from imported runtime/coverage evidence for a specific execution.
- `unresolved` — Referenced statically, target could not be confirmed offline.
- `unsupported` — Syntax or ecosystem outside current static capabilities.

## Evidence Fields (`src/neuroverse/models/common.py`)
Additive optional fields on `Evidence` preserve full compatibility with Schema `1.1` JSON exports:
- `column`, `extraction_method`, `adapter_version`
- `provenance`: `static` (default) or `runtime`
- `conditional_context`: guard/platform condition when known
- `limitation`: explicit analysis boundary affecting the observation
