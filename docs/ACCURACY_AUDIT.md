# NEUROVERSE 2.2.0 — Independent Baseline & Accuracy Audit

**Branch:** `feat/2.2-accuracy-reliability`
**Baseline commit:** `0927d102d2c05b47121a429d1adc5939f91e604b` (docs follow-up on published **`2.1.0`**, tag `v2.1.0` → `162bb6912f518f28760164733123ca076682619c`)
**Note on PyPI version:** Published PyPI version is **`2.1.0`** (verified via `https://pypi.org/pypi/neuroverse/2.1.0/json`). Any earlier note claiming PyPI still listed `1.0.2` is obsolete.

---

## Audit Status of the 11 Architecture Concerns

| # | Area | Status | Evidence / Root Cause | Severity | Milestone 1 Action |
| :---: | :--- | :--- | :--- | :---: | :--- |
| 1 | **Function-level call attribution (structural adapters)** | **Confirmed defect** | Reproduced live: `Order.java`, `order.go`, and `order.rs` attached every call in the file *plus* the function's own declaration name (e.g., `processOrder`, `ProcessOrder`, `process_order`) to every method/function. Python (`ast`) and JS/TS (`tree-sitter`) were already properly scoped. | **P0** | Implement brace-body (`extract_brace_body`) and Ruby `def..end` body extraction across all 11 call-extracting structural adapters; withhold calls when no body exists. |
| 2 | **Language semantics & dependency resolution** | **Design limitation** | 9 newer structural adapters (`Go`, `Rust`, `C#`, `Ruby`, `Kotlin`, `Swift`, `Scala`, `Shell`, `SQL`) lack stdlib tables and manifest/lockfile resolution (`go.mod`, `Cargo.toml`, `pom.xml`, `.csproj`, `composer.json`, `Gemfile`, `Package.swift`). | **P1** | Planned for Milestone 2. |
| 3 | **Change-impact precision & interface awareness** | **Partially implemented** | `intelligence/impact.py` performs indexed reverse BFS and framework-to-package bridging (`2.0.0`), but is not yet signature/visibility/Git-diff aware. | **P0** | Planned for Milestone 2. |
| 4 | **Dead-code false positives** | **Partially implemented** | `intelligence/dead_code.py` includes decorator/entry-point/test/container protections, but lacks optional runtime coverage ingestion and richer uncertainty tiers. | **P0** | Planned for Milestone 2. |
| 5 | **Frontend/backend API coverage** | **Partially implemented** | Confirmed matching works for Python (Flask/FastAPI/Django) + JS/TS (Express/Next.js) `fetch`/`axios`. No OpenAPI/GraphQL/proto/Java/Go/C#/PHP route discovery yet. | **P1** | Planned for Milestone 2. |
| 6 | **Performance & scalability** | **Design limitation** | `docs/PERFORMANCE.md` shows `static-analysis` scaling super-linearly past `10,000` dense Python files (`~41.7s` at `10,020` files). Polyglot benchmark covers `160–480` files (`~65` files/s cold). | **P1** | Planned for Milestone 3. |
| 7 | **Test execution isolation & security** | **Design limitation** | `testing/runner.py` requires explicit authorization and redacts secrets, but runs host `subprocess` without OS sandbox/container isolation. | **P0** | Planned for Milestone 3 (fail-closed isolation design). |
| 8 | **Visualization views** | **Design limitation** | 3D universe + progressive Levels 1–4 + Repository Overview + Architecture Flows + Guided Tour exist (`2.0.0`). Complementary 2D dependency/sequence views do not exist yet. | **P2** | Planned for Milestone 4 (after accuracy work). |
| 9 | **Incremental cache & snapshot consistency** | **Partially implemented** | `storage/cache.py` keys `module_cache` by `(repo_root, rel_path, sha256)` and `CACHE_FORMAT_VERSION = f"{SCHEMA_VERSION}:cache-v2"`, but does not include analyzer/adapter versions, scan config, or pre/post file snapshot verification. | **P0** | Planned for Milestone 3. |
| 10 | **Quantitative accuracy evaluation suite** | **Confirmed gap** | No `tests/evaluation/` harness existed to measure call attribution accuracy, import resolution accuracy, or API match precision from ground truth. | **P0** | **Add `tests/evaluation/` harness in Milestone 1.** |
| 11 | **Data-flow, taint & runtime intelligence** | **Design limitation** | Offline pattern rules (`NV-SEC-001`–`NV-SEC-005`) exist, but no intraprocedural taint engine or optional OpenTelemetry/coverage ingestion exists yet. | **P1 / P2** | Planned for Milestone 4. |

---

## Live Reproduction of P0 Defect #1 (Before Fix)

Input: two functions per file where `process_order` calls `validate_order()` and `save_order()`, and `validate_order` calls `check_inventory()`.

```text
=== Order.java (java) ===
  method processOrder (line 3): calls=['processOrder', 'validateOrder', 'saveOrder', 'checkInventory']
  method validateOrder (line 7): calls=['processOrder', 'validateOrder', 'saveOrder', 'checkInventory']
=== order.go (go) ===
  function ProcessOrder (line 2): calls=['ProcessOrder', 'validateOrder', 'saveOrder', 'checkInventory']
  function validateOrder (line 6): calls=['ProcessOrder', 'validateOrder', 'saveOrder', 'checkInventory']
=== order.rs (rust) ===
  function process_order (line 1): calls=['process_order', 'validate_order', 'save_order', 'check_inventory']
  function validate_order (line 5): calls=['process_order', 'validate_order', 'save_order', 'check_inventory']
=== order.py (python) ===
  function process_order (line 1): calls=['validate_order', 'save_order']       # OK
  function validate_order (line 5): calls=['check_inventory']                     # OK
=== order.js (javascript) ===
  function processOrder (line 1): calls=['validateOrder', 'saveOrder']            # OK
  function validateOrder (line 5): calls=['checkInventory']                       # OK
```

**Root cause:** `polyglot.py` and `polyglot_extended.py` computed `calls = _extract_calls(clean)` once over the entire cleaned file and passed that shared list (plus the declaration signatures themselves) into every `SymbolInfo`.
