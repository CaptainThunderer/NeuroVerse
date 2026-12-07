"""Safe, read-only repository traversal."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

from neuroverse.config import ScanConfig
from neuroverse.models.files import ScanWarning
from neuroverse.scanner.ignore import GitignoreLayer, IgnoreRules
from neuroverse.scanner.paths import to_posix

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DiscoveredFile:
    rel_path: str
    abs_path: Path
    size_bytes: int
    mtime_ns: int = 0


@dataclass(slots=True)
class WalkResult:
    files: list[DiscoveredFile] = field(default_factory=list)
    warnings: list[ScanWarning] = field(default_factory=list)
    ignored_entries: int = 0
    truncated: bool = False


def _is_utf8_safe(name: str) -> bool:
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def walk_repository(root: Path, config: ScanConfig, rules: IgnoreRules | None = None) -> WalkResult:
    """Walk ``root`` and return the files that should be analyzed.

    Guarantees: symlinks are never followed (files or directories), ignored directories
    are pruned before descent, and traversal never leaves ``root``.
    """
    rules = rules or IgnoreRules(config.extra_excludes, respect_gitignore=config.respect_gitignore)
    result = WalkResult()

    def warn(code: str, message: str, path: str | None) -> None:
        logger.debug("%s: %s (%s)", code, message, path)
        result.warnings.append(ScanWarning(code=code, message=message, path=path))

    def layers_for(
        directory: Path, rel_dir: str, parent: tuple[GitignoreLayer, ...]
    ) -> tuple[GitignoreLayer, ...]:
        try:
            layer = rules.load_gitignore(directory, rel_dir)
        except (OSError, ValueError) as exc:
            warn(
                "gitignore-unreadable",
                f"Could not read .gitignore: {exc}",
                to_posix(rel_dir, ".gitignore"),
            )
            return parent
        return (*parent, layer) if layer is not None else parent

    stack: list[tuple[Path, str, tuple[GitignoreLayer, ...]]] = [
        (root, "", layers_for(root, "", ()))
    ]
    while stack:
        directory, rel_dir, layers = stack.pop()
        try:
            with os.scandir(directory) as iterator:
                entries = sorted(iterator, key=lambda e: e.name)
        except OSError as exc:
            reason = exc.strerror or str(exc)
            warn("unreadable-directory", f"Cannot list directory: {reason}", rel_dir or ".")
            continue

        subdirs: list[tuple[Path, str, tuple[GitignoreLayer, ...]]] = []
        for entry in entries:
            name = entry.name
            rel = to_posix(rel_dir, name) if rel_dir else name
            if not _is_utf8_safe(name):
                warn("undecodable-filename", "File name is not valid UTF-8; skipped.", None)
                continue
            try:
                is_symlink = entry.is_symlink()
                is_dir = entry.is_dir(follow_symlinks=False)
                is_file = entry.is_file(follow_symlinks=False)
            except OSError as exc:
                warn("unreadable-entry", f"Cannot stat entry: {exc.strerror or exc}", rel)
                continue

            if is_symlink:
                # Symlinks are treated as files by git, so only file-style rules apply.
                if rules.builtin_ignored(name, is_dir=False) or rules.is_ignored(
                    rel, is_dir=False, layers=layers
                ):
                    result.ignored_entries += 1
                else:
                    warn("symlink-skipped", "Symbolic link not followed.", rel)
                continue

            if is_dir:
                if (
                    rules.builtin_ignored(name, is_dir=True)
                    or os.path.isfile(os.path.join(entry.path, "pyvenv.cfg"))
                    or rules.is_ignored(rel, is_dir=True, layers=layers)
                ):
                    result.ignored_entries += 1
                    continue
                subdirs.append((Path(entry.path), rel, layers_for(Path(entry.path), rel, layers)))
            elif is_file:
                if rules.builtin_ignored(name, is_dir=False) or rules.is_ignored(
                    rel, is_dir=False, layers=layers
                ):
                    result.ignored_entries += 1
                    continue
                if len(result.files) >= config.max_files:
                    result.truncated = True
                    warn(
                        "max-files-reached",
                        f"Stopped after {config.max_files} files; results are incomplete.",
                        None,
                    )
                    return _finish(result)
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError as exc:
                    warn("unreadable-entry", f"Cannot stat file: {exc.strerror or exc}", rel)
                    continue
                result.files.append(
                    DiscoveredFile(rel, Path(entry.path), st.st_size, st.st_mtime_ns)
                )
            # Sockets, FIFOs and devices are silently ignored.

        stack.extend(reversed(subdirs))
    return _finish(result)


def _finish(result: WalkResult) -> WalkResult:
    result.files.sort(key=lambda f: f.rel_path)
    return result
