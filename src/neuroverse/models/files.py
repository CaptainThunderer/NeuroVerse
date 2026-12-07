"""File-level models."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import NeuroModel


class FileRole(StrEnum):
    """Coarse role of a file, inferred from its path and type (never from content)."""

    SOURCE = "source"
    TEST = "test"
    CONFIG = "config"
    MANIFEST = "manifest"
    DOCS = "docs"
    DATA = "data"
    ASSET = "asset"
    GENERATED = "generated"
    OTHER = "other"


class LanguageCategory(StrEnum):
    PROGRAMMING = "programming"
    MARKUP = "markup"
    DATA = "data"
    DOCS = "docs"


class FileInfo(NeuroModel):
    """A file discovered in the repository."""

    path: str = Field(description="Repository-relative POSIX path.")
    language: str | None = None
    language_basis: str | None = Field(
        default=None, description="'extension', 'filename' or 'shebang'."
    )
    role: FileRole
    size_bytes: int = Field(ge=0)
    sha256: str | None = Field(default=None, description="Hex digest, or null if not hashed.")
    sensitive: bool = Field(
        default=False, description="Looks like a credential file; its content is never read."
    )
    skipped_reason: str | None = Field(
        default=None,
        description="Why the file was not hashed/parsed: 'sensitive-file', "
        "'file-too-large' or 'unreadable'.",
    )


class LanguageStat(NeuroModel):
    language: str
    category: LanguageCategory
    file_count: int = Field(ge=0)
    size_bytes: int = Field(ge=0)
    analysis_capability: str = Field(
        default="file_only",
        description=(
            "Implemented analysis depth: full_ast, structural, manifest_only, or file_only."
        ),
    )


class ScanWarning(NeuroModel):
    """A non-fatal problem encountered during a scan."""

    code: str
    message: str
    path: str | None = None
