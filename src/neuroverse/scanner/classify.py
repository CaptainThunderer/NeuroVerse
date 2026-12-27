"""Language detection, file-role classification and sensitive-file detection.

All decisions use only the path (and, for extension-less scripts, a shebang line).
File content is never interpreted here.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import PurePosixPath

from neuroverse.models.files import FileRole, LanguageCategory

_P, _M, _D, _T = (
    LanguageCategory.PROGRAMMING,
    LanguageCategory.MARKUP,
    LanguageCategory.DATA,
    LanguageCategory.DOCS,
)

# language -> category
LANGUAGE_CATEGORIES: dict[str, LanguageCategory] = {
    "python": _P, "javascript": _P, "typescript": _P, "shell": _P, "powershell": _P,
    "batch": _P, "sql": _P, "go": _P, "rust": _P, "java": _P, "kotlin": _P, "c": _P,
    "cpp": _P, "csharp": _P, "ruby": _P, "php": _P, "swift": _P, "scala": _P, "dart": _P,
    "lua": _P, "dockerfile": _P, "makefile": _P, "cmake": _P,
    "html": _M, "css": _M, "scss": _M, "less": _M, "vue": _M, "svelte": _M, "xml": _M,
    "json": _D, "yaml": _D, "toml": _D, "ini": _D, "csv": _D,
    "markdown": _T, "rst": _T, "text": _T,
}  # fmt: skip

_EXTENSIONS: dict[str, str] = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "typescript",
    ".html": "html", ".htm": "html", ".css": "css", ".scss": "scss", ".sass": "scss",
    ".less": "less", ".vue": "vue", ".svelte": "svelte", ".xml": "xml",
    ".json": "json", ".jsonc": "json", ".yml": "yaml", ".yaml": "yaml", ".toml": "toml",
    ".ini": "ini", ".cfg": "ini", ".csv": "csv", ".tsv": "csv",
    ".md": "markdown", ".markdown": "markdown", ".rst": "rst", ".txt": "text",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell", ".ps1": "powershell",
    ".bat": "batch", ".cmd": "batch", ".sql": "sql", ".go": "go", ".rs": "rust",
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp",
    ".cs": "csharp", ".rb": "ruby", ".php": "php", ".swift": "swift", ".scala": "scala",
    ".dart": "dart", ".lua": "lua",
}  # fmt: skip

_FILENAMES: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
    "gnumakefile": "makefile",
    "cmakelists.txt": "cmake",
}

_SHEBANG_INTERPRETERS: dict[str, str] = {
    "python": "python", "python3": "python", "node": "javascript", "nodejs": "javascript",
    "bash": "shell", "sh": "shell", "zsh": "shell", "dash": "shell", "ruby": "ruby",
}  # fmt: skip
_SHEBANG = re.compile(rb"^#!\s*(?:/usr/bin/env\s+(?:-S\s+)?|\S*/)(?P<interp>[A-Za-z0-9_.+-]+)")


def needs_head(rel_path: str) -> bool:
    """True if the file has no extension or known name, so a shebang may identify it."""
    name = PurePosixPath(rel_path).name
    return "." not in name and name.lower() not in _FILENAMES


def detect_language(rel_path: str, head: bytes | None = None) -> tuple[str | None, str | None]:
    """Return ``(language, basis)`` where basis is 'filename', 'extension' or 'shebang'."""
    name = PurePosixPath(rel_path).name
    lowered = name.lower()
    if lowered in _FILENAMES:
        return _FILENAMES[lowered], "filename"
    suffix = PurePosixPath(lowered).suffix
    if suffix in _EXTENSIONS:
        return _EXTENSIONS[suffix], "extension"
    if head and needs_head(rel_path):
        match = _SHEBANG.match(head)
        if match:
            interp = match.group("interp").decode("ascii", errors="ignore")
            if interp not in _SHEBANG_INTERPRETERS:
                interp = re.sub(r"[\d.]+$", "", interp)  # python3.11 -> python
            language = _SHEBANG_INTERPRETERS.get(interp)
            if language:
                return language, "shebang"
    return None, None


# --- sensitive files -------------------------------------------------------------------

_SENSITIVE_PATTERNS = (
    ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    ".npmrc", ".pypirc", ".netrc", ".git-credentials", ".htpasswd",
    "*credentials*.json", "*service-account*.json", "secrets.yml", "secrets.yaml",
)  # fmt: skip
_SENSITIVE_EXEMPT_SUFFIXES = (".example", ".sample", ".template", ".dist")


def is_sensitive(rel_path: str) -> bool:
    """True for files that commonly hold credentials. Their content is never read."""
    name = PurePosixPath(rel_path).name.lower()
    if name.endswith(_SENSITIVE_EXEMPT_SUFFIXES):
        return False
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in _SENSITIVE_PATTERNS)


# --- roles -----------------------------------------------------------------------------

MANIFEST_NAMES = frozenset(
    {
        "pyproject.toml", "setup.py", "setup.cfg", "pipfile", "package.json", "go.mod",
        "cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "gemfile",
        "composer.json", "package.swift",
    }
)  # fmt: skip
_REQUIREMENTS_NAME = re.compile(r"^requirements([-_.].+)?\.txt$", re.IGNORECASE)

_GENERATED_NAMES = frozenset(
    {
        "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock",
        "pipfile.lock", "cargo.lock", "composer.lock", "go.sum", "gemfile.lock",
    }
)  # fmt: skip
_GENERATED_PATTERNS = (
    "*.min.js", "*.min.css", "*.map", "*_pb2.py", "*_pb2_grpc.py", "*.generated.*"
)  # fmt: skip

_TEST_DIRS = frozenset({"tests", "test", "__tests__", "spec", "specs", "e2e"})
_TEST_FILE_PATTERNS = (
    "test_*.py", "*_test.py", "conftest.py", "*.test.js", "*.test.jsx", "*.test.ts",
    "*.test.tsx", "*.spec.js", "*.spec.jsx", "*.spec.ts", "*.spec.tsx", "*_test.go",
)  # fmt: skip

_CODE_MARKUP = frozenset({"html", "css", "scss", "less", "vue", "svelte"})
_BUILD_LANGUAGES = frozenset({"dockerfile", "makefile", "cmake"})
_ASSET_EXTENSIONS = frozenset(
    {
        ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp", ".woff", ".woff2",
        ".ttf", ".otf", ".eot", ".mp3", ".mp4", ".wav", ".webm", ".mov", ".pdf",
    }
)  # fmt: skip
_DATA_EXTENSIONS = frozenset(
    {".sqlite", ".sqlite3", ".db", ".parquet", ".ndjson", ".jsonl", ".pkl", ".pickle"}
)
_CONFIG_NAMES = frozenset({".gitignore", ".gitattributes", ".editorconfig", ".dockerignore"})
_CONFIG_PATTERNS = (".eslintrc*", ".prettierrc*", ".env*")
_DOC_STEMS = frozenset({"readme", "license", "licence", "changelog", "contributing", "authors"})


def is_manifest_name(rel_path: str) -> bool:
    path = PurePosixPath(rel_path)
    name = path.name.lower()
    if name in MANIFEST_NAMES or name.endswith(".csproj") or _REQUIREMENTS_NAME.match(name):
        return True
    return path.suffix.lower() == ".txt" and path.parent.name.lower() == "requirements"


def classify_role(rel_path: str, language: str | None) -> FileRole:
    """Infer a file's role from its path and detected language."""
    path = PurePosixPath(rel_path)
    name = path.name.lower()
    suffix = path.suffix.lower()
    dir_parts = {part.lower() for part in path.parent.parts}

    if is_manifest_name(rel_path):
        return FileRole.MANIFEST
    if name in _GENERATED_NAMES or any(fnmatch.fnmatchcase(name, p) for p in _GENERATED_PATTERNS):
        return FileRole.GENERATED
    if language in _BUILD_LANGUAGES or is_sensitive(rel_path):
        return FileRole.CONFIG

    category = LANGUAGE_CATEGORIES.get(language) if language else None
    if category is LanguageCategory.PROGRAMMING or language in _CODE_MARKUP:
        if dir_parts & _TEST_DIRS or any(fnmatch.fnmatchcase(name, p) for p in _TEST_FILE_PATTERNS):
            return FileRole.TEST
        return FileRole.SOURCE
    if language in {"json", "yaml", "toml", "ini", "xml"}:
        return FileRole.CONFIG
    if category is LanguageCategory.DOCS:
        return FileRole.DOCS
    if language == "csv":
        return FileRole.DATA

    if suffix in _ASSET_EXTENSIONS:
        return FileRole.ASSET
    if suffix in _DATA_EXTENSIONS:
        return FileRole.DATA
    if name in _CONFIG_NAMES or any(fnmatch.fnmatchcase(name, p) for p in _CONFIG_PATTERNS):
        return FileRole.CONFIG
    if path.stem.lower() in _DOC_STEMS:
        return FileRole.DOCS
    return FileRole.OTHER
