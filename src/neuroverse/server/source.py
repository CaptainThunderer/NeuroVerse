"""Secure, read-only repository source file retrieval for the local server."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from neuroverse.scanner.classify import detect_language, is_sensitive
from neuroverse.scanner.paths import open_regular_file

DEFAULT_MAX_SOURCE_BYTES = 512 * 1024  # 512 KB cap per response
MAX_ALLOWED_SOURCE_BYTES = 1024 * 1024  # 1 MB hard ceiling


class SourceAccessError(Exception):
    """Raised when a requested source path is invalid, unsafe, or forbidden."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


@dataclass(frozen=True, slots=True)
class SourcePayload:
    path: str
    language: str | None
    size_bytes: int
    total_lines: int
    truncated: bool
    is_binary: bool
    content: str


def _validate_rel_path(rel_path: str) -> PurePosixPath:
    if not rel_path or "\x00" in rel_path:
        raise SourceAccessError(400, "Invalid source file path.")
    normalized = rel_path.replace("\\", "/").strip()
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise SourceAccessError(403, "Absolute paths are not allowed.")
    pure = PurePosixPath(normalized)
    if ".." in pure.parts or normalized.startswith("~"):
        raise SourceAccessError(403, "Path traversal outside repository root is forbidden.")
    return pure


def read_repository_source(
    repo_root: Path,
    rel_path: str,
    *,
    max_bytes: int = DEFAULT_MAX_SOURCE_BYTES,
) -> SourcePayload:
    """Safely read a source file strictly inside ``repo_root``."""
    capped_limit = max(1024, min(max_bytes, MAX_ALLOWED_SOURCE_BYTES))
    pure = _validate_rel_path(rel_path)
    clean_rel = pure.as_posix()

    if is_sensitive(clean_rel):
        raise SourceAccessError(
            403,
            f"Access to sensitive file '{clean_rel}' is blocked by NEUROVERSE security rules.",
        )

    root_resolved = repo_root.resolve()
    # Check each intermediate path segment for symlinks before opening
    cur = root_resolved
    for part in pure.parts:
        cur = cur / part
        if cur.is_symlink():
            raise SourceAccessError(403, "Symlinks are never followed when reading source files.")

    try:
        resolved = cur.resolve()
    except OSError as exc:
        raise SourceAccessError(404, f"Cannot resolve path '{clean_rel}': {exc}") from exc

    if not resolved.is_relative_to(root_resolved):
        raise SourceAccessError(403, "Target path escapes repository root.")
    if not resolved.is_file():
        raise SourceAccessError(404, f"Source file '{clean_rel}' was not found.")

    try:
        size_bytes = resolved.stat().st_size
    except OSError as exc:
        raise SourceAccessError(404, f"Cannot stat '{clean_rel}': {exc}") from exc

    try:
        with open_regular_file(resolved) as handle:
            raw_plus = handle.read(capped_limit + 1)
    except OSError as exc:
        raise SourceAccessError(
            500, f"Failed to read '{clean_rel}': {exc.strerror or exc}"
        ) from exc

    truncated = len(raw_plus) > capped_limit
    raw = raw_plus[:capped_limit]
    head = raw[:4096]
    if b"\x00" in head:
        lang, _ = detect_language(clean_rel, head)
        return SourcePayload(
            path=clean_rel,
            language=lang,
            size_bytes=size_bytes,
            total_lines=0,
            truncated=False,
            is_binary=True,
            content="",
        )

    text = raw.decode("utf-8", errors="replace")
    lang, _ = detect_language(clean_rel, head)
    total_lines = text.count("\n") + (1 if text and not text.endswith("\n") else 0)
    return SourcePayload(
        path=clean_rel,
        language=lang,
        size_bytes=size_bytes,
        total_lines=total_lines,
        truncated=truncated,
        is_binary=False,
        content=text,
    )
