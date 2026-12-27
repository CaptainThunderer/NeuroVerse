"""Fail-closed isolation provider abstraction and env redaction for optional test execution.

A plain host subprocess, temporary directory, or timeout is *not* a security sandbox.
When ``require_isolation=True`` is requested and no enforced isolation provider is available,
execution refuses to proceed rather than falling back to host subprocess execution.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Protocol

from neuroverse.errors import TestExecutionError

_SENSITIVE_ENV_RE = re.compile(
    r"(?:TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|PRIVATE_KEY|CREDENTIAL|"
    r"^AWS_|^OPENAI_|^ANTHROPIC_|^GEMINI_|^AZURE_|^GCP_|^GH_|^GITHUB_)",
    re.IGNORECASE,
)


class IsolationUnavailableError(TestExecutionError):
    """Raised when enforced sandbox isolation is required but unavailable on this host."""


@dataclass(frozen=True, slots=True)
class IsolationCapabilities:
    provider_name: str
    network_isolated: bool = False
    filesystem_restricted: bool = False
    process_limits: bool = False

    @property
    def is_enforced(self) -> bool:
        return self.network_isolated and self.filesystem_restricted


class IsolationProvider(Protocol):
    def capabilities(self) -> IsolationCapabilities: ...


class HostSubprocessProvider:
    """Represents plain host subprocess execution (explicitly *not* isolated)."""

    def capabilities(self) -> IsolationCapabilities:
        return IsolationCapabilities(
            provider_name=f"host-subprocess:{os.name}",
            network_isolated=False,
            filesystem_restricted=False,
            process_limits=False,
        )


# Only explicitly validated, enforced isolation provider identifiers may execute code.
# Empty by default until a real OS sandbox or container backend is verified.
TRUSTED_ISOLATION_PROVIDERS: frozenset[str] = frozenset()


def ensure_enforced_isolation(provider: IsolationProvider | None = None) -> IsolationCapabilities:
    """Verify an isolation provider is *both* trusted and enforcing boundaries; else fail closed.

    A provider cannot grant itself permission merely by declaring
    ``network_isolated=True`` and ``filesystem_restricted=True``.
    """
    active = provider or HostSubprocessProvider()
    caps = active.capabilities()
    if caps.provider_name not in TRUSTED_ISOLATION_PROVIDERS:
        raise IsolationUnavailableError(
            f"Refusing isolated test execution: provider '{caps.provider_name}' is not in "
            "TRUSTED_ISOLATION_PROVIDERS. Capability declarations alone do not prove enforcement; "
            "no silent fallback to host subprocess execution is allowed."
        )
    if not caps.is_enforced:
        raise IsolationUnavailableError(
            f"Refusing isolated test execution: provider '{caps.provider_name}' does not enforce "
            f"required isolation boundaries (network_isolated={caps.network_isolated}, "
            f"filesystem_restricted={caps.filesystem_restricted}). "
            "No silent fallback to host subprocess execution is allowed."
        )
    return caps


def filter_sensitive_env(env: dict[str, str]) -> dict[str, str]:
    """Return a copy of ``env`` with common credential and token variables removed."""
    return {k: v for k, v in env.items() if not _SENSITIVE_ENV_RE.search(k)}
