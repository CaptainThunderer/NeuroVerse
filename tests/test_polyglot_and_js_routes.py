"""Tests for Phase 4 multi-language adapters (Java, C, C++, PHP) and Express/Next.js routes."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project
from neuroverse.models.code import ImportResolution


def test_polyglot_java_c_cpp_php_and_capability_reporting(tmp_path: Path) -> None:
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "Base.java").write_text(
        "package pkg;\npublic class Base { public void ping() {} }\n",
        encoding="utf-8",
    )
    (tmp_path / "pkg" / "App.java").write_text(
        "package pkg;\n"
        "import java.util.List;\n"
        "import pkg.Base;\n"
        "public class App extends Base {\n"
        "  public static void main(String[] args) { ping(); }\n"
        "}\n",
        encoding="utf-8",
    )
    (tmp_path / "util.h").write_text("int add(int a, int b);\n", encoding="utf-8")
    (tmp_path / "main.c").write_text(
        '#include <stdio.h>\n#include "util.h"\nint main(void) { return add(1, 2); }\n',
        encoding="utf-8",
    )
    (tmp_path / "engine.cpp").write_text(
        "#include <vector>\n"
        "class Engine : public BaseEngine {\n"
        "  int run(int x) { return x; }\n"
        "};\n",
        encoding="utf-8",
    )
    (tmp_path / "Helper.php").write_text(
        "<?php\nnamespace App;\nclass Helper { public function help() {} }\n",
        encoding="utf-8",
    )
    (tmp_path / "index.php").write_text(
        "<?php\nnamespace App;\nuse App\\Helper;\nclass Index { public function go() { help(); } }\n",
        encoding="utf-8",
    )

    res = Project(tmp_path).scan()
    caps = {s.language: s.analysis_capability for s in res.languages}
    assert caps["java"] == "structural"
    assert caps["c"] == "structural"
    assert caps["cpp"] == "structural"
    assert caps["php"] == "structural"

    by_path = {m.path: m for m in res.modules}
    java_app = by_path["pkg/App.java"]
    assert java_app.is_entry_point is True
    assert any(
        i.resolution is ImportResolution.INTERNAL and i.target_path == "pkg/Base.java"
        for i in java_app.imports
    )
    # Unsupported full-AST complexity metrics must stay None, never 0.
    assert all(s.cyclomatic_complexity is None for s in java_app.symbols)

    c_main = by_path["main.c"]
    assert c_main.is_entry_point is True
    assert any(
        i.resolution is ImportResolution.INTERNAL and i.target_path == "util.h"
        for i in c_main.imports
    )

    php_idx = by_path["index.php"]
    assert php_idx.is_entry_point is True
    assert any(
        i.resolution is ImportResolution.INTERNAL and i.target_path == "Helper.php"
        for i in php_idx.imports
    )


def test_express_and_nextjs_route_discovery(tmp_path: Path) -> None:
    (tmp_path / "server.js").write_text(
        """
const express = require('express');
const app = express();
const usersRouter = express.Router();
usersRouter.get('/:id', getUser);
app.use('/api/users', usersRouter);
app.post('/api/health', healthCheck);
// app.get('/ignored-comment', fake);
""".lstrip(),
        encoding="utf-8",
    )
    (tmp_path / "app" / "api" / "items" / "[id]").mkdir(parents=True)
    (tmp_path / "app" / "api" / "items" / "[id]" / "route.ts").write_text(
        "export async function GET() { return null; }\n"
        "export async function DELETE() { return null; }\n",
        encoding="utf-8",
    )
    (tmp_path / "pages" / "api").mkdir(parents=True)
    (tmp_path / "pages" / "api" / "legacy.ts").write_text(
        "export default function handler(req, res) {}\n",
        encoding="utf-8",
    )

    res = Project(tmp_path).scan()
    routes = res.api.routes
    express_paths = {(r.method, r.normalized_path) for r in routes if r.framework == "express"}
    assert ("GET", "/api/users/{}") in express_paths
    assert ("POST", "/api/health") in express_paths
    assert ("GET", "/ignored-comment") not in express_paths

    next_paths = {(r.method, r.normalized_path) for r in routes if r.framework == "nextjs"}
    assert ("GET", "/api/items/{}") in next_paths
    assert ("DELETE", "/api/items/{}") in next_paths
    assert ("ANY", "/api/legacy") in next_paths
