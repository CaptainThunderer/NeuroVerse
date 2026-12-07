"""Structured exceptions raised by NEUROVERSE."""

from __future__ import annotations


class NeuroverseError(Exception):
    """Base class for all errors intentionally raised by NEUROVERSE."""


class InvalidRepositoryPathError(NeuroverseError):
    """The path given for scanning does not exist, is not a directory, or is unsafe."""


class ConfigurationError(NeuroverseError):
    """The scan configuration is invalid (for example an unknown analyzer name)."""


class SchemaVersionError(NeuroverseError):
    """A JSON document uses a schema version this release cannot read."""


class SerializationError(NeuroverseError):
    """A document could not be written, read, or validated."""


class AuthorizationError(NeuroverseError):
    """An operation (such as test execution or file modification) lacked explicit authorization."""


class TestExecutionError(NeuroverseError):
    """Test execution failed to start or timed out."""


class ScanCancelledError(NeuroverseError):
    """A repository scan was cancelled cooperatively via a CancellationToken."""


class GraphIntegrityError(NeuroverseError):
    """The architecture graph violates its structural invariants."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        shown = "; ".join(problems[:5])
        extra = f" (+{len(problems) - 5} more)" if len(problems) > 5 else ""
        super().__init__(f"Graph integrity check failed: {shown}{extra}")
