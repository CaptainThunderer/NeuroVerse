"""Models describing Python modules and their imports."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from neuroverse.models.common import Confidence, NeuroModel


class ParseStatus(StrEnum):
    PARSED = "parsed"
    FAILED = "failed"


class ImportKind(StrEnum):
    IMPORT = "import"  # import a.b
    FROM = "from"  # from a.b import c


class ImportResolution(StrEnum):
    INTERNAL = "internal"  # resolved to a module in the scanned repository
    STDLIB = "stdlib"
    EXTERNAL = "external"  # a third-party package (not in the repository)
    UNRESOLVED = "unresolved"  # looks internal but no matching module was found
    AMBIGUOUS = "ambiguous"  # several repository modules match


class ImportInfo(NeuroModel):
    """One imported name from one import statement."""

    kind: ImportKind
    module: str = Field(description="Module as written, without leading dots.")
    level: int = Field(default=0, ge=0, description="Number of leading dots (relative import).")
    name: str | None = Field(default=None, description="Imported name for 'from' imports.")
    line: int = Field(ge=1)
    resolution: ImportResolution
    target_path: str | None = Field(
        default=None, description="Repository-relative path of the target (internal only)."
    )
    top_level: str | None = Field(
        default=None, description="Top-level package name (stdlib/external only)."
    )
    alias: str | None = Field(default=None, description="Local alias (`import x as y`).")
    is_dynamic: bool = Field(
        default=False, description="True for dynamic imports like importlib.import_module."
    )
    confidence: Confidence = Confidence.HIGH

    def statement(self) -> str:
        """Reconstruct a readable form of the statement."""
        dots = "." * self.level
        if self.kind is ImportKind.IMPORT:
            return f"import {self.module}"
        return f"from {dots}{self.module} import {self.name}"


class SymbolKind(StrEnum):
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"


class SymbolInfo(NeuroModel):
    """A class, function, or method discovered in a source file."""

    name: str
    kind: SymbolKind
    line: int = Field(ge=1)
    end_line: int | None = Field(default=None, ge=1)
    parent: str | None = Field(default=None, description="Enclosing class name for methods.")
    parameters: list[str] = Field(
        default_factory=list, description="Parameter names where extractable."
    )
    bases: list[str] = Field(default_factory=list, description="Base classes / interfaces.")
    calls: list[str] = Field(default_factory=list, description="Statically observed callee names.")
    references: list[str] = Field(
        default_factory=list, description="Statically observed class/symbol references."
    )
    decorators: list[str] = Field(
        default_factory=list, description="Statically observed decorator expressions."
    )
    cyclomatic_complexity: int | None = Field(default=None, ge=1)
    nesting_depth: int | None = Field(default=None, ge=0)
    line_count: int | None = Field(default=None, ge=1)


class DynamicRelationship(NeuroModel):
    """A statically observed dynamic import, reflection, callback, or DI pattern."""

    kind: str = Field(
        description="Pattern kind (e.g. dynamic-import, reflection, getattr-setattr, "
        "callback-registration, container-dispatch, decorator-registration, monkey-patch, "
        "di-pattern, inheritance-override)."
    )
    line: int = Field(ge=1)
    expression: str
    resolution_status: str = Field(
        default="unresolved",
        description="Resolution classification: confirmed, heuristic, or unresolved.",
    )
    target: str | None = None
    reason: str = ""
    confidence: Confidence = Confidence.MEDIUM


class ModuleInfo(NeuroModel):
    """A Python or JS/TS source file treated as a module."""

    path: str
    name: str = Field(description="Primary dotted module name (best effort).")
    language: str = Field(default="python")
    aliases: list[str] = Field(
        default_factory=list, description="Other names it may be imported by."
    )
    is_package: bool = False
    is_entry_point: bool = False
    entry_point_reason: str | None = None
    parse_status: ParseStatus
    parse_error: str | None = None
    line_count: int | None = Field(default=None, ge=1)
    imports: list[ImportInfo] = Field(default_factory=list)
    symbols: list[SymbolInfo] = Field(default_factory=list)
    exports: list[str] = Field(default_factory=list)
    used_names: list[str] = Field(
        default_factory=list,
        description="Identifier names referenced outside import declarations.",
    )
    imported_bindings: list[str] = Field(
        default_factory=list,
        description="Local identifier bindings introduced by import declarations.",
    )
    has_dynamic_dispatch: bool = False
    dynamic_relationships: list[DynamicRelationship] = Field(default_factory=list)
