# NEUROVERSE Documentation Index

Central directory for all user, architecture, security, performance, release, and contributor documentation in NEUROVERSE.

---

## Getting Started

- **[Installation Guide](INSTALLATION.md):** Covers installing `neuroverse` (core), `neuroverse[viz]` (with the bundled 3D dashboard), editable source setups, and offline environments.
- **[Quickstart Guide](QUICKSTART.md):** Walks through scanning a repository with the CLI and Python `Project` API, inspecting findings, and opening the local 3D visualization.
- **[Troubleshooting Guide](TROUBLESHOOTING.md):** Documents solutions for common environment, missing `[viz]` extras, path validation, and browser startup issues.
- **[Project Guardian V1](PROJECT_GUARDIAN.md):** Documents the portable Agent Skill for project context, scope-drift checks, decision continuity, Git governance, and safe adapter installation.

---

## Architecture and Engineering

- **[Architecture Overview](ARCHITECTURE.md):** Explains the read-only pipeline, modular `AnalyzerRegistry`, Python AST and Tree-sitter JS/TS parsing, structural language adapters, static intelligence modules, and evidence-backed graph construction.
- **[Language Support Matrix](LANGUAGE_SUPPORT.md):** Documents exact analysis depths (`full_ast`, `structural`, `manifest_only`, `file_only`) across Python, JS/TS, Go, Rust, Java, C, C++, C#, PHP, Ruby, Kotlin, Swift, Scala, Shell, and SQL, plus the `tree-sitter-language-pack` evaluation and polyglot benchmark baseline.
- **[Accuracy Audit](ACCURACY_AUDIT.md):** Baseline audit and defect reproduction evidence for `2.2.0`.
- **[Evidence & Accuracy Model](ACCURACY_MODEL.md):** Unified `Provenance`, `AnalysisCompleteness`, `Evidence`, and `ResolutionStatus` semantics.
- **[Interface-Aware Impact Analysis](IMPACT_ANALYSIS.md):** Symbol-level change classification and optional read-only Git diff impact.
- **[Test Execution Security](TEST_EXECUTION_SECURITY.md):** Fail-closed isolation contract, credential env filtering, and host limitations for optional test execution.
- **[Isolation Provider Contract](ISOLATION_PROVIDER_CONTRACT.md):** Vendor-neutral trusted provider state machine, capability verification semantics, and strict policy rules.
- **[Repository Snapshot Staging](REPOSITORY_SNAPSHOT_STAGING.md):** Deterministic, bounded, read-only repository snapshot staging and manifest integrity verification.
- **[Data-Flow & Taint Analysis](DATAFLOW_AND_TAINT.md):** Python & JS/TS intraprocedural/interprocedural data-flow, advisory-only taint rules, and ES/CommonJS module resolution.
- **[Runtime Trace Format](RUNTIME_TRACE_FORMAT.md):** Safe JSONL runtime trace ingestion schema, limits, and stale-revision handling.

---

## Security

- **[Security Architecture](SECURITY.md):** Details read-only scanning guarantees, sensitive-file exclusions, credential redaction, symlink/path-traversal resistance, and `127.0.0.1` loopback server authentication.
- **[Security Policy](../SECURITY.md):** Provides supported version scope and responsible vulnerability disclosure instructions.

---

## Performance

- **[Performance & Scaling Guide](PERFORMANCE.md):** Summarizes synthetic and real-world repository benchmarks, incremental SQLite caching (`ScanCache`), memory behavior, and tuning options for large monorepos.

---

## Migration and Releases

- **[Migration Guide (2.0.0 to 2.1.0)](MIGRATION_2_0_TO_2_1.md):** Documents the centralized `LanguageAdapterRegistry`, 9 additional structural language adapters, reconciled polyglot benchmarks, and Schema `1.1` compatibility.
- **[Migration Guide (1.x to 2.0.0)](MIGRATION_1_TO_2.md):** Covers 2.0.0 explainability features, new `/api/intelligence/flows` and `/api/intelligence/path` endpoints, additive models, framework impact bridging, and Schema `1.1` compatibility.
- **[Migration Guide (0.2.0 to 1.0.0)](MIGRATION_0.2_TO_1.0.md):** Explains backward compatibility with Schema `1.1`, additive `Project` API methods (`security_scan()`, `cancel_token`), `ScanConfig` options, and language capability reporting.
- **[Changelog](../CHANGELOG.md):** Records all notable additions, improvements, and fixes across releases using Keep a Changelog formatting.
- **[Release Guide](RELEASE_GUIDE.md):** Documents pre-release quality gates, distribution builds, Trusted Publishing verification, and post-release validation steps.

---

## Community and Governance

- **[Contributing Guide](../CONTRIBUTING.md):** Outlines repository layout, local development setup, `ruff` / `mypy` / `pytest` quality gates, and pull request expectations.
- **[MIT License](../LICENSE):** Full text of the MIT open-source license governing NEUROVERSE.
