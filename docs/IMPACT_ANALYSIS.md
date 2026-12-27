# NEUROVERSE 2.2.0 — Interface-Aware Change Impact

**Status:** Unreleased development on `feat/2.2-accuracy-reliability`.

## Capabilities
- **Indexed Reverse Graph Traversal (`src/neuroverse/intelligence/impact.py`):** Distinguishes direct vs transitive dependents, bridges `framework:*` nodes to evidence-backed package/route seeds, deduplicates paths, and enforces bounded traversal.
- **Interface-Aware Symbol Diffing (`src/neuroverse/intelligence/diff_impact.py`):** Classifies symbol changes into `symbol_added`, `symbol_removed`, `required_param_added`, `signature_changed`, `inheritance_changed`, and `internal_implementation`.
- **Optional Read-Only Git Diff Helper:** `get_git_changed_files()` runs read-only `git diff --name-only` when explicitly called; ordinary repository scanning never requires Git.

## Guarantees
Results describe **evidence-backed potential impacts**, not guarantees that a change will break a consumer.
