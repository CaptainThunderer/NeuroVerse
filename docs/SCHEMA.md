# JSON formats

Two documents, both with `schema_version` (currently `1.1`) and `generator`:

- **Scan result** (`neuroverse scan -o`): repository, config, files, languages, frameworks, modules (with imports),
  dependencies, graph, health, warnings, stats.
- **Graph document** (`neuroverse graph -o` / `scan --graph-output`): `repository_name`, `scanned_at`, `graph`.
  This is the standalone graph export used by external visualization clients.

Machine-readable schemas: `neuroverse schema scan-result` and `neuroverse schema graph-document`.

## Versioning policy

Same major version and minor <= the reader's minor is accepted; anything else raises `SchemaVersionError`.
Minor bumps are additive; major bumps are breaking.

## Graph

Node ids: `repo`, `dir:<path>`, `file:<path>`, `module:<path>`, `dep:<ecosystem>:<normalized-name>`,
`ext:python:<import-name>`, `framework:<language>:<slug>`. Edge ids: `<kind>:<source>-><target>`.
Node kinds also include `route`. Edge kinds: `contains`, `imports`, `imports_package`, `declares`, `uses`, `defines_route`, `calls_api`. Every edge has >= 1 evidence item.
Node `health` defaults to `unknown` when no runtime evidence or warning findings exist. Lists are sorted, so output is deterministic apart from
`scanned_at` and `stats.duration_seconds`.

Health statuses: `healthy`, `warning`, `failed`, `unknown`, `not_tested`.

## Schema 1.1 additions

`api` (`routes`, `calls`, `matches`, `base_urls`) and `findings` on the scan result. Both default to empty, so 1.0
documents still load. A `Finding` has a stable `id` (hash of kind + file + method + path, never a line number),
`severity` (`info`/`warning`), `confidence`, `node_ids` and at least one `evidence` item. Node `health` is `warning`
only when a warning-level finding names the node; it is never `healthy`.
