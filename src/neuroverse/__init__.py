"""NEUROVERSE: offline, AI-free repository intelligence and 3D architecture visualization.

Public API::

    from neuroverse import Project

    project = Project("./my-project")
    result = project.scan()
    graph = project.graph
    project.visualize()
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
    ScanCancelledError,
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
from neuroverse.project import Neuron, Neuroverse, Project
from neuroverse.scanner.pipeline import CancellationToken, scan_repository

logging.getLogger("neuroverse").addHandler(logging.NullHandler())

__all__ = [
    "SCHEMA_VERSION",
    "ArchitectureGraph",
    "AuthorizationError",
    "CancellationToken",
    "ConfigurationError",
    "GraphDocument",
    "GraphIntegrityError",
    "HealthStatus",
    "InvalidRepositoryPathError",
    "Neuron",
    "Neuroverse",
    "NeuroverseError",
    "Project",
    "ScanCancelledError",
    "ScanConfig",
    "ScanResult",
    "SchemaVersionError",
    "SerializationError",
    "TestExecutionError",
    "__version__",
    "scan_repository",
]
