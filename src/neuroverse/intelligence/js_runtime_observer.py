"""NEUROVERSE V3 (M13) — JavaScript/TypeScript Runtime Observation Adapter (Node.js).

Uses an already-installed Node.js runtime when present (never installs Node.js).
Emits events compatible with the unified schema ``1.1`` ``RuntimeTraceEvent`` model
while preserving ``language="javascript"`` / ``"typescript"`` provenance.

TypeScript note: Direct Node.js execution of ``.ts`` files depends on the installed
Node.js version's native type-stripping support; otherwise execution is reported honestly
as ``unavailable`` rather than silently installing a transpiler.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class NodeRuntimeCapabilities:
    available: bool
    node_path: str | None
    node_version: str | None
    native_typescript_supported: bool
    reason: str
    limitations: tuple[str, ...] = (
        "Uses an already-installed Node.js runtime only; never installs runtimes or transpilers.",
        "Untrusted JavaScript/TypeScript targets remain blocked unless a verified isolation "
        "provider is explicitly configured.",
        "Source maps for transpiled bundles are not yet resolved automatically.",
    )


def detect_node_runtime(*, timeout_seconds: float = 5.0) -> NodeRuntimeCapabilities:
    """Read-only probe for an existing Node.js runtime without installing or running target code."""
    node_path = shutil.which("node")
    if not node_path:
        return NodeRuntimeCapabilities(
            available=False,
            node_path=None,
            node_version=None,
            native_typescript_supported=False,
            reason="Node.js runtime not found on PATH.",
        )
    try:
        proc = subprocess.run(
            [node_path, "--version"],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return NodeRuntimeCapabilities(
            available=False,
            node_path=node_path,
            node_version=None,
            native_typescript_supported=False,
            reason=f"Node.js version check failed: {type(exc).__name__}",
        )
    if proc.returncode != 0:
        return NodeRuntimeCapabilities(
            available=False,
            node_path=node_path,
            node_version=None,
            native_typescript_supported=False,
            reason=f"Node.js exited with code {proc.returncode}.",
        )
    ver = (proc.stdout or "").strip()
    major = 0
    if ver.startswith("v"):
        head = ver[1:].split(".", 1)[0]
        if head.isdigit():
            major = int(head)
    # Node.js >= 22.6 supports experimental/native type-stripping (default enabled in 23.6+/24+).
    native_ts = major >= 24
    return NodeRuntimeCapabilities(
        available=True,
        node_path=node_path,
        node_version=ver,
        native_typescript_supported=native_ts,
        reason=(f"Node.js {ver} detected (execution remains gated by trusted isolation)."),
    )
