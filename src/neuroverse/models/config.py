"""Scan configuration."""

from __future__ import annotations

from pydantic import Field

from neuroverse.models.common import NeuroModel
from neuroverse.models.intelligence import BoundaryRule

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
    cyclomatic_warning_threshold: int = Field(default=10, ge=1)
    function_length_warning_threshold: int = Field(default=50, ge=1)
    nesting_warning_threshold: int = Field(default=4, ge=1)
    parameter_warning_threshold: int = Field(default=5, ge=1)
    class_methods_warning_threshold: int = Field(default=12, ge=1)
    module_size_warning_threshold: int = Field(default=400, ge=1)
    layer_order: list[str] = Field(default_factory=list)
    boundary_rules: list[BoundaryRule] = Field(default_factory=list)
    incremental_cache: bool = Field(
        default=False,
        description=(
            "Reuse cached file fingerprints across scans when cache_dir or .neuroverse is enabled."
        ),
    )
    cache_dir: str | None = Field(
        default=None,
        description=(
            "Optional external directory for incremental scan cache DB "
            "(keeps target repo untouched)."
        ),
    )
    large_repo_warning_threshold: int = Field(
        default=10_000,
        ge=100,
        description="Emit an actionable warning when scanned file count reaches this threshold.",
    )
    enable_bug_diagnostics: bool = Field(
        default=True,
        description="Run rule-based static bug-pattern diagnostics on parsed modules.",
    )
    enable_security_scan: bool = Field(
        default=False,
        description="Run optional offline security-pattern analysis (disabled by default).",
    )
