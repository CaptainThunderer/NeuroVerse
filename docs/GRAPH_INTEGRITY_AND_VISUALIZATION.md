# NEUROVERSE — Graph Integrity & 3D Visualization Redesign

## 1. Phase 1 Investigation: Isolated-Node Root Cause Analysis (`D:\Coding\ChronoKeep`)

Inspecting `validation_outputs/chronokeep_graph.json` directly established:

- **Total Nodes**: `81`
- **Total Edges**: `100` (`61 contains`, `15 defines_route`, `14 calls`, `4 imports_package`, `3 imports`, `2 declares`, `1 uses`)
- **Zero-Edge Nodes in JSON**: `0` (`connected_components = 1`, containing all `81` nodes)

**Root Cause of Disconnected Blue Nodes in Previous 3D Screenshots**:
1. **`EdgeLines` in `UniverseCanvas.tsx` hid all `contains` edges in Universe Mode** (`if (e.kind !== "contains") return true; return mode === "explorer";`). Because `42` of `81` nodes in ChronoKeep (all 6 directories, all 7 HTML templates, `style.css`, `app.js`, `README.md`, `.gitignore`, `.env.example`, and leaf functions/methods) only have `contains` edges, they rendered with **zero visible edges** in Universe Mode.
2. **`layout.worker.ts` ignored the `contains` hierarchy**, grouping nodes into a single sphere by `path.split("/")[0]` and running spring forces only on non-containment edges.

### Representative Isolated / Leaf-Node Table (`ChronoKeep`)

| Node ID | Name | Type | In | Out | Expected Relationships | Actual Relationships | Root Cause | Legitimate? |
|---|---|---|---|---|---|---|---|---|
| `dir:ChronoKeep_Basic` | `ChronoKeep_Basic` | `directory` | 1 | 9 | `contains` from `repo`, `contains` to children | `contains` (1 in, 9 out) | Hidden by `EdgeLines` in Universe Mode | Yes (containment-only) |
| `file:ChronoKeep_Basic/templates/dashboard.html` | `dashboard.html` | `file` | 1 | 0 | `contains` from `dir:ChronoKeep_Basic/templates` | `contains` (1 in, 0 out) | Hidden by `EdgeLines` in Universe Mode | Yes (HTML template) |
| `file:ChronoKeep_Basic/static/css/style.css` | `style.css` | `file` | 1 | 0 | `contains` from `dir:ChronoKeep_Basic/static/css` | `contains` (1 in, 0 out) | Hidden by `EdgeLines` in Universe Mode | Yes (CSS asset) |
| `file:README.md` | `README.md` | `file` | 1 | 0 | `contains` from `repo` | `contains` (1 in, 0 out) | Hidden by `EdgeLines` in Universe Mode | Yes (docs file) |
| `file:.gitignore` | `.gitignore` | `file` | 1 | 0 | `contains` from `repo` | `contains` (1 in, 0 out) | Hidden by `EdgeLines` in Universe Mode | Yes (config file) |
| `class:ChronoKeep_Basic/tests/test_expiry.py:TestAppRoutesAndSecurity` | `TestAppRoutesAndSecurity` | `class` | 1 | 7 | `contains` from module, `contains` to 7 methods | `contains` (1 in, 7 out) | Inherits stdlib `unittest.TestCase` (no internal base) | Yes |

---

## 2. Hierarchy-Aware 3D Layout & Visual Relationship System

### Layout Redesign ([layout.worker.ts](file:///d:/Coding/NEUROVERSE/frontend/src/workers/layout.worker.ts))
- **Repository (`repo`)** placed at origin `(0, 0, 0)`.
- **Recursive `contains` Tree**: Top-level directories occupy distinct angular sectors around `repo`; subdirectories fan radially outward within their parent's sector; files/modules cluster tightly around their parent directory.
- **Architectural Regions**: Frameworks sit in an upper crown arc (`y = 11`); dependencies & external packages sit in a lower foundation ring (`y = -12`); API routes radiate outward from their defining backend module (`defines_route`); classes/functions/methods orbit their parent module/class.
- **Deterministic**: Sorted traversal ensures identical spatial coordinates across scans and mode switches.

### Visual Language & UX ([UniverseCanvas.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/UniverseCanvas.tsx), [LegendPanel.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/LegendPanel.tsx), [InspectorPanel.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/InspectorPanel.tsx))
- **Visible Containment Edges**: `contains` edges are rendered in all 4 modes so no node appears falsely disconnected.
- **Distinct Shapes & Edge Styles**: `Icosahedron` (Repository), `Octahedron` (Directory, Route, API Call), `Dodecahedron` (Class), `Cube` (Dependency / External Package), `Sphere` (Module, File, Function, Method); solid vs dashed lines for `imports_package`, `depends_on`, and `heuristic` edges; plus an interactive **Visual Legend**.
- **Focus Mode (1-Hop & 2-Hop)**: Selecting a node highlights outgoing (cyan) and incoming (purple) relationships, dims unrelated nodes, and supports toggling **1-Hop / 2-Hop** and **Isolate**.
- **Search-to-Focus & Breadcrumbs**: Pressing `Enter` in `"Locate node..."` selects the matching node, flies the camera to it, and opens its Inspector; **Open** drills down along `Repository → Directory → File/Module → Class`.
- **Structural Leaf Indicator**: Containment-only leaf nodes display a clear `"Structural leaf node"` badge in the Inspector rather than appearing broken.

---

## 3. Verification Results

- **Python Test Suite** (`pytest -q`, including [test_graph_integrity_audit.py](file:///d:/Coding/NEUROVERSE/tests/test_graph_integrity_audit.py)): **361 passed, 4 skipped** in `9.80s`.
- **Frontend TypeScript + Vite Build** (`npm run build`): `tsc -b && vite build` exited with code `0` (`5.95s`).
- **Live Browser Verification (`D:\Coding\ChronoKeep` @ `1440x900`)**:
  - Verified `81 nodes • 100 edges`, Visual Legend open/close, Search-to-Focus (`app.py` -> `Findings (1)`, `Symbols (14)`, `Outgoing (33)`, `Incoming (2)`), `1-Hop` -> `2-Hop` toggle, `Open` breadcrumb drill-down (`ChronoKeep / app.py`), all 4 modes (`Universe`, `Explorer`, `Diagnostic`, `Timeline`), `Reset`, and **0 console/page/HTTP errors**.
