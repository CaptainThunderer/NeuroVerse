"""Redaction of credentials from strings that may end up in reports.

NEUROVERSE never intentionally stores file contents, but values taken from
manifests (version specifiers, URLs) and error messages can contain secrets,
so every such string passes through :func:`redact_secrets` first.
"""

from __future__ import annotations

import re

_URL_USERINFO = re.compile(r"(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*://)[^/\s@]+@")
_KEY_VALUE = re.compile(
    r"(?i)\b(?P<key>[\w.-]*(?:api[_-]?key|token|secret|password|passwd)[\w.-]*)"
    r"(?P<sep>\s*[=:]\s*)(?P<value>[^\s,;]+)"
)

REDACTED = "***"


def redact_secrets(text: str) -> str:
    """Return ``text`` with URL credentials and ``key=value`` secrets masked."""
    text = _URL_USERINFO.sub(lambda m: f"{m.group('scheme')}{REDACTED}@", text)
    return _KEY_VALUE.sub(lambda m: f"{m.group('key')}{m.group('sep')}{REDACTED}", text)
