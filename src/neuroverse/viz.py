"""Optional browser visualization launcher and bundled asset discovery."""

from __future__ import annotations

import threading
import webbrowser
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path

from neuroverse.errors import ConfigurationError
from neuroverse.scanner.paths import resolve_root


def resolve_static_dir() -> Path | None:
    """Locate built frontend static assets via importlib.resources or source checkout."""
    try:
        pkg_static = files("neuroverse").joinpath("_static")
        if pkg_static.is_dir() and pkg_static.joinpath("index.html").is_file():
            static_path = Path(str(pkg_static))
            if static_path.is_dir():
                return static_path
    except (ImportError, FileNotFoundError, OSError, TypeError):
        pass

    dev_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dev_dist.is_dir() and (dev_dist / "index.html").is_file():
        return dev_dist
    return None


def launch_browser_visualization(
    path: str | Path = ".",
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    open_browser: bool = True,
    allow_network: bool = False,
    allow_broad_root: bool = False,
    on_info: Callable[[str], None] | None = None,
    on_warn: Callable[[str], None] | None = None,
) -> str:
    """Start the local visualization server and open the 3D UI in the default browser."""
    try:
        from neuroverse.server.app import find_ephemeral_port, run_server
        from neuroverse.server.auth import generate_session_token
    except ImportError as exc:
        raise ConfigurationError(
            "Browser visualization requires optional visualization dependencies. "
            'Install them with: pip install "neuroverse[viz]"'
        ) from exc

    root = resolve_root(path, allow_broad_root=allow_broad_root)
    actual_port = port if port > 0 else find_ephemeral_port()
    token = generate_session_token()
    static_dir = resolve_static_dir()

    emit_info = on_info or print
    emit_warn = on_warn or print

    if static_dir is None:
        emit_warn(
            "warning: Frontend web bundle not found; starting API-only server. "
            'Install a packaged release (`pip install "neuroverse[viz]"`) or build '
            "'frontend/dist' (`cd frontend && npm ci && npm run build`) to enable the 3D UI."
        )

    # Use a URL fragment (#token=...) so HTTP requests and Referer headers never carry secrets.
    display_host = "127.0.0.1" if host in {"127.0.0.1", "localhost", "::1"} else host
    url = f"http://{display_host}:{actual_port}/#token={token}"

    emit_info(
        f"Starting NEUROVERSE visualization for {root} on http://{display_host}:{actual_port}/"
    )
    emit_info(f"Session link: {url}")
    if open_browser and static_dir is not None:
        emit_info("Opening default browser... Press Ctrl+C in this terminal to stop.")
        timer = threading.Timer(0.8, lambda: webbrowser.open(url))
        timer.daemon = True
        timer.start()
    else:
        emit_info("Browser auto-open disabled. Open the session link above; press Ctrl+C to stop.")

    try:
        run_server(
            host=host,
            port=actual_port,
            session_token=token,
            initial_repo=str(root),
            static_dir=static_dir,
            print_ready=False,
            allow_network=allow_network,
        )
    except KeyboardInterrupt:
        emit_info("NEUROVERSE visualization server stopped.")

    return url
