"""Production readiness tests: security hardening, recovery, and resilience."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from neuroverse import Neuroverse, ScanConfig
from neuroverse.errors import InvalidRepositoryPathError
from neuroverse.graph.serialization import write_text_atomic
from neuroverse.redaction import redact_secrets
from neuroverse.server.app import create_app, run_server
from neuroverse.storage.db import HistoryStore, default_db_path


def test_loopback_host_enforcement_and_non_loopback_origin_blocked(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="non-loopback"):
        run_server(host="0.0.0.0", port=0)

    token = "sec-tok-1"
    app = create_app(session_token=token, initial_repo=str(tmp_path))
    client = TestClient(app)

    # Non-loopback Origin rejected even when token header matches
    r_evil = client.post(
        "/api/scan",
        json={"path": str(tmp_path)},
        headers={"X-Neuroverse-Token": token, "Origin": "https://evil.example"},
    )
    assert r_evil.status_code == 403

    # Loopback browser origins allowed cleanly
    r_local = client.post(
        "/api/scan",
        json={"path": str(tmp_path)},
        headers={"X-Neuroverse-Token": token, "Origin": "http://127.0.0.1:5173"},
    )
    assert r_local.status_code == 200


def test_sensitive_credential_files_excluded_and_secrets_redacted(tmp_path: Path) -> None:
    (tmp_path / "ok.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("PORT=8000\n", encoding="utf-8")
    sensitive_names = [
        ".env",
        "server.key",
        "cert.pem",
        ".git-credentials",
        "secrets.yml",
        "gcp-service-account.json",
        "keystore.jks",
    ]
    for name in sensitive_names:
        (tmp_path / name).write_text("SECRET_KEY=supersecret\n", encoding="utf-8")

    res = Neuroverse(tmp_path).scan()
    by_path = {f.path: f for f in res.files}
    for name in sensitive_names:
        assert by_path[name].sensitive is True
        assert by_path[name].sha256 is None

    assert by_path[".env.example"].sensitive is False

    token = "sec-tok-2"
    app = create_app(session_token=token, initial_repo=str(tmp_path))
    client = TestClient(app)
    hdr = {"X-Neuroverse-Token": token}
    for name in sensitive_names:
        assert client.get("/api/source", params={"path": name}, headers=hdr).status_code == 403
    assert (
        client.get("/api/source", params={"path": ".env.example"}, headers=hdr).status_code == 200
    )

    masked = redact_secrets("Authorization: Bearer abcdef123456 token=xyz123 https://user:pw@host/")
    assert "abcdef123456" not in masked
    assert "xyz123" not in masked
    assert "user:pw" not in masked


def test_corrupted_sqlite_database_recovers_gracefully(tmp_path: Path) -> None:
    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / "mod.py").write_text("def f() -> int:\n    return 1\n", encoding="utf-8")

    db_path = default_db_path(repo)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.write_bytes(b"NOT_A_VALID_SQLITE_DATABASE_HEADER_AT_ALL")

    store = HistoryStore.__new__(HistoryStore)
    store.db_path = db_path
    assert store.list_snapshots() == []
    assert store.get_snapshot("missing") is None

    token = "corrupt-tok"
    app = create_app(session_token=token, initial_repo=str(repo))
    client = TestClient(app)
    hdr = {"X-Neuroverse-Token": token}

    # Scan still succeeds even if SQLite persistence is corrupted on disk
    r_scan = client.post("/api/scan", json={"path": str(repo)}, headers=hdr)
    assert r_scan.status_code == 200
    assert r_scan.json()["result"]["stats"]["files_total"] == 1


def test_partial_oversized_vanished_and_invalid_repo_recovery(tmp_path: Path) -> None:
    repo = tmp_path / "partial"
    repo.mkdir()
    (repo / "good.py").write_text("def ok() -> int:\n    return 42\n", encoding="utf-8")
    (repo / "bad_bytes.py").write_bytes(b"\xff\xfe\x00def broken(")
    (repo / "huge.py").write_text("x = 1\n" * 500, encoding="utf-8")
    vanish = repo / "vanishing.py"
    vanish.write_text("x = 2\n", encoding="utf-8")

    cfg = ScanConfig(max_file_size_bytes=512)

    orig_sha = __import__("neuroverse.scanner.pipeline", fromlist=["sha256_file"]).sha256_file

    def flake_vanish(path: Path) -> str:
        if path.name == "vanishing.py" and path.exists():
            path.unlink()
        return str(orig_sha(path))

    with patch("neuroverse.scanner.pipeline.sha256_file", side_effect=flake_vanish):
        res = Neuroverse(repo, config=cfg).scan()

    codes = {w.code for w in res.warnings}
    assert "file-too-large" in codes
    assert "unreadable-file" in codes
    assert any(m.path == "good.py" for m in res.modules)

    with pytest.raises(InvalidRepositoryPathError):
        Neuroverse(tmp_path / "does_not_exist").scan()


def test_atomic_write_leaves_no_temp_files(tmp_path: Path) -> None:
    target = tmp_path / "out" / "report.md"
    write_text_atomic(target, "# Hello NEUROVERSE\n")
    assert target.read_text(encoding="utf-8") == "# Hello NEUROVERSE\n"
    leftovers = [p for p in target.parent.iterdir() if p.name != "report.md"]
    assert leftovers == []
