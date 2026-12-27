# NEUROVERSE Language Support Matrix

NEUROVERSE reports each language's exact analysis depth honestly via `LanguageStat.analysis_capability` and `DEFAULT_LANGUAGE_REGISTRY` (`src/neuroverse/analyzers/languages.py`). Unsupported metrics (such as full-AST cyclomatic complexity for structural adapters) remain `None` rather than fabricated zeros.

---

## Capability Levels

| Level | Meaning |
| :--- | :--- |
| `full_ast` | Parsed into a full AST using Python stdlib `ast` or pinned Tree-sitter grammars (`tree-sitter-javascript`, `tree-sitter-typescript`). Extracts modules, imports, symbols, calls, inheritance, and complexity metrics. |
| `structural` | Comment- and string-aware structural parsing with zero external SDKs/compilers and zero code execution. Extracts modules, imports/includes, types/classes/structs/traits/tables, functions/methods, file-level call candidates (capped at 25 per file, not AST body-scoped), inheritance (where supported), and entry points. Complexity remains `None`. |
| `manifest_only` | Manifest and configuration extraction (`pyproject.toml`, `requirements*.txt`, `package.json`, YAML/TOML/JSON/INI). |
| `file_only` | Path/extension/shebang recognition, file size, SHA-256 hash, and directory containment only. |

---

## Supported Languages (Unreleased 2.1.0 Development)

