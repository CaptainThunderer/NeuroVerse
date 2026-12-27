# Performance Characteristics & Benchmarks

All numbers below were measured directly on `Windows 11 / Python 3.11.9` using isolated temporary repositories and the validation repositories.

## Measured Multi-Scale Synthetic Benchmarks

Each synthetic repository contains Python modules in 20 subpackages with cross-file call and import edges, measured end-to-end across discovery, hashing, parsing, dependency analysis, graph building, static intelligence, impact indexing, call chains, source retrieval, and report generation:

| Scale | Files | Graph Nodes | Graph Edges | Total Scan | Walk + Hash | Python Imports | Static Analysis | Impact (1st / Cached) | Call Chain | Source Read | Report |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Small (`100`) | 120 | 240 | 433 | 0.317s | 0.225s | 0.080s | 0.006s | 0.42ms / 0.03ms | 0.75ms | 0.75ms | 0.07ms |
| Medium (`1,000`) | 1,020 | 2,040 | 4,033 | 3.174s | 2.052s | 0.851s | 0.165s | 4.82ms / 0.05ms | 8.94ms | 0.94ms | 0.27ms |
| Large (`5,000`) | 5,020 | 10,040 | 20,033 | 24.141s | 15.352s | 4.599s | 2.697s | 246.34ms / 0.07ms | 59.32ms | 0.99ms | 0.87ms |
| Stress (`10,000`) | 10,020 | 20,040 | 40,033 | 123.398s | 45.079s | 18.680s | 41.744s | 203.80ms / 0.13ms | 1378.66ms | 2.40ms | 5.65ms |

## Real-World Repositories & Peak Memory (`tracemalloc`)

| Repository | Files | Modules | Routes | Nodes | Edges | Peak Traced Memory | Impact (HTTP First / Cached) | Report (HTTP) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `D:\Coding\ChronoKeep` | 19 | 4 | 15 | 81 | 100 | 2.77 MB | 5.66ms / 3.18ms | 4.81ms |
| `D:\Coding\NEUROVERSE` | 192 | 148 | 33 | 1,107 | 2,629 | 25.53 MB | 7.84ms / 2.91ms | 4.96ms |
| Synthetic `1,000` files | 1,000 | 1,000 | 0 | — | — | 20.95 MB | — | — |

## Optimizations Verified

1. **Bounded Threaded File Hashing** (`scanner/pipeline.py`): Runs `_describe_file` over a `ThreadPoolExecutor` when `total >= 32` files, reducing 1,000-file walk+hash on Windows from `19.30s` to `2.05s` (`~3×` total scan speedup on 5,000 files: `71.89s -> 24.14s`) while preserving deterministic sorted order.
2. **Framework-Gated Route AST Parsing** (`analyzers/routes_python.py`): Skips redundant secondary AST passes across non-web Python files when no Flask/FastAPI/Django/Starlette imports or `urls.py` files exist (`4.44s -> 0.004s` at 5,000 files).
3. **O(1) Cross-Module Symbol Reference Lookup** (`intelligence/dead_code.py`): Uses a precomputed `Counter` across module `used_names` instead of scanning every module per symbol.
4. **Indexed & Server-Cached Impact Analysis** (`intelligence/impact.py`, `server/app.py`): Reuses `_ImpactGraphIndex` per graph instance, bounds reverse traversal (`max_depth=10`), and caches responses by `(scan_version, target)`, yielding `0.03–0.13ms` repeat engine lookups (`~3ms` HTTP).
5. **Progressive 3D Frontend LOD** (`frontend/src/utils/progressiveGraph.ts`): Displays top-level subsystems (`23/1105` nodes initially on NEUROVERSE) and Web Worker layout (`layout.worker.ts`) so large graphs stay responsive.

## Known Bottleneck Beyond 10,000 Files

- `static-analysis` and `intelligence` scale super-linearly around `10,000+` dense Python modules (`~41.7s` at `10,020` files) primarily inside hotspot/boundary aggregation passes and cycle enumeration. Use `--max-files` / `--exclude` for massive monorepos.

## Polyglot Benchmark Baseline (NEUROVERSE 2.1.0)

Measured on `Windows-10-10.0.26300-SP0` (Python `3.11.9`) using `scripts/benchmark_polyglot.py` (16-language synthetic repository; zero external SDKs required; asserts `imports_extracted == internal + stdlib + external + unresolved + ambiguous`):

| Scale | Files / Lines | Modules / Decls | Imports (`int/std/ext/unres/ambig`) | Cold Scan | Warm Scan (SQLite) | Peak Memory |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Small (`10`/lang) | `160` / `410` | `160` / `230` | `90` (`0/40/50/0/0`) | `2.49s` (`64.4` files/s) | `0.88s` (`2.82x`) | `4.62 MB` |
| Medium (`30`/lang) | `480` / `1,230` | `480` / `690` | `270` (`0/120/150/0/0`) | `7.28s` (`65.9` files/s) | `2.08s` (`3.50x`) | `12.86 MB` |

Synthetic benchmarks measure small polyglot fixtures and should not be generalized directly to every real-world repository layout.
