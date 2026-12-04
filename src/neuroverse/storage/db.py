"""SQLite persistence for repository scan snapshots and test run baselines."""

from __future__ import annotations

import logging
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from neuroverse.models.result import ScanResult
from neuroverse.models.testing import TestRunResult

logger = logging.getLogger(__name__)


def default_db_path(repo_root: Path) -> Path:
    """Default per-repository SQLite database location."""
    return repo_root / ".neuroverse" / "history.db"


@dataclass(frozen=True, slots=True)
class SnapshotSummary:
    id: str
    repo_path: str
    repo_name: str
    commit_sha: str | None
    branch: str | None
    scanned_at: str
    health_status: str
    health_score: float | None
    files_total: int
    findings_count: int


class HistoryStore:
    """Thread-safe SQLite store for scan history and test baselines."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS snapshots (
                    id TEXT PRIMARY KEY,
                    repo_path TEXT NOT NULL,
                    repo_name TEXT NOT NULL,
                    commit_sha TEXT,
                    branch TEXT,
                    scanned_at TEXT NOT NULL,
                    health_status TEXT NOT NULL,
                    health_score REAL,
                    files_total INTEGER NOT NULL,
                    findings_count INTEGER NOT NULL,
                    result_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_snapshots_repo_time
                    ON snapshots (repo_path, scanned_at DESC);

                CREATE TABLE IF NOT EXISTS test_runs (
                    id TEXT PRIMARY KEY,
                    repo_path TEXT NOT NULL,
                    framework TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    duration_seconds REAL NOT NULL,
                    total INTEGER NOT NULL,
                    passed INTEGER NOT NULL,
                    failed INTEGER NOT NULL,
                    skipped INTEGER NOT NULL,
                    errors INTEGER NOT NULL,
                    is_baseline INTEGER NOT NULL DEFAULT 0,
                    run_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_test_runs_repo_time
                    ON test_runs (repo_path, started_at DESC);
                """
            )

    def save_snapshot(self, result: ScanResult) -> str:
        """Persist a :class:`ScanResult` snapshot and return its ID."""
        snap_id = uuid.uuid4().hex[:12]
        commit = result.repository.git.commit if result.repository.git else None
        branch = result.repository.git.branch if result.repository.git else None
        payload = result.model_dump_json()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO snapshots (
                    id, repo_path, repo_name, commit_sha, branch,
                    scanned_at, health_status, health_score,
                    files_total, findings_count, result_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snap_id,
                    result.repository.root_path,
                    result.repository.name,
                    commit,
                    branch,
                    result.scanned_at.isoformat(),
                    result.health.status.value,
                    result.health.score,
                    result.stats.files_total,
                    len(result.findings),
                    payload,
                ),
            )
        return snap_id

    def list_snapshots(
        self, repo_path: str | None = None, limit: int = 30
    ) -> list[SnapshotSummary]:
        try:
            with self._connect() as conn:
                if repo_path:
                    rows = conn.execute(
                        """
                        SELECT id, repo_path, repo_name, commit_sha, branch, scanned_at,
                               health_status, health_score, files_total, findings_count
                        FROM snapshots WHERE repo_path = ?
                        ORDER BY scanned_at DESC LIMIT ?
                        """,
                        (repo_path, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT id, repo_path, repo_name, commit_sha, branch, scanned_at,
                               health_status, health_score, files_total, findings_count
                        FROM snapshots
                        ORDER BY scanned_at DESC LIMIT ?
                        """,
                        (limit,),
                    ).fetchall()
        except sqlite3.Error as exc:
            logger.warning("Failed to list snapshots from %s: %s", self.db_path, exc)
            return []
        return [
            SnapshotSummary(
                id=r["id"],
                repo_path=r["repo_path"],
                repo_name=r["repo_name"],
                commit_sha=r["commit_sha"],
                branch=r["branch"],
                scanned_at=r["scanned_at"],
                health_status=r["health_status"],
                health_score=r["health_score"],
                files_total=r["files_total"],
                findings_count=r["findings_count"],
            )
            for r in rows
        ]

    def get_snapshot(self, snapshot_id: str) -> ScanResult | None:
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT result_json FROM snapshots WHERE id = ?", (snapshot_id,)
                ).fetchone()
        except sqlite3.Error as exc:
            logger.warning("Failed to read snapshot %s from %s: %s", snapshot_id, self.db_path, exc)
            return None
        if row is None:
            return None
        try:
            return ScanResult.model_validate_json(row["result_json"])
        except (ValidationError, ValueError) as exc:
            logger.warning("Corrupted snapshot payload %s ignored: %s", snapshot_id, exc)
            return None

    def diff_snapshots(self, older_id: str, newer_id: str) -> dict[str, object] | None:
        older = self.get_snapshot(older_id)
        newer = self.get_snapshot(newer_id)
        if older is None or newer is None:
            return None

        old_files = {f.path: f.sha256 for f in older.files}
        new_files = {f.path: f.sha256 for f in newer.files}
        added_files = sorted(set(new_files) - set(old_files))
        removed_files = sorted(set(old_files) - set(new_files))
        modified_files = sorted(
            p for p in (set(old_files) & set(new_files)) if old_files[p] != new_files[p]
        )

        old_findings = {f.id: f for f in older.findings}
        new_findings = {f.id: f for f in newer.findings}
        added_findings = [
            new_findings[fid].model_dump(mode="json")
            for fid in sorted(set(new_findings) - set(old_findings))
        ]
        resolved_findings = [
            old_findings[fid].model_dump(mode="json")
            for fid in sorted(set(old_findings) - set(new_findings))
        ]

        return {
            "older_id": older_id,
            "newer_id": newer_id,
            "older_scanned_at": older.scanned_at.isoformat(),
            "newer_scanned_at": newer.scanned_at.isoformat(),
            "added_files": added_files,
            "removed_files": removed_files,
            "modified_files": modified_files,
            "added_findings": added_findings,
            "resolved_findings": resolved_findings,
            "health_change": {
                "from": older.health.status.value,
                "to": newer.health.status.value,
                "from_score": older.health.score,
                "to_score": newer.health.score,
            },
        }

    def save_test_run(
        self, repo_path: str, run: TestRunResult, *, as_baseline: bool = False
    ) -> None:
        with self._connect() as conn:
            if as_baseline:
                conn.execute(
                    "UPDATE test_runs SET is_baseline = 0 WHERE repo_path = ?",
                    (repo_path,),
                )
            conn.execute(
                """
                INSERT INTO test_runs (
                    id, repo_path, framework, started_at, duration_seconds,
                    total, passed, failed, skipped, errors, is_baseline, run_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    repo_path,
                    run.framework.value,
                    run.started_at.isoformat(),
                    run.duration_seconds,
                    run.total,
                    run.passed,
                    run.failed,
                    run.skipped,
                    run.errors,
                    1 if as_baseline else 0,
                    run.model_dump_json(),
                ),
            )

    def get_baseline_test_run(self, repo_path: str) -> TestRunResult | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT run_json FROM test_runs
                WHERE repo_path = ? AND is_baseline = 1
                ORDER BY started_at DESC LIMIT 1
                """,
                (repo_path,),
            ).fetchone()
            if row is None:
                row = conn.execute(
                    """
                    SELECT run_json FROM test_runs
                    WHERE repo_path = ?
                    ORDER BY started_at DESC LIMIT 1
                    """,
                    (repo_path,),
                ).fetchone()
        if row is None:
            return None
        return TestRunResult.model_validate_json(row["run_json"])

    def list_test_runs(self, repo_path: str, limit: int = 20) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, framework, started_at, duration_seconds,
                       total, passed, failed, skipped, errors, is_baseline
                FROM test_runs WHERE repo_path = ?
                ORDER BY started_at DESC LIMIT ?
                """,
                (repo_path, limit),
            ).fetchall()
        return [
            {
                "run_id": r["id"],
                "framework": r["framework"],
                "started_at": r["started_at"],
                "duration_seconds": r["duration_seconds"],
                "total": r["total"],
                "passed": r["passed"],
                "failed": r["failed"],
                "skipped": r["skipped"],
                "errors": r["errors"],
                "is_baseline": bool(r["is_baseline"]),
            }
            for r in rows
        ]
