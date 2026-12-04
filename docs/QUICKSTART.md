# Quickstart Guide

This guide walks through a complete real-world NEUROVERSE workflow using the bundled `examples/api_fullstack` sample repository.

## 1. Verify CLI Installation

```powershell
neuroverse version
neuroverse --help
```

## 2. Scan a Repository (Read-Only CLI)

```powershell
neuroverse scan examples/api_fullstack
```

Write structured JSON output and standalone graph JSON:

```powershell
neuroverse scan examples/api_fullstack -o scan.json --graph-output graph.json
```

Inspect backend routes, frontend API calls, and repository health directly:

```powershell
neuroverse routes examples/api_fullstack
neuroverse health examples/api_fullstack
neuroverse diagnose examples/api_fullstack
neuroverse report examples/api_fullstack -o report.md
```

## 3. Start the Local 3D Dashboard (`[server]` extras required)

```powershell
neuroverse launch examples/api_fullstack
```

NEUROVERSE binds to `127.0.0.1` on an ephemeral port, prints the loopback URL, and opens your browser.

Inside the web dashboard:
1. **Explore 3D Architecture**: Double-click directories or group hubs (`Dependencies`, `API Routes`) to drill down, or use **Locate node...** in the top bar.
2. **Inspect Relationships**: Click any node to open the right-hand Inspector with Callers, Callees, Imports, API Connections, Inheritance, and References.
3. **View Source Code**: Click **Source** on any selected node or click a file/line link in findings to jump directly to the exact symbol range and search within the file.
4. **Open Code Intelligence**: Click **Intelligence** in the top bar to inspect **Call Chains**, **Dead Code**, **Circular Deps**, **Complexity**, **Hotspots**, **Boundaries**, and **Change Impact**.
5. **Export Reports**: Click **Report** in the top bar to preview or download the Markdown (`.md`) or JSON (`.json`) diagnostic report.

## 4. Programmatic Python API

```python
from neuroverse import Neuroverse

project = Neuroverse("examples/api_fullstack")
scan = project.scan()

print("Health:", scan.health.status.value)
print("Hotspots:", [(h.path, h.score) for h in scan.static_analysis.hotspots[:5]])

impact = project.impact("flask_app/app.py")
print(impact.summary)

chain = project.call_chain("flask_app/app.py", direction="callees", max_depth=4)
print("Call chain nodes:", len(chain.nodes))

markdown = project.report()
```
