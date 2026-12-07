# Migration Guide: NEUROVERSE 0.2.0 to 1.0.0

NEUROVERSE 1.0.0 preserves full backward compatibility for the `Project` Python API, CLI commands, legacy `Neuroverse` / `Neuron` aliases, and Schema `1.1` JSON documents.

## 1. JSON Schema Compatibility (`1.1`)
- `SCHEMA_VERSION` remains `"1.1"`. All new fields in `ScanResult`, `ModuleInfo`, `LanguageStat`, `Finding`, and `ImpactReport` are additive with defaults, so 0.2.0 documents continue to validate cleanly.

## 2. Python API Additions
- `Project.scan(cancel_token=...)` and `Project.analyze(cancel_token=...)` accept an optional `CancellationToken` (raising `ScanCancelledError`).
- `Project.security_scan()` runs optional offline security-pattern checks (`NV-SEC-001`–`NV-SEC-005`) on demand without altering core `scan()` defaults.
- `ScanConfig` adds optional flags: `incremental_cache`, `cache_dir`, `large_repo_warning_threshold`, `enable_bug_diagnostics`, and `enable_security_scan`.

## 3. Analyzer Extensions
- Custom `Analyzer` subclasses continue to work without modification.
- Analyzers may now declare `version`, `description`, `capabilities`, `languages`, `depends_on`, and `order` as class attributes; `AnalyzerRegistry` validates dependencies and executes in deterministic topological order.

## 4. Multi-Language Capability Reporting
- `LanguageStat.analysis_capability` reports `"full_ast"` (Python, JS/TS), `"structural"` (Java, C, C++, PHP), `"manifest_only"`, or `"file_only"`. Unsupported metrics remain `None` rather than `0`.