> **Release Note:** **NEUROVERSE 2.1.0** includes `full_ast` for Python/JS/TS, `structural` for all 13 languages below (**Go, Rust, Java, C, C++, C#, PHP, Ruby, Kotlin, Swift, Scala, Shell, SQL**), and the centralized `LanguageAdapterRegistry`. Published **NEUROVERSE 2.0.0** includes `full_ast` for Python/JS/TS and `structural` for Java, C, C++, and PHP only.

| Language | Extensions | Parser Backend | Capability | Imports | Symbols | Calls | Inheritance | Complexity |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **Python** | `.py`, `.pyi` | stdlib `ast` | `full_ast` | Yes | Yes | Yes | Yes | Yes |
| **JavaScript / JSX** | `.js`, `.mjs`, `.cjs`, `.jsx` | `tree-sitter-javascript` | `full_ast` | Yes | Yes | Yes | Yes | Yes |
| **TypeScript / TSX** | `.ts`, `.mts`, `.cts`, `.tsx` | `tree-sitter-typescript` | `full_ast` | Yes | Yes | Yes | Yes | Yes |
| **Go** | `.go` | `structural-adapter` | `structural` | Yes | Yes | Yes | No | No (`None`) |
| **Rust** | `.rs` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes (`impl Trait for`) | No (`None`) |
| **Java** | `.java` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **C** | `.c`, `.h` | `structural-adapter` | `structural` | Yes | Yes | Yes | No | No (`None`) |
| **C++** | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hh` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **C#** | `.cs` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **PHP** | `.php` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **Ruby** | `.rb` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **Kotlin** | `.kt`, `.kts` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **Swift** | `.swift` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **Scala** | `.scala` | `structural-adapter` | `structural` | Yes | Yes | Yes | Yes | No (`None`) |
| **Shell / Bash** | `.sh`, `.bash`, `.zsh` | `structural-adapter` | `structural` | Yes | Yes | No | No | No (`None`) |
| **SQL** | `.sql` | `structural-adapter` | `structural` | Yes (`REFERENCES`/`JOIN`/`FROM`) | Yes (`TABLE`/`VIEW`/`FUNCTION`/`PROCEDURE`) | No | No | No (`None`) |
| **JSON / YAML / TOML / INI** | `.json`, `.yml`, `.yaml`, `.toml`, `.ini`, `.cfg` | `manifest-analyzer` | `manifest_only` | — | — | — | — | — |

Other recognized extensions (e.g., `.dart`, `.lua`, `.html`, `.css`, `.scss`, `.vue`, `.svelte`, `.xml`, `.md`, `.rst`, `.txt`, `Dockerfile`, `Makefile`, `CMakeLists.txt`, `.ps1`, `.bat`) are classified as `file_only`.

---

## Evaluation of `tree-sitter-language-pack`

We evaluated [`xberg-io/tree-sitter-language-pack`](https://github.com/xberg-io/tree-sitter-language-pack) as a potential multi-language parser backend:

- **License:** MIT (permissive grammars, no GPL).
- **Behavior:** Downloads compiled grammars **on demand** by default unless pre-populated via `ts-pack download` and `TREE_SITTER_LANGUAGE_PACK_CACHE_DIR`.
- **Decision:** **Not added as a mandatory core dependency.** NEUROVERSE guarantees strictly offline, zero-network scanning by default and must never silently download grammars at scan time. We retain pinned `tree-sitter-javascript` and `tree-sitter-typescript` in core alongside our zero-dependency structural adapters. `tree-sitter-language-pack` remains a candidate for a future opt-in `[polyglot]` extra requiring explicit local pre-fetching.

---

## Structural Adapter Limitations

To stay honest about static precision without external compilers or language servers:

- **File-level call extraction:** Structural adapters (`Go`, `Rust`, `Java`, `C`, `C++`, `C#`, `PHP`, `Ruby`, `Kotlin`, `Swift`, `Scala`) run `_extract_calls()` across the cleaned file text and attach the same list (capped at 25 callee names) to each function/method in that file. Calls are **not** AST body-scoped per symbol.
- **No fabricated complexity metrics:** `cyclomatic_complexity` and `nesting_depth` remain `None` on structural symbols.
- **String/comment handling:** Go raw backtick strings, Rust lifetimes (`'a`, `'static`), and Kotlin/Swift/Scala triple-quoted strings (`"""..."""`) are handled explicitly to avoid false-positive declarations or swallowed files. Deeply nested generics, macros, and preprocessor directives may still produce incomplete or missed declarations.
- **Import resolution:** Relative imports resolve against repository paths; package/module imports use exact and tail matching without full build-system resolution (e.g., no `go.mod`, `Cargo.toml`, Maven/Gradle, or NuGet graph solving). Standard-library tables exist for Python, C, C++, and Java; the 9 newer structural adapters currently classify stdlib imports (e.g., `fmt`, `std::fmt`, `System`, `Foundation`) under `external`.

---

## Polyglot Benchmark Baseline (`scripts/benchmark_polyglot.py`)

Measured on `Windows-10-10.0.26300-SP0` (Python `3.11.9`) with synthetic 16-language fixture repositories (zero external SDKs required). Every run asserts that `imports_extracted == internal + stdlib + external + unresolved + ambiguous`.

| Metric | Small (`10` files/lang) | Medium (`30` files/lang) |
| :--- | :---: | :---: |
| Total files / lines | `160` / `410` | `480` / `1,230` |
| Modules extracted | `160 / 160` | `480 / 480` |
| Declarations extracted | `230` | `690` |
| Imports extracted | `90` | `270` |
| — `internal` / `stdlib` / `external` / `unresolved` / `ambiguous` | `0 / 40 / 50 / 0 / 0` | `0 / 120 / 150 / 0 / 0` |
| Imports reconciled | `True` | `True` |
| Graph nodes / edges | `412` / `456` | `1,192` / `1,336` |
| Cold scan duration | `2.49s` (`64.4` files/s) | `7.28s` (`65.9` files/s) |
| Warm incremental scan (SQLite cache) | `0.88s` (`2.82x` faster) | `2.08s` (`3.50x` faster) |
| Peak traced Python memory | `4.62 MB` | `12.86 MB` |
| Deterministic module output | `True` | `True` |

Reproduce with:

```powershell
python scripts/benchmark_polyglot.py --scale small
python scripts/benchmark_polyglot.py --scale medium
```
