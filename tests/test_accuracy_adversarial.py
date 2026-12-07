"""Adversarial accuracy fixtures (positive, negative, edge-case) for 1.0.0."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project, ScanConfig
from neuroverse.models.code import ImportResolution
from neuroverse.models.findings import FindingKind


def test_adversarial_python_dynamic_and_di_patterns(tmp_path: Path) -> None:
    (tmp_path / "adv.py").write_text(
        """
# Comments and strings must NOT trigger dynamic relationship edges:
DOC = "importlib.import_module(x); globals(); setattr(mod, 'a', 1)"

import importlib

def get_db():
    return object()

def route_fn(db=Depends(get_db)):
    return db

def static_dyn():
    return importlib.import_module("json")

def runtime_dyn(mod_name):
    return importlib.import_module(mod_name)

def register_handler(cb):
    return cb

register_handler(static_dyn)
""".lstrip(),
        encoding="utf-8",
    )

    res = Project(tmp_path).scan()
    mod = next(m for m in res.modules if m.path == "adv.py")
    rels = mod.dynamic_relationships

    # Confirmed DI pattern
    di = [r for r in rels if r.kind == "di-pattern"]
    assert len(di) == 1 and di[0].resolution_status == "confirmed" and di[0].target == "get_db"

    # Heuristic static string dynamic-import vs unresolved runtime dynamic-import
    dyns = {r.resolution_status: r for r in rels if r.kind == "dynamic-import"}
    assert "heuristic" in dyns and dyns["heuristic"].target == "json"
    assert "unresolved" in dyns and "runtime" in dyns["unresolved"].reason.lower()

    # Callback registration
    cbs = [r for r in rels if r.kind == "callback-registration"]
    assert any(c.target == "static_dyn" for c in cbs)

    # String/comment reflection must NOT appear
    assert not any(r.kind == "reflection" for r in rels)
    assert not any(r.kind == "monkey-patch" for r in rels)


def test_adversarial_polyglot_ignores_comments_and_strings(tmp_path: Path) -> None:
    (tmp_path / "real.h").write_text("int ok(void);\n", encoding="utf-8")
    (tmp_path / "main.c").write_text(
        """
// #include "fake_comment.h"
/* #include "fake_block.h" */
#include "real.h"
#include "missing.h"
const char *s = "#include <fake_str.h>";
int main(void) { return ok(); }
""".lstrip(),
        encoding="utf-8",
    )
    (tmp_path / "Real.java").write_text("package p;\npublic class Real {}\n", encoding="utf-8")
    (tmp_path / "App.java").write_text(
        """
package p;
// import fake.Commented;
import java.util.Map;
import p.Real;
public class App extends Real {
  String s = "import fake.InString;";
  public static void main(String[] a) {}
}
""".lstrip(),
        encoding="utf-8",
    )
    (tmp_path / "real.php").write_text("<?php\nfunction ok() {}\n", encoding="utf-8")
    (tmp_path / "idx.php").write_text(
        """
<?php
// require_once 'fake_comment.php';
/* use Fake\\Comment; */
require_once 'real.php';
require_once 'missing.php';
""".lstrip(),
        encoding="utf-8",
    )

    res = Project(tmp_path).scan()
    by_path = {m.path: m for m in res.modules}

    c_mods = {i.module: i.resolution for i in by_path["main.c"].imports}
    assert c_mods == {"real.h": ImportResolution.INTERNAL, "missing.h": ImportResolution.UNRESOLVED}

    java_mods = {i.module: i.resolution for i in by_path["App.java"].imports}
    assert java_mods == {"java.util.Map": ImportResolution.STDLIB, "p.Real": ImportResolution.INTERNAL}

    php_mods = {i.module: i.resolution for i in by_path["idx.php"].imports}
    assert php_mods == {"real.php": ImportResolution.INTERNAL, "missing.php": ImportResolution.UNRESOLVED}


def test_adversarial_js_routes_and_diagnostics_negatives(tmp_path: Path) -> None:
    # Frontend axios client must NOT produce Express routes
    (tmp_path / "client.ts").write_text(
        "import axios from 'axios';\nconst api = axios.create({ baseURL: '/api' });\n"
        "export const createOrder = (d: unknown) => api.post('/orders', d);\n",
        encoding="utf-8",
    )
    # Helper inside app/api that is NOT route.ts must NOT produce Next.js route
    (tmp_path / "app" / "(auth)" / "api" / "v1" / "[...slug]").mkdir(parents=True)
    (tmp_path / "app" / "(auth)" / "api" / "v1" / "helper.ts").write_text(
        "export async function GET() { return null; }\n",
        encoding="utf-8",
    )
    (tmp_path / "app" / "(auth)" / "api" / "v1" / "[...slug]" / "route.ts").write_text(
        "export async function POST() { return null; }\n",
        encoding="utf-8",
    )
    # Safe Python code must NOT trigger NV-BUG-* or NV-SEC-* false positives
    (tmp_path / "safe.py").write_text(
        """
import hashlib
import subprocess
import yaml

def safe_fn(x=None):
    if x is None or x is True:
        return hashlib.md5(b"cache-key", usedforsecurity=False).hexdigest()
    with open("data.txt") as fh:
        data = yaml.load(fh.read(), Loader=yaml.SafeLoader)
    subprocess.run(["echo", "ok"], shell=False)
    return data
""".lstrip(),
        encoding="utf-8",
    )

    proj = Project(tmp_path, ScanConfig(enable_security_scan=True))
    res = proj.scan()
    assert [(r.framework, r.method, r.normalized_path) for r in res.api.routes] == [
        ("nextjs", "POST", "/api/v1/{}")
    ]
    assert not any(
        f.kind in (FindingKind.BUG_PATTERN, FindingKind.SECURITY_PATTERN)
        and any(e.path == "safe.py" for e in f.evidence)
        for f in res.findings
    )
