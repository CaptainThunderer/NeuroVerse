# Test Execution Security & Isolation Contract

**Status:** Unreleased development on `feat/2.2-accuracy-reliability`.

## Core Rules
1. **Ordinary scanning (`Project.scan()`, `neuroverse scan`, `analyze`, `graph`, `report`, `visualize`) never executes target-repository code.**
2. **Optional test execution (`run_tests()` / `Project.run_tests()`) requires explicit user authorization (`authorized=True`).**
3. **Fail-closed isolation by default (`require_isolation=True`):** If no isolation provider is both listed in `TRUSTED_ISOLATION_PROVIDERS` and enforcing `network_isolated=True` and `filesystem_restricted=True`, execution raises `IsolationUnavailableError` **before** launching any subprocess. Self-declared capability flags alone never authorize execution.
4. **No silent downgrade:** A plain host subprocess (`HostSubprocessProvider`) is explicitly **not** an isolation provider and is never silently substituted when isolation is required.
5. **Defense in depth:** `filter_sensitive_env()` removes common credential/token/API-key/cloud/CI environment variables (`*TOKEN*`, `*SECRET*`, `*PASSWORD*`, `*API_KEY*`, `AWS_*`, `OPENAI_*`, `ANTHROPIC_*`, `GEMINI_*`, `GH_*`, `GITHUB_*`).

## Current Platform Status
- On Windows without a configured container/OS sandbox provider, `HostSubprocessProvider` reports `network_isolated=False`, `filesystem_restricted=False`, `process_limits=False`.
- Calling `run_tests(..., authorized=True)` or `Project.run_tests(authorized=True)` with default arguments **fails closed** on this platform.
