"""Regression tests for Windows onboarding, CLI module mode, and viz bundle reliability."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from neuroverse.errors import InvalidRepositoryPathError
from neuroverse.scanner.paths import resolve_root
from neuroverse.server.app import create_app
from neuroverse.viz import resolve_static_dir


def test_resolve_static_dir_serves_production_assets(tmp_path: Path) -> None:
    static_dir = resolve_static_dir()
    if static_dir is None:
        # Clean CI Python-only checkouts do not run the frontend build; synthesize a
        # production-shaped bundle to still verify static routing and MIME headers.
        static_dir = tmp_path / "static"
        assets_dir = static_dir / "assets"
        assets_dir.mkdir(parents=True)
        (assets_dir / "index-ci.js").write_text("console.log('neuroverse');\n", encoding="utf-8")
        (assets_dir / "index-ci.css").write_text("body { background: #030712; }\n", encoding="utf-8")
        (static_dir / "index.html").write_text(
            '<!doctype html><html><head><link rel="stylesheet" href="/assets/index-ci.css"></head>'
            '<body><div id="root"></div><script type="module" src="/assets/index-ci.js"></script></body></html>\n',
            encoding="utf-8",
        )
    assert (static_dir / "index.html").is_file()
    html = (static_dir / "index.html").read_text(encoding="utf-8")
    assert "/src/main.tsx" not in html
    js_refs = re.findall(r'src="(/assets/[^"]+\.js)"', html)
    css_refs = re.findall(r'href="(/assets/[^"]+\.css)"', html)
    assert js_refs and css_refs

    app = create_app(session_token="test-tok", static_dir=static_dir)
    client = TestClient(app)

    root_resp = client.get("/")
    assert root_resp.status_code == 200
    assert "text/html" in root_resp.headers["content-type"]

    js_resp = client.get(js_refs[0])
    assert js_resp.status_code == 200
    assert "javascript" in js_resp.headers["content-type"].lower()

    css_resp = client.get(css_refs[0])
    assert css_resp.status_code == 200
    assert "text/css" in css_resp.headers["content-type"].lower()


def test_missing_frontend_bundle_returns_actionable_html() -> None:
    app = create_app(session_token="test-tok", static_dir=None)
    client = TestClient(app)
    resp = client.get("/")
    assert resp.status_code == 503
    assert "text/html" in resp.headers["content-type"]
    assert "neuroverse[viz]" in resp.text


def test_health_and_websocket_authentication() -> None:
    app = create_app(session_token="secret-tok", static_dir=None)
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    assert client.get("/api/history").status_code == 401
    ok_hist = client.get("/api/history", headers={"X-Neuroverse-Token": "secret-tok"})
    assert ok_hist.status_code == 200

    with client.websocket_connect("/ws?token=secret-tok") as ws:
        msg = ws.receive_json()
        assert msg["event"] == "connected"


def test_home_directory_refusal_provides_beginner_guidance() -> None:
    home = Path.home().resolve()
    if home == Path(home.anchor):
        pytest.skip("no usable home directory")
    with pytest.raises(InvalidRepositoryPathError) as exc_info:
        resolve_root(home)
    msg = str(exc_info.value)
    assert "home directory" in msg
    assert "neuroverse scan ." in msg
    assert "--allow-broad-root" in msg


def test_python_module_cli_invocation() -> None:
    ver = subprocess.run(
        [sys.executable, "-m", "neuroverse", "version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "neuroverse" in ver.stdout
    hlp = subprocess.run(
        [sys.executable, "-m", "neuroverse", "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "visualize" in hlp.stdout
