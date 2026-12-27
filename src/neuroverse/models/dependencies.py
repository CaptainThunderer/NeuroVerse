"""Dependency declaration models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import NeuroModel


class DependencyEcosystem(StrEnum):
    PYTHON = "python"
    NPM = "npm"
    GO = "go"
    RUST = "rust"
    JVM = "jvm"
    PHP = "php"
    RUBY = "ruby"
    DOTNET = "dotnet"
    SWIFT = "swift"


class DependencyScope(StrEnum):
    RUNTIME = "runtime"
    DEV = "dev"
    OPTIONAL = "optional"
    BUILD = "build"
    PEER = "peer"


class DependencyDecl(NeuroModel):
    """A dependency declared in a manifest file."""

    name: str
    normalized_name: str
    ecosystem: DependencyEcosystem
    version_spec: str | None = Field(default=None, description="Redacted version specifier.")
    scope: DependencyScope = DependencyScope.RUNTIME
    group: str | None = Field(default=None, description="Extra or dependency-group name.")
    source_path: str
    line: int | None = Field(default=None, ge=1)
    installed: bool | None = Field(
        default=None, description="True if verified installed in the active/local environment."
    )
    installed_version: str | None = Field(
        default=None, description="Verified installed version, if detected."
    )
