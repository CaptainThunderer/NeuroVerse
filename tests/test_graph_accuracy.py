"""Phase 4 & 8: Graph accuracy, code relationships, JS/TS AST, and scale tests."""

from __future__ import annotations

import time
from pathlib import Path

from neuroverse import Neuroverse
from neuroverse.graph.builder import validate_graph
from neuroverse.graph.serialization import build_graph_document, dump_graph_document, load_document
from neuroverse.models import EdgeKind, NodeKind, ResolutionStatus

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def test_python_inheritance_calls_references_and_aliases(tmp_path: Path) -> None:
    (tmp_path / "base.py").write_text(
        "class BaseService:\n"
        "    def run(self, x: int) -> int:\n"
        "        return x\n",
        encoding="utf-8",
    )
    (tmp_path / "app.py").write_text(
        "from base import BaseService as BS\n"
        "import importlib\n\n"
        "__all__ = ['ChildService', 'entrypoint']\n\n"
        "class ChildService(BS):\n"
        "    def execute(self, val: int) -> int:\n"
        "        return helper(val)\n\n"
        "def helper(n: int) -> int:\n"
        "    svc = ChildService()\n"
        "    return n + 1\n\n"
        "def entrypoint() -> None:\n"
        "    importlib.import_module('json')\n"
        "    helper(42)\n",
        encoding="utf-8",
    )

    res = Neuroverse(tmp_path).scan()
    graph = res.graph
    assert validate_graph(graph) == []

    node_ids = {n.id for n in graph.nodes}
    assert "class:base.py:BaseService" in node_ids
    assert "method:base.py:BaseService.run" in node_ids
    assert "class:app.py:ChildService" in node_ids
    assert "method:app.py:ChildService.execute" in node_ids
    assert "func:app.py:helper" in node_ids
    assert "func:app.py:entrypoint" in node_ids

    # Inheritance edge (heuristic because BS is an alias for BaseService)
    inherits = [e for e in graph.edges if e.kind is EdgeKind.INHERITS]
    assert any(
        e.source == "class:app.py:ChildService" and e.target == "class:base.py:BaseService"
        for e in inherits
    )

    # Static call edges
    calls = {(e.source, e.target, e.resolution_status) for e in graph.edges if e.kind is EdgeKind.CALLS}
    assert ("method:app.py:ChildService.execute", "func:app.py:helper", ResolutionStatus.CONFIRMED) in calls
    assert ("func:app.py:entrypoint", "func:app.py:helper", ResolutionStatus.CONFIRMED) in calls

    # Class reference edge (helper instantiates ChildService)
    refs = {(e.source, e.target) for e in graph.edges if e.kind is EdgeKind.REFERENCES}
    assert ("func:app.py:helper", "class:app.py:ChildService") in refs

    # Exports and dynamic import captured on ModuleInfo
    app_mod = next(m for m in res.modules if m.path == "app.py")
    assert app_mod.exports == ["ChildService", "entrypoint"]
    assert any(imp.is_dynamic and imp.module == "json" for imp in app_mod.imports)

    # Parameters captured on SymbolInfo
    helper_node = next(n for n in graph.nodes if n.id == "func:app.py:helper")
    assert helper_node.attributes["parameters"] == "n"
    assert helper_node.line == 10


def test_js_ts_imports_inheritance_and_api_call_nodes(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{"name": "web", "dependencies": {"react": "^18.0.0", "axios": "^1.7.0"}}',
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "base.ts").write_text(
        "export class BaseClient {\n  ping() {}\n}\n",
        encoding="utf-8",
    )
    (tmp_path / "src" / "api.ts").write_text(
        "import axios from 'axios';\n"
        "import { BaseClient } from './base';\n\n"
        "export class ApiClient extends BaseClient {\n"
        "  fetchUsers(limit: number) {\n"
        "    return axios.get('/api/users');\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )

    res = Neuroverse(tmp_path).scan()
    graph = res.graph
    assert validate_graph(graph) == []

    node_ids = {n.id for n in graph.nodes}
    assert "class:src/base.ts:BaseClient" in node_ids
    assert "class:src/api.ts:ApiClient" in node_ids
    assert "method:src/api.ts:ApiClient.fetchUsers" in node_ids

    # Relative TS import resolved
    imports = {(e.source, e.target) for e in graph.edges if e.kind is EdgeKind.IMPORTS}
    assert ("file:src/api.ts", "file:src/base.ts") in imports

    # External npm package import linked to declared dependency
    pkg_edges = {(e.source, e.target) for e in graph.edges if e.kind is EdgeKind.IMPORTS_PACKAGE}
    assert ("file:src/api.ts", "dep:npm:axios") in pkg_edges

    # Inheritance across TS files
    inherits = {(e.source, e.target) for e in graph.edges if e.kind is EdgeKind.INHERITS}
    assert ("class:src/api.ts:ApiClient", "class:src/base.ts:BaseClient") in inherits

    # API_CALL node emitted
    api_call_nodes = [n for n in graph.nodes if n.kind is NodeKind.API_CALL]
    assert len(api_call_nodes) == 1
    assert api_call_nodes[0].attributes["path"] == "/api/users"


def test_fullstack_graph_roundtrip_and_resolution_status(tmp_path: Path) -> None:
    res = Neuroverse(EXAMPLES / "api_fullstack").scan()
    doc = build_graph_document(res)
    json_path = tmp_path / "graph.json"
    json_path.write_text(dump_graph_document(doc), encoding="utf-8")

    loaded = load_document(json_path)
    assert len(loaded.graph.nodes) == len(res.graph.nodes)
    assert len(loaded.graph.edges) == len(res.graph.edges)

    api_edges = [e for e in loaded.graph.edges if e.kind is EdgeKind.CALLS_API]
    statuses = {e.resolution_status for e in api_edges}
    assert ResolutionStatus.CONFIRMED in statuses
    assert ResolutionStatus.HEURISTIC in statuses

    call_site_edges = [
        e for e in loaded.graph.edges if e.kind is EdgeKind.REFERENCES and e.source.startswith("api_call:")
    ]
    assert ResolutionStatus.UNRESOLVED in {e.resolution_status for e in call_site_edges}


def test_large_repository_performance_200_modules(tmp_path: Path) -> None:
    pkg = tmp_path / "bigpkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    for i in range(200):
        imp_line = f"from bigpkg.mod_{i - 1} import fn_{i - 1}\n" if i > 0 else ""
        call_line = f"    return fn_{i - 1}(x)\n" if i > 0 else "    return x\n"
        (pkg / f"mod_{i}.py").write_text(
            f"{imp_line}def fn_{i}(x: int) -> int:\n{call_line}",
            encoding="utf-8",
        )

    t0 = time.perf_counter()
    res = Neuroverse(tmp_path).scan()
    elapsed = time.perf_counter() - t0

    assert res.stats.python_modules == 201
    assert len(res.graph.nodes) >= 400
    assert validate_graph(res.graph) == []
    assert elapsed < 10.0  # fast enough for interactive desktop use
