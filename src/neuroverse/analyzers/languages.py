"""Extensible language adapter registry and capability metadata.

Declares each language's exact analysis depth honestly without conflating
file-extension detection with structural or full AST semantic analysis.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class LanguageAdapterSpec:
    """Metadata describing a language adapter's actual capabilities and parser identity."""

    language: str
    display_name: str
    extensions: tuple[str, ...]
    capability_level: str  # full_ast | structural | manifest_only | file_only
    parser_backend: str
    supports_imports: bool = False
    supports_symbols: bool = False
    supports_calls: bool = False
    supports_inheritance: bool = False
    supports_complexity: bool = False
    frameworks: tuple[str, ...] = ()
    adapter_version: str = "1.0.0"
    notes: str = ""
    filename_patterns: tuple[str, ...] = field(default_factory=tuple)


class LanguageAdapterRegistry:
    """Registry mapping canonical language identifiers to declared adapter specs."""

    def __init__(self, specs: tuple[LanguageAdapterSpec, ...] = ()) -> None:
        self._specs: dict[str, LanguageAdapterSpec] = {}
        for spec in specs:
            self.register(spec)

    def register(self, spec: LanguageAdapterSpec) -> None:
        if spec.language in self._specs:
            raise ValueError(f"Language adapter spec already registered: {spec.language}")
        self._specs[spec.language] = spec

    def get(self, language: str) -> LanguageAdapterSpec | None:
        return self._specs.get(language)

    def all(self) -> list[LanguageAdapterSpec]:
        return sorted(self._specs.values(), key=lambda s: s.language)

    def capability_map(self) -> dict[str, str]:
        return {lang: spec.capability_level for lang, spec in self._specs.items()}

    def by_capability(self, level: str) -> list[LanguageAdapterSpec]:
        return [s for s in self.all() if s.capability_level == level]


BUILTIN_LANGUAGE_SPECS: tuple[LanguageAdapterSpec, ...] = (
    # --- Full AST analysis -------------------------------------------------------------
    LanguageAdapterSpec(
        language="python",
        display_name="Python",
        extensions=(".py", ".pyi"),
        capability_level="full_ast",
        parser_backend="stdlib ast",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=True,
        frameworks=("Flask", "FastAPI", "Django", "pytest"),
        adapter_version="2.1.0",
        notes="Full AST analysis, dynamic relationship inference, bug/security rules, complexity.",
    ),
    LanguageAdapterSpec(
        language="javascript",
        display_name="JavaScript / JSX",
        extensions=(".js", ".mjs", ".cjs", ".jsx"),
        capability_level="full_ast",
        parser_backend="tree-sitter-javascript",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=True,
        frameworks=("React", "Express.js", "Next.js", "Vite", "Vitest"),
        adapter_version="2.1.0",
        notes="Tree-sitter AST parsing with fetch/axios API discovery and Express/Next.js routes.",
    ),
    LanguageAdapterSpec(
        language="typescript",
        display_name="TypeScript / TSX",
        extensions=(".ts", ".mts", ".cts", ".tsx"),
        capability_level="full_ast",
        parser_backend="tree-sitter-typescript",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=True,
        frameworks=("React", "Express.js", "Next.js", "Vite", "Vitest"),
        adapter_version="2.1.0",
        notes="Tree-sitter AST parsing with fetch/axios API discovery and Express/Next.js routes.",
    ),
    # --- Structural adapters (comment/string-aware, zero runtime execution) ------------
    LanguageAdapterSpec(
        language="go",
        display_name="Go",
        extensions=(".go",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=False,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes=(
            "Extracts package, single/grouped imports, struct/interface types, "
            "funcs/methods, and calls."
        ),
    ),
    LanguageAdapterSpec(
        language="rust",
        display_name="Rust",
        extensions=(".rs",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes=(
            "Extracts mod/use, struct/enum/trait, impl Trait for Type, fn, calls, "
            "and main entry point."
        ),
    ),
    LanguageAdapterSpec(
        language="java",
        display_name="Java",
        extensions=(".java",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.0.0",
        notes="Extracts package, imports, class/interface/enum/record, methods, inheritance.",
    ),
    LanguageAdapterSpec(
        language="c",
        display_name="C",
        extensions=(".c", ".h"),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=False,
        supports_complexity=False,
        adapter_version="2.0.0",
        notes="Extracts #include directives, struct/enum declarations, functions, and calls.",
    ),
    LanguageAdapterSpec(
        language="cpp",
        display_name="C++",
        extensions=(".cpp", ".cc", ".cxx", ".hpp", ".hh"),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.0.0",
        notes="Extracts #include, namespaces, classes/structs with bases, functions, calls.",
    ),
    LanguageAdapterSpec(
        language="csharp",
        display_name="C#",
        extensions=(".cs",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts namespace, using, class/interface/struct/record, methods, calls.",
    ),
    LanguageAdapterSpec(
        language="php",
        display_name="PHP",
        extensions=(".php",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.0.0",
        notes="Extracts namespace, use/require/include, classes/traits, functions, calls.",
    ),
    LanguageAdapterSpec(
        language="ruby",
        display_name="Ruby",
        extensions=(".rb",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts require/require_relative, module/class, def methods, calls.",
    ),
    LanguageAdapterSpec(
        language="kotlin",
        display_name="Kotlin",
        extensions=(".kt", ".kts"),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts package, import, class/interface/object, fun, inheritance, calls.",
    ),
    LanguageAdapterSpec(
        language="swift",
        display_name="Swift",
        extensions=(".swift",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts import, class/struct/protocol/enum, func, conformance/inheritance, calls.",
    ),
    LanguageAdapterSpec(
        language="scala",
        display_name="Scala",
        extensions=(".scala",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=True,
        supports_inheritance=True,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts package, import, class/trait/object/case class, def, extends/with, calls.",
    ),
    LanguageAdapterSpec(
        language="shell",
        display_name="Shell / Bash",
        extensions=(".sh", ".bash", ".zsh"),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=False,
        supports_inheritance=False,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts source/. includes and shell function definitions.",
    ),
    LanguageAdapterSpec(
        language="sql",
        display_name="SQL",
        extensions=(".sql",),
        capability_level="structural",
        parser_backend="structural-adapter",
        supports_imports=True,
        supports_symbols=True,
        supports_calls=False,
        supports_inheritance=False,
        supports_complexity=False,
        adapter_version="2.1.0",
        notes="Extracts CREATE TABLE/VIEW/FUNCTION/PROCEDURE and REFERENCES/JOIN/FROM links.",
    ),
    # --- Manifest / configuration recognition ------------------------------------------
    LanguageAdapterSpec(
        language="json",
        display_name="JSON",
        extensions=(".json", ".jsonc"),
        capability_level="manifest_only",
        parser_backend="manifest-analyzer",
    ),
    LanguageAdapterSpec(
        language="yaml",
        display_name="YAML",
        extensions=(".yml", ".yaml"),
        capability_level="manifest_only",
        parser_backend="manifest-analyzer",
    ),
    LanguageAdapterSpec(
        language="toml",
        display_name="TOML",
        extensions=(".toml",),
        capability_level="manifest_only",
        parser_backend="manifest-analyzer",
    ),
    LanguageAdapterSpec(
        language="ini",
        display_name="INI / CFG",
        extensions=(".ini", ".cfg"),
        capability_level="manifest_only",
        parser_backend="manifest-analyzer",
    ),
)

DEFAULT_LANGUAGE_REGISTRY = LanguageAdapterRegistry(BUILTIN_LANGUAGE_SPECS)
