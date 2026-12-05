# Extension points

## Add an analyzer (e.g. M2 route discovery)

```python
class RouteAnalyzer(Analyzer):
    name = "routes"
    def analyze(self, context: AnalyzerContext) -> AnalyzerResult: ...
```
Register in `analyzers/registry.py::default_registry`. Analyzers get read-only `FileInfo`s, must use
`scanner.paths.read_bytes_safe` for IO, must not execute code, and report per-file failures as warnings.
`AnalyzerResult` currently carries modules, dependencies and warnings; add new fact lists there (and to the
result model + graph builder) in a minor schema bump, with evidence on every new edge.

## Add node/edge kinds
Extend `NodeKind`/`EdgeKind`, emit them in `graph/builder.py` with `Evidence`, bump the minor `SCHEMA_VERSION`.

## Health
`health/summary.py` holds the aggregation rule. Later milestones replace `not_tested` dimensions with evidence-backed
statuses; never relax "unknown is not healthy".

## Additional Modules
CLI commands (`visualize` / `launch` / `analyze` / `diagnose` / `report` / `test`), SQLite snapshot storage (`storage/db.py`), and the optional FastAPI/WebSocket visualization backend + React/Three.js frontend (`server/`, `frontend/`).
