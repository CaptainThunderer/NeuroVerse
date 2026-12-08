# Quickstart Guide

This guide walks through a complete NEUROVERSE workflow using `examples/api_fullstack`.

## 1. Verify CLI Installation

Note that the version command is `version` (not `--version`). If `neuroverse` is not on your `PATH`, replace `neuroverse` with `python -m neuroverse` in any command below:

```powershell
neuroverse version
neuroverse --help
# or:
python -m neuroverse version
```

## 2. Scan and Analyze a Repository (Read-Only CLI)

Always run NEUROVERSE from inside a specific project folder (never your home directory or drive root):

```powershell
cd "path\to\your\project"
neuroverse scan .
neuroverse analyze .
```

Or run against the bundled example:

```powershell
neuroverse scan examples/api_fullstack
neuroverse analyze examples/api_fullstack
```

Write structured JSON output, standalone graph JSON, or a Markdown diagnostic report:

```powershell
neuroverse scan examples/api_fullstack -o scan.json --graph-output graph.json
neuroverse routes examples/api_fullstack
neuroverse health examples/api_fullstack
neuroverse report examples/api_fullstack -o report.md
```

## 3. Launch Interactive Browser Visualization (`[viz]` extras required)

```powershell
neuroverse visualize examples/api_fullstack
```

NEUROVERSE binds exclusively to `127.0.0.1` on an ephemeral port, prints the session link (`#token=...`), and opens your default browser.

Inside the browser UI:
1. **Explore the 3D Universe**: Double-click directories or group hubs (`Dependencies`, `API Routes`) to drill down, or use **Locate node...** in the top bar.
2. **Inspect Relationships**: Click any node to open the right-hand Inspector with Callers, Callees, Imports, API Connections, Inheritance, and References.
3. **View Source Code**: Click **Source** on any selected node or click a file/line link in findings to inspect exact symbol ranges and search within the file.
4. **Open Code Intelligence**: Click **Intelligence** in the top bar to inspect **Call Chains**, **Dead Code**, **Circular Deps**, **Complexity**, **Hotspots**, **Boundaries**, and **Change Impact**.
5. **Export Reports**: Click **Report** in the top bar to preview or download the Markdown (`.md`) or JSON (`.json`) diagnostic report.

## 4. Programmatic Python API

```python
from neuroverse import Project

project = Project("examples/api_fullstack")
result = project.scan()
graph = project.graph

print("Health:", result.health.status.value)
print("Graph:", len(graph.nodes), "nodes,", len(graph.edges), "edges")
print("Hotspots:", [(h.path, h.score) for h in result.static_analysis.hotspots[:5]])

impact = project.impact("flask_service/app.py")
print(impact.summary)

chain = project.call_chain("flask_service/app.py", direction="callees", max_depth=4)
print("Call chain nodes:", len(chain.nodes))

markdown = project.report()

# Open local browser UI (requires pip install "neuroverse[viz]")
# project.visualize()
```
