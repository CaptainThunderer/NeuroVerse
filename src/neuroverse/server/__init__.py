"""Local FastAPI and WebSocket service for NEUROVERSE Desktop and Web UI."""

from neuroverse.server.app import create_app, run_server

__all__ = ["create_app", "run_server"]
