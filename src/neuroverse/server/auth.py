"""Per-session token authentication and WebSocket origin validation."""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Awaitable, Callable
from urllib.parse import urlparse

from fastapi import Header, HTTPException, Query, WebSocket, status

_ALLOWED_TAURI_ORIGINS = frozenset(
    {
        "tauri://localhost",
        "http://tauri.localhost",
        "https://tauri.localhost",
    }
)


def generate_session_token() -> str:
    """Generate a cryptographically random per-session token."""
    return secrets.token_urlsafe(32)


def verify_token_value(provided: str | None, expected: str) -> bool:
    if not provided:
        return False
    return hmac.compare_digest(provided, expected)


def is_allowed_origin(origin: str | None) -> bool:
    """Validate that an HTTP/WebSocket Origin is localhost or optional desktop shell."""
    if not origin:
        return True
    if origin in _ALLOWED_TAURI_ORIGINS:
        return True
    parsed = urlparse(origin)
    return parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost")


def make_token_dependency(expected_token: str) -> Callable[..., Awaitable[None]]:
    async def require_token(
        origin: str | None = Header(default=None),
        x_neuroverse_token: str | None = Header(default=None),
        authorization: str | None = Header(default=None),
        token: str | None = Query(default=None),
    ) -> None:
        if not is_allowed_origin(origin):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request from non-loopback origin is forbidden.",
            )
        candidate = x_neuroverse_token or token
        if not candidate and authorization and authorization.lower().startswith("bearer "):
            candidate = authorization[7:].strip()
        if not verify_token_value(candidate, expected_token):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing NEUROVERSE session token.",
            )

    return require_token


def validate_websocket(websocket: WebSocket, expected_token: str) -> bool:
    origin = websocket.headers.get("origin")
    if not is_allowed_origin(origin):
        return False
    token = websocket.query_params.get("token") or websocket.headers.get("x-neuroverse-token")
    return verify_token_value(token, expected_token)
