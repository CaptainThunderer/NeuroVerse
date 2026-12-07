"""Persistent SQLite scan cache for incremental file fingerprinting and analyzer reuse."""

from __future__ import annotations

import contextlib
import logging
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from neuroverse._version import SCHEMA_VERSION
from neuroverse.models.code import ModuleInfo

logger = logging.getLogger(__name__)

CACHE_FORMAT_VERSION = f"{SCHEMA_VERSION}:cache-v2"


@dataclass(frozen=True, slots=True)
class CachedFileEntry:
    """Fingerprinted file metadata stored in the incremental cache."""

    path: str
    size_bytes: int
    mtime_ns: int
    sha256: str


class ScanCache:
    """SQLite-backed incremental file cache with schema versioning and corruption recovery."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_initialized()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            return conn
        except Exception:
            conn.close()
            raise

    def _create_tables(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS cache_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS file_fingerprints (
                repo_root TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                mtime_ns INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                PRIMARY KEY (repo_root, rel_path)
            );
            CREATE TABLE IF NOT EXISTS module_cache (
                repo_root TEXT NOT NULL,
                rel_path TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                module_json TEXT NOT NULL,
                PRIMARY KEY (repo_root, rel_path)
            );
            """
        )

    def _ensure_initialized(self) -> None:
        try:
            with contextlib.closing(self._connect()) as conn, conn:
                self._create_tables(conn)
                row = conn.execute(
                    "SELECT value FROM cache_meta WHERE key = 'format_version'"
                ).fetchone()
                if row is None or row["value"] != CACHE_FORMAT_VERSION:
                    conn.execute("DELETE FROM file_fingerprints")
                    conn.execute("DELETE FROM module_cache")
                    conn.execute(
                        "INSERT OR REPLACE INTO cache_meta (key, value) "
                        "VALUES ('format_version', ?)",
                        (CACHE_FORMAT_VERSION,),
                    )
        except sqlite3.DatabaseError as exc:
            logger.warning("Corrupted scan cache at %s (%s); recreating.", self.db_path, exc)
            self._recover_corrupted_db()

    def _recover_corrupted_db(self) -> None:
        for suffix in ("", "-wal", "-shm"):
            p = Path(f"{self.db_path}{suffix}")
            with contextlib.suppress(OSError):
                p.unlink(missing_ok=True)
        with contextlib.closing(self._connect()) as conn, conn:
            self._create_tables(conn)
            conn.execute(
                "INSERT OR REPLACE INTO cache_meta (key, value) VALUES ('format_version', ?)",
                (CACHE_FORMAT_VERSION,),
            )

    def load_fingerprints(self, repo_root: str) -> dict[str, CachedFileEntry]:
        """Load cached file fingerprints for ``repo_root``; returns empty dict on DB error."""
        try:
            with contextlib.closing(self._connect()) as conn:
                rows = conn.execute(
                    "SELECT rel_path, size_bytes, mtime_ns, sha256 "
                    "FROM file_fingerprints WHERE repo_root = ?",
                    (repo_root,),
                ).fetchall()
            return {
                str(r["rel_path"]): CachedFileEntry(
                    path=str(r["rel_path"]),
                    size_bytes=int(r["size_bytes"]),
                    mtime_ns=int(r["mtime_ns"]),
                    sha256=str(r["sha256"]),
                )
                for r in rows
            }
        except sqlite3.DatabaseError as exc:
            logger.warning("Failed reading scan cache %s (%s); recovering.", self.db_path, exc)
            self._recover_corrupted_db()
            return {}

    def save_fingerprints(self, repo_root: str, entries: list[CachedFileEntry]) -> None:
        """Atomically replace stored fingerprints for ``repo_root``."""
        try:
            with contextlib.closing(self._connect()) as conn, conn:
                conn.execute("DELETE FROM file_fingerprints WHERE repo_root = ?", (repo_root,))
                conn.executemany(
                    "INSERT INTO file_fingerprints "
                    "(repo_root, rel_path, size_bytes, mtime_ns, sha256) VALUES (?, ?, ?, ?, ?)",
                    [(repo_root, e.path, e.size_bytes, e.mtime_ns, e.sha256) for e in entries],
                )
        except sqlite3.DatabaseError as exc:
            logger.warning("Failed writing scan cache %s (%s).", self.db_path, exc)
            self._recover_corrupted_db()

    def load_modules(self, repo_root: str) -> dict[str, tuple[str, ModuleInfo]]:
        """Load cached ``(sha256, ModuleInfo)`` pairs for ``repo_root``."""
        try:
            with contextlib.closing(self._connect()) as conn:
                rows = conn.execute(
                    "SELECT rel_path, sha256, module_json FROM module_cache WHERE repo_root = ?",
                    (repo_root,),
                ).fetchall()
            out: dict[str, tuple[str, ModuleInfo]] = {}
            for r in rows:
                out[str(r["rel_path"])] = (
                    str(r["sha256"]),
                    ModuleInfo.model_validate_json(str(r["module_json"])),
                )
            return out
        except Exception as exc:
            logger.warning("Failed reading module cache %s (%s); recovering.", self.db_path, exc)
            self._recover_corrupted_db()
            return {}

    def save_modules(self, repo_root: str, modules: list[tuple[str, str, ModuleInfo]]) -> None:
        """Atomically replace cached modules for ``repo_root``."""
        try:
            with contextlib.closing(self._connect()) as conn, conn:
                conn.execute("DELETE FROM module_cache WHERE repo_root = ?", (repo_root,))
                conn.executemany(
                    "INSERT INTO module_cache (repo_root, rel_path, sha256, module_json) "
                    "VALUES (?, ?, ?, ?)",
                    [(repo_root, path, sha, mod.model_dump_json()) for path, sha, mod in modules],
                )
        except sqlite3.DatabaseError as exc:
            logger.warning("Failed writing module cache %s (%s).", self.db_path, exc)
            self._recover_corrupted_db()
