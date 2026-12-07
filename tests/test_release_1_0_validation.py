"""Phase 7 integration tests: read-only guarantees, schema 1.1 compatibility, and examples."""

from __future__ import annotations

import hashlib
from pathlib import Path

from neuroverse import GraphDocument, Project, ScanConfig
from neuroverse.graph.serialization import (
    build_graph_document,
    dump_graph_document,
    dump_scan_result,
    load_graph_document,
    load_scan_result,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _snapshot_tree(root: Path) -> dict[str, tuple[str, int]]:
    snap: dict[str, tuple[str, int]] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            snap[p.relative_to(root).as_posix()] = (digest, p.stat().st_mtime_ns)
    return snap


def test_scan_and_security_scan_are_strictly_read_only(tmp_path: Path) -> None:
    repo = tmp_path / "ro_repo"
    repo.mkdir()
    (repo / "app.py").write_text("import os\ndef f(x=[]):\n    return x\n", encoding="utf-8")
    (repo / ".env").write_text("API_KEY=secret_value_12345\n", encoding="utf-8")

    before = _snapshot_tree(repo)
    proj = Project(repo, ScanConfig(enable_security_scan=True))
    proj.scan()
    proj.security_scan()
    after = _snapshot_tree(repo)

    assert before == after
    assert not (repo / ".neuroverse").exists()


def test_bundled_examples_scan_cleanly() -> None:
    examples_dir = REPO_ROOT / "examples"
    for name in ("api_fullstack", "flask_react_app", "problem_repo", "src_layout_package"):
        ex = examples_dir / name
        res = Project(ex).scan()
        assert len(res.files) > 0
        assert len(res.graph.nodes) > 0


def test_schema_1_1_graph_round_trip(tmp_path: Path) -> None:
    res = Project(REPO_ROOT / "examples" / "src_layout_package").scan()
    doc = build_graph_document(res)
    graph_json = dump_graph_document(doc)
    loaded = load_graph_document(graph_json)
    assert isinstance(loaded, GraphDocument)
    assert loaded.schema_version == "1.1"
    assert len(loaded.graph.nodes) == len(res.graph.nodes)

    scan_json = dump_scan_result(res)
    loaded_scan = load_scan_result(scan_json)
    assert loaded_scan.schema_version == "1.1"
    assert len(loaded_scan.files) == len(res.files)
