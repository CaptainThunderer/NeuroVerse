"""Repository file-system monitoring using Watchdog."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

logger = logging.getLogger(__name__)

_IGNORED_PARTS = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".neuroverse",
        "dist",
        "build",
        "target",
    }
)


class _DebouncedHandler(FileSystemEventHandler):
    def __init__(
        self,
        root: Path,
        on_change: Callable[[list[str]], None],
        debounce_seconds: float = 0.6,
    ) -> None:
        self.root = root
        self.on_change = on_change
        self.debounce_seconds = debounce_seconds
        self._lock = threading.Lock()
        self._pending: set[str] = set()
        self._timer: threading.Timer | None = None

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        try:
            rel = Path(os.fsdecode(event.src_path)).resolve().relative_to(self.root).as_posix()
        except Exception:
            return
        parts = set(rel.split("/"))
        if parts & _IGNORED_PARTS:
            return
        with self._lock:
            self._pending.add(rel)
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce_seconds, self._flush)
            self._timer.daemon = True
            self._timer.start()

    def _flush(self) -> None:
        with self._lock:
            paths = sorted(self._pending)
            self._pending.clear()
            self._timer = None
        if paths:
            try:
                self.on_change(paths)
            except Exception:
                logger.exception("Watcher callback failed")


class RepositoryWatcher:
    """Monitors a repository directory for file changes."""

    def __init__(self, root: Path, on_change: Callable[[list[str]], None]) -> None:
        self.root = root.resolve()
        self._handler = _DebouncedHandler(self.root, on_change)
        self._observer = Observer()
        self._observer.schedule(self._handler, str(self.root), recursive=True)

    def start(self) -> None:
        self._observer.start()

    def stop(self) -> None:
        self._observer.stop()
        self._observer.join(timeout=3.0)
