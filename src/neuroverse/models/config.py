"""Scan configuration."""

from __future__ import annotations

from pydantic import Field

from neuroverse.models.common import NeuroModel

DEFAULT_MAX_FILE_SIZE_BYTES = 2 * 1024 * 1024


class ScanConfig(NeuroModel):
    """Options controlling what is scanned. All defaults are conservative."""

    extra_excludes: list[str] = Field(
        default_factory=list,
        description="Additional gitignore-style patterns, anchored at the repository root.",
    )
    respect_gitignore: bool = Field(default=True, description="Honour .gitignore files.")
    max_file_size_bytes: int = Field(
        default=DEFAULT_MAX_FILE_SIZE_BYTES,
        ge=1,
        description="Files larger than this are listed but never hashed or parsed.",
    )
    max_files: int = Field(default=100_000, ge=1, description="Hard cap on files recorded.")
    disabled_analyzers: list[str] = Field(default_factory=list)
    allow_broad_root: bool = Field(
        default=False,
        description="Allow scanning the home directory or one of its parents.",
    )
