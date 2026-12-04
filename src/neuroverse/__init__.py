"""NEUROVERSE: repository intelligence engine (provisional name).

Public API::

    from neuroverse import Neuron

    result = Neuron("./my-project").scan()
    print(result.health.status)   # "unknown" in M1: no health evidence is collected yet
"""

from __future__ import annotations

import logging

from neuroverse._version import SCHEMA_VERSION, __version__
from neuroverse.config import ScanConfig
from neuroverse.errors import (
    AuthorizationError,
    ConfigurationError,
    GraphIntegrityError,
    InvalidRepositoryPathError,
    NeuroverseError,
    SchemaVersionError,
    SerializationError,
    TestExecutionError,
)
from neuroverse.models import (
    ArchitectureGraph,
    GraphDocument,
    HealthStatus,
    ScanResult,
)
from neuroverse.project import Neuron, Neuroverse
from neuroverse.scanner.pipeline import scan_repository

logging.getLogger("neuroverse").addHandler(logging.NullHandler())

__all__ = [
    "SCHEMA_VERSION",
    "ArchitectureGraph",
    "AuthorizationError",
    "ConfigurationError",
    "GraphDocument",
    "GraphIntegrityError",
    "HealthStatus",
    "InvalidRepositoryPathError",
    "Neuron",
    "Neuroverse",
    "NeuroverseError",
    "ScanConfig",
    "ScanResult",
    "SchemaVersionError",
    "SerializationError",
    "TestExecutionError",
    "__version__",
    "scan_repository",
]
