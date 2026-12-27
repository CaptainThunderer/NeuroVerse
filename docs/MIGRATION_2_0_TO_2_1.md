# Migration Guide: NEUROVERSE 2.0.0 to 2.1.0

NEUROVERSE **2.1.0** keeps **JSON Schema `1.1`**, the existing `Project` Python API, and all CLI commands backward-compatible while expanding multi-language structural intelligence and centralizing capability reporting.

---

## Upgrade Commands

```powershell
# Core library & CLI (Python 3.11+, no language SDKs required)
python -m pip install --upgrade neuroverse

# With interactive 3D visualization
python -m pip install --upgrade "neuroverse[viz]"
```

---

## What Changed in 2.1.0

### 1. Extensible Language Adapter Registry (`src/neuroverse/analyzers/languages.py`)
- Added `LanguageAdapterSpec` and `DEFAULT_LANGUAGE_REGISTRY` as the single source of truth driving `LanguageStat.analysis_capability` reporting in `src/neuroverse/scanner/pipeline.py`.
- Explicitly separates `full_ast`, `structural`, `manifest_only`, and `file_only` capabilities.

### 2. Nine Additional Structural Language Adapters (`src/neuroverse/analyzers/polyglot_extended.py`)
Upgrades the following languages from `file_only` to `structural` (zero external SDKs/compilers required; zero target-code execution):
- **Go** (`.go`) — includes raw backtick string handling.
- **Rust** (`.rs`) — includes lifetime token handling and `impl Trait for Type` base merging.
- **C#** (`.cs`)
- **Ruby** (`.rb`)
- **Kotlin** (`.kt`, `.kts`) — includes triple-quoted string handling.
- **Swift** (`.swift`) — includes triple-quoted string handling.
- **Scala** (`.scala`) — includes triple-quoted string handling.
- **Shell / Bash** (`.sh`, `.bash`, `.zsh`) — supports `function f {`, `function f() {`, and `f() {`; `supports_calls=False`.
- **SQL** (`.sql`) — `CREATE TABLE/VIEW/FUNCTION/PROCEDURE` and `REFERENCES/JOIN/FROM`; `supports_calls=False`.

These join the existing structural adapters (**Java, C, C++, PHP**) and full-AST analyzers (**Python, JavaScript, TypeScript**).

### 3. Reproducible Benchmark & Documentation
- Added `scripts/benchmark_polyglot.py` (16-language cold/warm/memory benchmark with reconciled 5-category `ImportResolution` accounting and `--scale small|medium`).
- Added `docs/LANGUAGE_SUPPORT.md` (capability matrix, structural limitations disclosure, and `tree-sitter-language-pack` offline evaluation).
- Added `tests/test_polyglot_extended.py`.

---

## Compatibility & Known Limitations
- **Schema version:** Unchanged at **`1.1`**.
- **Breaking changes:** None.
- **Structural limitations:** Call extraction for the 11 structural languages that support it is **file-level** (capped at 25 callee names per file), not AST body-scoped. Complexity metrics remain `None`. The 9 newer structural adapters currently classify stdlib imports as `external`.
