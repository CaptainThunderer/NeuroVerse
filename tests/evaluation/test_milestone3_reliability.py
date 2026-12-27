"""Reliability, snapshot consistency, and fail-closed execution safety tests (Milestone 3)."""

from __future__ import annotations

from pathlib import Path

import pytest

from neuroverse._version import __version__
from neuroverse.errors import AuthorizationError
from neuroverse.storage.cache import (
    CACHE_FORMAT_VERSION,
    CachedFileEntry,
    ScanCache,
    compute_config_fingerprint,
)
from neuroverse.storage.snapshot import capture_snapshot, verify_snapshot
from neuroverse.testing.isolation import (
    IsolationCapabilities,
    IsolationUnavailableError,
    ensure_enforced_isolation,
    filter_sensitive_env,
)
from neuroverse.testing.runner import run_tests


def test_cache_version_includes_package_version_and_config_invalidation(tmp_path: Path) -> None:
    assert __version__ in CACHE_FORMAT_VERSION
    db = tmp_path / "cache.sqlite3"
    cache = ScanCache(db)

    fp_a = compute_config_fingerprint({"exclude": ["dist"], "max_file_size": 1024})
    fp_b = compute_config_fingerprint({"exclude": ["dist", "build"], "max_file_size": 1024})
    assert fp_a != fp_b

    # Repo 1 cached under fp_a; Repo 2 cached under fp_a
    assert cache.ensure_repo_config("/repo1", fp_a) is False
    assert cache.ensure_repo_config("/repo2", fp_a) is False
    cache.save_fingerprints("/repo1", [CachedFileEntry("a.py", 10, 1, "sha1")])
    cache.save_fingerprints("/repo2", [CachedFileEntry("b.py", 20, 2, "sha2")])

    # Changing config on repo1 invalidates repo1 ONLY
    assert cache.ensure_repo_config("/repo1", fp_b) is True
    assert cache.load_fingerprints("/repo1") == {}
    assert "b.py" in cache.load_fingerprints("/repo2")


def test_cache_recovers_from_corrupted_sqlite_file(tmp_path: Path) -> None:
    db = tmp_path / "broken.sqlite3"
    db.write_bytes(b"NOT A VALID SQLITE DATABASE HEADER")
    cache = ScanCache(db)
    assert cache.load_fingerprints("/repo") == {}
    cache.save_fingerprints("/repo", [CachedFileEntry("ok.py", 5, 1, "sha")])
    assert "ok.py" in cache.load_fingerprints("/repo")


def test_snapshot_consistency_detects_modify_and_delete(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "b.py").write_text("y = 2\n", encoding="utf-8")

    snap1 = capture_snapshot(tmp_path, ["a.py", "b.py"])
    snap2 = capture_snapshot(tmp_path, ["a.py", "b.py"])
    assert snap1.snapshot_id == snap2.snapshot_id
    assert verify_snapshot(tmp_path, snap1).consistent is True

    # Modify a.py and delete b.py during scan window
    (tmp_path / "a.py").write_text("x = 123456\n", encoding="utf-8")
    (tmp_path / "b.py").unlink()
    check = verify_snapshot(tmp_path, snap1)
    assert check.consistent is False
    assert check.modified_paths == ("a.py",)
    assert check.deleted_paths == ("b.py",)


class _PartialProvider:
    def capabilities(self) -> IsolationCapabilities:
        return IsolationCapabilities(
            provider_name="partial-mock",
            network_isolated=True,
            filesystem_restricted=False,
        )


def test_fail_closed_isolation_and_sensitive_env_filtering(tmp_path: Path) -> None:
    # Default host subprocess provider is explicitly NOT isolated -> fail closed
    with pytest.raises(IsolationUnavailableError):
        ensure_enforced_isolation()

    # Partial isolation (network only, no filesystem restriction) -> fail closed
    with pytest.raises(IsolationUnavailableError):
        ensure_enforced_isolation(_PartialProvider())

    # run_tests requires authorization first
    with pytest.raises(AuthorizationError):
        run_tests(tmp_path, authorized=False)

    # run_tests with require_isolation=True fails closed instead of running host subprocess
    with pytest.raises(IsolationUnavailableError):
        run_tests(tmp_path, authorized=True, require_isolation=True)

    filtered = filter_sensitive_env(
        {
            "PATH": "/usr/bin",
            "GITHUB_TOKEN": "ghp_secret",
            "AWS_SECRET_ACCESS_KEY": "aws_secret",
            "OPENAI_API_KEY": "sk-secret",
            "APP_ENV": "test",
        }
    )
    assert filtered == {"PATH": "/usr/bin", "APP_ENV": "test"}
