"""Phase 8: Tests for M13 secure source retrieval, symbol line ranges, and impact explorer."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse import Neuroverse
from neuroverse.server.app import create_app


def test_source_retrieval_security_limits_binary_and_missing(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    py_file = tmp_path / "src" / "mod.py"
    py_file.write_text("def greet(name: str) -> str:\n    return f'hi {name}'\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=12345\n", encoding="utf-8")
    (tmp_path / "bin.dat").write_bytes(b"\x00\x01\x02\x03binary")
    (tmp_path / "large.txt").write_text("x\n" * 5000, encoding="utf-8")

    token = "m13-sec-token"
    app = create_app(session_token=token, initial_repo=str(tmp_path))
    client = TestClient(app)
    headers = {"X-Neuroverse-Token": token}

    # Unauthenticated blocked
    assert client.get("/api/source", params={"path": "src/mod.py"}).status_code == 401

    # Valid source retrieval
    r_ok = client.get("/api/source", params={"path": "src/mod.py"}, headers=headers)
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["path"] == "src/mod.py"
    assert body["language"] == "python"
    assert body["total_lines"] == 2
    assert body["truncated"] is False
    assert body["is_binary"] is False
    assert "def greet" in body["content"]

    # Path traversal blocked
    for bad in ("../outside.txt", "src/../../outside.txt", "/etc/passwd", "C:\\Windows\\win.ini"):
        r_bad = client.get("/api/source", params={"path": bad}, headers=headers)
        assert r_bad.status_code == 403

    # Sensitive file blocked
    assert client.get("/api/source", params={"path": ".env"}, headers=headers).status_code == 403

    # Missing/deleted file returns 404
    assert client.get("/api/source", params={"path": "src/missing.py"}, headers=headers).status_code == 404

    # Binary file handled safely
    r_bin = client.get("/api/source", params={"path": "bin.dat"}, headers=headers)
    assert r_bin.status_code == 200
    assert r_bin.json()["is_binary"] is True
    assert r_bin.json()["content"] == ""

    # Large file truncation
    r_big = client.get("/api/source", params={"path": "large.txt", "max_bytes": 1024}, headers=headers)
    assert r_big.status_code == 200
    assert r_big.json()["truncated"] is True


def test_symbol_end_lines_and_enriched_impact_report(tmp_path: Path) -> None:
    (tmp_path / "core.py").write_text(
        "class Base:\n"
        "    def ping(self) -> int:\n"
        "        return 1\n\n"
        "def helper(x: int) -> int:\n"
        "    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "service.py").write_text(
        "from core import Base, helper\n\n"
        "class Child(Base):\n"
        "    def run(self) -> int:\n"
        "        return helper(5)\n",
        encoding="utf-8",
    )

    proj = Neuroverse(tmp_path)
    res = proj.scan()
    node_map = {n.id: n for n in res.graph.nodes}

    helper_node = node_map["func:core.py:helper"]
    assert helper_node.line == 5
    assert helper_node.attributes["end_line"] == 6

    impact = proj.impact("func:core.py:helper")
    assert "method:service.py:Child.run" in impact.callers
    assert "service.py" in impact.affected_files
    assert impact.confirmed_count >= 1

    base_impact = proj.impact("class:core.py:Base")
    assert "class:service.py:Child" in base_impact.inheritance


def test_chronokeep_routes_and_calls_have_source_locations() -> None:
    ck = Path(r"D:\Coding\ChronoKeep")
    if not ck.is_dir():
        return
    proj = Neuroverse(ck)
    res = proj.scan()
    routes = [n for n in res.graph.nodes if n.kind.value == "route"]
    assert len(routes) == 15
    assert all(r.line is not None and r.path == "ChronoKeep_Basic/app.py" for r in routes)

    impact = proj.impact("func:ChronoKeep_Basic/db.py:get_db")
    assert len(impact.callers) >= 7
    assert "ChronoKeep_Basic/app.py" in impact.affected_files
