# Optional NEUROVERSE Python Intelligence Integration

Project Guardian works **without** the `neuroverse` Python library installed. All Layer A/B/C governance scripts use Python 3.11+ standard library only.

When `neuroverse` (v3.x) **is** installed (`neuroverse --version` or `python -m neuroverse --version`), agents can invoke its **read-only** CLI or Python API to enrich architectural awareness and impact analysis.

## Verified Read-Only CLI Commands (NEUROVERSE 3.0.0)

| Governance Need | Verified Command | Notes |
| :--- | :--- | :--- |
| Check availability & version | `python -m neuroverse --version` | Returns package & schema version |
| Map repository structure | `python -m neuroverse scan <path>` | Read-only walk & summary tables |
| Architecture & issues | `python -m neuroverse analyze <path>` | Cycles, SCCs, dead code, hotspots, boundaries, APIs |
| Change impact of Git diff | `python -m neuroverse diff-impact <path> --json` | Optional `--rev <range>`; read-only |
| Dependency reconciliation | `python -m neuroverse deps <path>` | Manifests vs lockfiles |
| Backend/frontend API routes | `python -m neuroverse routes <path>` | Cross-stack route matching |
| Export evidence graph | `python -m neuroverse graph <path> -o graph.json` | JSON evidence graph |
| Data-flow / interproc / taint | `python -m neuroverse dataflow <path>` / `interproc` / `taint` | Conservative static analysis (advisory sanitizers) |
| Repo health summary | `python -m neuroverse health <path>` | Evidence-based health dimensions |

On Windows, prefer `python -m neuroverse` if `neuroverse.exe` is not on `PATH` or blocked by policy.

## Verified Python API (Optional)

```python
from neuroverse import Project

project = Project(".")
project.scan()
impact = project.impact("path/to/module.py")
chain = project.call_chain("symbol_name", direction="both", max_depth=4)
```

## Boundaries

- **Do not** run `neuroverse test <path> --yes` unless the user explicitly authorizes executing discovered test suites.
- **Do not** depend on `neuroverse.testing.native` or any runtime isolation provider (`TRUSTED_ISOLATION_PROVIDERS` is fail-closed/empty by default and unrelated to Project Guardian governance).
- **Do not** fail or block governance workflows when `neuroverse` is missing; degrade gracefully to Git + stdlib scripts.
- **Do not** modify the released NEUROVERSE V3 core solely to accommodate this skill.
