# NEUROVERSE M11 — Progressive Architecture Visualization

## 1. Architecture & 4-Level Progressive Model

Implemented in [progressiveGraph.ts](file:///d:/Coding/NEUROVERSE/frontend/src/utils/progressiveGraph.ts), `computeProgressiveView(graph, options)` projects the full backend `ArchitectureGraph` into four progressive levels without modifying or fabricating any underlying graph data:

| Level | Scope | What Is Shown |
|---|---|---|
| **Level 1 — Universe Overview** | Initial scan / `Overview` / `Reset` | Repository root, top-level directories, root files, frameworks, `Dependencies (N)` group (`__group__:deps`), and `API Routes (N)` group (`__group__:routes`). |
| **Level 2 — Subsystem Exploration** | Expanding or drilling into a directory | Child directories and files/modules of the expanded directory, plus cross-subsystem edges (aggregated to collapsed siblings). |
| **Level 3 — File & Symbol Exploration** | Expanding or drilling into a file/module/class | Classes, functions, methods, and API calls inside their parent module/class, preserving the full breadcrumb path. |
| **Level 4 — Relationship Inspection** | Selecting a file, module, class, function, method, or route | Direct (1-Hop) and optional 2nd-degree (2-Hop) incoming/outgoing connections, highlighted in cyan (outgoing) and purple (incoming). |

---

## 2. Edge Aggregation & Inspection

- Multiple real non-containment edges between collapsed groups or subsystems are aggregated into an `AggregatedEdge` (`id`, `source`, `target`, `count`, `edges`, `kinds`) computed strictly from `graph.edges`.
- Edges with `count > 1` render with scaled line thickness and a clickable midpoint count badge (`15`, `147`, etc.).
- Clicking a badge opens [AggregateEdgeInspector.tsx](file:///d:/Coding/NEUROVERSE/frontend/src/components/AggregateEdgeInspector.tsx), displaying every underlying real `GraphEdge` (`kind`, `source → target`, `source_location`, `resolution_status`) and an **Expand Connected Groups** action.

---

## 3. Interaction Model

- **Expand / Collapse**: Click `__group__:deps` or `__group__:routes` to expand/collapse dependencies and API routes; double-click any `directory`, `module`, `file`, or `class` (or click **Open** in the Inspector) to drill down; click **Overview** or **Reset** to collapse back to Level 1 and clear search/breadcrumbs.
- **Preserved Features**: All 4 visualization modes (`Universe`, `Explorer`, `Diagnostic`, `Timeline`), Search-to-Focus (`Enter` in `"Locate node..."`), `1-Hop` / `2-Hop` focus, `Isolate`, `Trace Impact`, and the Visual Legend remain fully integrated.

---

## 4. Verification Results

### Live Browser Verification (`1440×900`)

1. **`D:\Coding\ChronoKeep` (81 total nodes)**:
   - **Level 1 Overview**: Rendered **8/81 nodes** with aggregated edge badges `15` and `6`.
   - **Aggregated Edge Inspector**: Clicking badge `15` displayed `Aggregated (15)` (`dir:ChronoKeep_Basic → __group__:routes`, `defines_route`) and all 15 underlying route edges.
   - **Expand Connected Groups**: Expanded to **Level 2: Subsystem Exploration (31/81 nodes)**.
   - **Search & Drill-Down**: Locating `app.py` and clicking `Open` expanded to **Level 3 (50/81 nodes)** with breadcrumb `ChronoKeep / app.py`.
2. **`D:\Coding\NEUROVERSE` Self-Scan (981 total nodes)**:
   - **Level 1 Overview**: Rendered **24/981 nodes** (major directories, `API Routes (24)`, `Dependencies (44)`, frameworks) and `8` aggregated edge badges (`147`, `35`, `34`, `27`, `25`, `18`, `18`, `12`).
   - **Errors**: **0 console/page errors** and **0 HTTP `>= 400` errors**.

### Automated Checks

- **Frontend TypeScript + Vite Build** (`npm run build`): `tsc -b && vite build` exited with code `0`.
- **Full Python Test Suite** (`pytest -q`): **361 passed, 4 skipped** (POSIX-only symlink/mkfifo tests on Windows).
