# Migration Guide: NEUROVERSE 1.x to 2.0.0

NEUROVERSE **2.0.0** keeps **JSON Schema `1.1`**, the existing `Project` Python API, and all CLI commands backward-compatible while introducing explainability-first visualization, architecture flows, component path finding, and a guided repository tour.

---

## Upgrade Commands

```powershell
# Core library & CLI (Python 3.11+)
python -m pip install --upgrade neuroverse

# With interactive 3D visualization
python -m pip install --upgrade "neuroverse[viz]"
```

On Windows, prefer `python -m pip` and `python -m neuroverse` if Application Control policies block `pip.exe` or your user `Scripts` directory is not on `PATH`.

---

## What Changed in 2.0.0

### 1. Visualization & Explainability
- **Automatic initial scan:** `neuroverse visualize <path>` now automatically scans the target repository when the browser connects (connecting the progress WebSocket before starting the scan and restoring from `/api/scan/latest` on refresh).
- **Explainable aggregated edges:** Bare numeric edge bubbles are replaced by typed labels (e.g., `26 pkg imports`, `7 refs • 6 API calls`) with hover explanations and an expandable `AggregateEdgeInspector` (`Explore all N relationships`).
- **Progressive level guide:** `Overview — X of Y components shown` replaces `Level 1: Universe Overview (X/Y nodes)` with an interactive Levels 1–4 guide.
- **Repository Overview & Intelligent Inspector:** Added `RepositoryOverviewPanel` and node-kind-aware `InspectorPanel` sections with subtree-aggregated directory dependencies, dependents, internal links, and evidence-backed test associations.
- **Guided Repository Tour:** Added deterministic `GuidedTourPanel` (`Start Guided Tour` / `Tour` button) with 3D highlighting, keyboard navigation, and links to Inspector and Path Finder.
- **Centralized Glossary:** Added searchable `Understanding NEUROVERSE` modal and inline `?` tooltips covering 23 core concepts.

### 2. New Authenticated API Endpoints (Additive)
- `GET /api/intelligence/flows?max_flows=25` — discovers static architectural flows across frontend API calls, backend routes, handlers, and entry points.
- `POST /api/intelligence/path` — finds bounded cycle-free simple paths (`directed`, `reverse`, `both`) between two validated node IDs.
- `/api/health` adds the additive `"scanning": bool` field.

### 3. Additive Pydantic Models
Added in `src/neuroverse/models/intelligence.py`:
- `FlowStep`, `ArchitectureFlow`, `ArchitectureFlowReport`
- `PathStep`, `ComponentPath`, `PathFinderReport`

### 4. Impact Intelligence Fix
`analyze_impact()` (`src/neuroverse/intelligence/impact.py`) now bridges `framework:<lang>:<slug>` nodes to matching `dependency` / `external_package` and `route` nodes when evidence-backed links exist, without adding `USES` edges globally or double-counting dependents.

---

## Compatibility Notes
- **Schema version:** Unchanged at **`1.1`**. Existing 1.x scan JSON exports remain valid.
- **Python API & CLI:** No breaking removals (`Project`, `Neuroverse`, `Neuron`, and all CLI subcommands remain compatible).
- **Static-only guarantees:** Flows, paths, responsibilities, and tour steps are derived strictly from static source evidence with zero target-code execution.

---

## Preview: Unreleased 2.1.0 Development
On `main` after the `v2.0.0` tag, development adds the centralized `LanguageAdapterRegistry` and 9 additional structural language adapters (**Go, Rust, C#, Ruby, Kotlin, Swift, Scala, Shell, SQL**). See [Language Support Matrix](LANGUAGE_SUPPORT.md) for exact capability levels.
