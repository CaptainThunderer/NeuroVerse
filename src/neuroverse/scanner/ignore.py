"""Ignore rules: built-in excludes, user excludes and ``.gitignore`` files."""

from __future__ import annotations

import fnmatch
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from pathspec import GitIgnoreSpec

from neuroverse.scanner.paths import read_bytes_safe

BUILTIN_IGNORED_DIR_NAMES: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn",
        "node_modules", "bower_components", ".pnpm-store",
        "__pycache__", ".venv", "venv", ".tox", ".nox", ".eggs", "site-packages",
        ".mypy_cache", ".ruff_cache", ".pytest_cache", ".cache", ".parcel-cache", ".turbo",
        "build", "dist", ".next", ".nuxt", ".svelte-kit", ".angular",
        ".gradle", ".terraform", "htmlcov", ".idea", ".neuroverse",
    }
)  # fmt: skip
BUILTIN_IGNORED_DIR_SUFFIXES: tuple[str, ...] = (".egg-info",)
BUILTIN_IGNORED_FILE_PATTERNS: tuple[str, ...] = ("*.pyc", "*.pyo", ".DS_Store", "Thumbs.db")
MAX_GITIGNORE_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class GitignoreLayer:
    """A parsed ``.gitignore`` and the directory (relative POSIX path) it applies to."""

    base: str
    spec: GitIgnoreSpec


class IgnoreRules:
    """Decides which directories and files are excluded from a scan."""

    def __init__(self, extra_patterns: Sequence[str] = (), *, respect_gitignore: bool = True):
        self.respect_gitignore = respect_gitignore
        patterns = [p for p in extra_patterns if p.strip()]
        self._extra: GitIgnoreSpec | None = GitIgnoreSpec.from_lines(patterns) if patterns else None

    @staticmethod
    def builtin_ignored(name: str, *, is_dir: bool) -> bool:
        """Built-in excludes. These cannot be re-included by ``.gitignore`` negation."""
        if is_dir:
            return name in BUILTIN_IGNORED_DIR_NAMES or name.endswith(BUILTIN_IGNORED_DIR_SUFFIXES)
        return any(fnmatch.fnmatchcase(name, pat) for pat in BUILTIN_IGNORED_FILE_PATTERNS)

    def load_gitignore(self, directory: Path, rel_dir: str) -> GitignoreLayer | None:
        """Load ``directory/.gitignore`` if present.

        Raises ``OSError`` or ``ValueError`` if the file exists but cannot be read/parsed.
        """
        if not self.respect_gitignore:
            return None
        gitignore = directory / ".gitignore"
        if gitignore.is_symlink() or not gitignore.is_file():
            return None
        text = read_bytes_safe(gitignore, MAX_GITIGNORE_BYTES).decode("utf-8", errors="replace")
        return GitignoreLayer(base=rel_dir, spec=GitIgnoreSpec.from_lines(text.splitlines()))

    def is_ignored(self, rel_path: str, *, is_dir: bool, layers: Sequence[GitignoreLayer]) -> bool:
        """Apply user excludes, then gitignore layers (deeper layers win, like git)."""
        probe = rel_path + "/" if is_dir else rel_path
        if self._extra is not None and self._extra.match_file(probe):
            return True
        ignored = False
        for layer in layers:
            sub = rel_path[len(layer.base) + 1 :] if layer.base else rel_path
            if not sub:
                continue
            result = layer.spec.check_file(sub + "/" if is_dir else sub)
            if result.include is not None:
                ignored = result.include
        return ignored
