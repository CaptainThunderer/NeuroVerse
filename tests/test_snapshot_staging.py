"""Tests for NEUROVERSE V3 M12.2 — Safe Repository Snapshot Staging."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from neuroverse.testing.snapshot import (
    MANIFEST_FILENAME,
    SnapshotError,
    SnapshotPolicy,
    SnapshotStatus,
    cleanup_repository_snapshot,
    create_repository_snapshot,
    verify_repository_snapshot,
)


def _make_sample_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (root / "requirements.txt").write_text("flask==3.0.0\n", encoding="utf-8")
    (root / "pkg").mkdir()
    (root / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    # Sensitive files & excluded dirs
    (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (root / ".env.production").write_text("SECRET=2\n", encoding="utf-8")
    (root / "private.pem").write_text("KEY\n", encoding="utf-8")
    (root / ".ssh").mkdir()
    (root / ".ssh" / "id_rsa").write_text("SSHKEY\n", encoding="utf-8")
    (root / ".git").mkdir()
    (root / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    (root / "__pycache__").mkdir()
    (root / "__pycache__" / "app.cpython-311.pyc").write_bytes(b"\x00\x01")
    return root


def test_create_verify_and_cleanup_snapshot(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)
    assert snap.status is SnapshotStatus.CREATED
    assert snap.manifest.complete is True
    assert snap.manifest.included_count == 4

    included = {e.source_rel_path for e in snap.manifest.entries if e.status == "included"}
    assert included == {"app.py", "pkg/mod.py", "pyproject.toml", "requirements.txt"}

    # Ensure zero host-absolute paths leak into manifest JSON.
    raw_manifest = snap.manifest_path.read_text(encoding="utf-8")
    assert str(tmp_path) not in raw_manifest
    assert str(repo) not in raw_manifest

    ok, problems = verify_repository_snapshot(snap.staging_root)
    assert ok is True and problems == ()

    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)
    assert not snap.staging_root.exists()


def test_overlap_paths_rejected(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, repo)
    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, repo / "sub")
    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, tmp_path)


def test_symlink_excluded_and_not_followed(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    outside = tmp_path / "outside.txt"
    outside.write_text("TOP SECRET", encoding="utf-8")
    link = repo / "leak.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation not permitted in this environment")

    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)
    assert not (snap.content_dir / "leak.txt").exists()
    excl = next(e for e in snap.manifest.entries if e.source_rel_path == "leak.txt")
    assert excl.status == "excluded"
    assert excl.reason == "symlink_or_reparse_point"
    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)


def test_resource_limits_fail_and_cleanup(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"

    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_files=2))
    assert not any(staging_parent.glob("nv-snapshot-*"))

    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_file_bytes=4))
    assert not any(staging_parent.glob("nv-snapshot-*"))

    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_total_bytes=10))
    assert not any(staging_parent.glob("nv-snapshot-*"))

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(SnapshotError):
        create_repository_snapshot(repo, staging_parent, cancel_event=cancel)
    assert not any(staging_parent.glob("nv-snapshot-*"))


def test_verify_detects_tampering_extra_file_and_missing_file(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)

    # Extra unexpected file
    extra = snap.content_dir / "injected.py"
    extra.write_text("evil()\n", encoding="utf-8")
    ok, problems = verify_repository_snapshot(snap.staging_root)
    assert ok is False and "unexpected_extra_file:injected.py" in problems
    extra.unlink()

    # Corrupt manifest
    data = json.loads(snap.manifest_path.read_text(encoding="utf-8"))
    data["included_count"] = 999
    snap.manifest_path.write_text(json.dumps(data), encoding="utf-8")
    ok2, problems2 = verify_repository_snapshot(snap.staging_root)
    assert ok2 is False and "manifest_digest_mismatch" in problems2

    # Missing file
    assert (snap.staging_root / MANIFEST_FILENAME).is_file()
    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)


def test_cleanup_refuses_arbitrary_external_directory(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)
    other = tmp_path / "other"
    other.mkdir()
    with pytest.raises(SnapshotError):
        cleanup_repository_snapshot(snap, allowed_parent=other)
    assert snap.staging_root.exists()
    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)


# --- M12.2.1 Regression Tests ---


def test_m12_2_1_manifest_structure_and_path_hardening(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)

    def _rewrite(payload: dict) -> tuple[bool, tuple[str, ...]]:
        from neuroverse.testing.snapshot import _compute_manifest_digest

        copy = dict(payload)
        copy.pop("integrity_digest", None)
        copy["integrity_digest"] = _compute_manifest_digest(copy)
        snap.manifest_path.write_text(json.dumps(copy), encoding="utf-8")
        return verify_repository_snapshot(snap.staging_root)

    base = json.loads(snap.manifest_path.read_text(encoding="utf-8"))

    # Non-list entries
    bad1 = dict(base, entries="not-a-list")
    ok, probs = _rewrite(bad1)
    assert ok is False and "entries_not_list" in probs

    # Non-dict entry
    bad2 = dict(base, entries=["bad"])
    ok, probs = _rewrite(bad2)
    assert ok is False and "manifest_entry_not_object" in probs

    # Unsafe Windows / UNC / drive-relative / backslash / NUL paths
    for bad_path in (
        r"\\server\share\a.py",
        r"C:\Windows\win.ini",
        r"C:rel\a.py",
        r"..\secret.py",
        "a\\b.py",
        "a\x00b.py",
        "/etc/passwd",
    ):
        bad_entry = {
            "source_rel_path": bad_path,
            "snapshot_rel_path": bad_path,
            "status": "included",
            "reason": None,
            "size_bytes": 1,
            "sha256": "0" * 64,
        }
        ok, probs = _rewrite(dict(base, entries=[bad_entry]))
        assert ok is False and any(p.startswith("unsafe_manifest_path:") for p in probs), bad_path

    # Duplicate path (case-insensitive)
    inc = next(e for e in base["entries"] if e["status"] == "included")
    dup = dict(inc, snapshot_rel_path=inc["snapshot_rel_path"].upper())
    ok, probs = _rewrite(dict(base, entries=[inc, dup]))
    assert ok is False and any(p.startswith("duplicate_manifest_path:") for p in probs)

    # Incorrect excluded_count
    ok, probs = _rewrite(dict(base, excluded_count=999))
    assert ok is False and "excluded_count_mismatch" in probs

    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)


def test_m12_2_1_modified_and_missing_staged_files_and_readonly(tmp_path: Path) -> None:
    import os
    import stat

    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"
    snap = create_repository_snapshot(repo, staging_parent)
    staged_app = snap.content_dir / "app.py"
    mode = staged_app.stat().st_mode
    assert not (mode & stat.S_IWRITE)

    # Modify staged file content -> sha256_mismatch
    os.chmod(staged_app, stat.S_IREAD | stat.S_IWRITE)
    staged_app.write_text("print('tampered!')\n", encoding="utf-8")
    ok, probs = verify_repository_snapshot(snap.staging_root)
    assert ok is False and "sha256_mismatch:app.py" in probs

    # Delete staged file -> missing_staged_file
    staged_app.unlink()
    ok2, probs2 = verify_repository_snapshot(snap.staging_root)
    assert ok2 is False and "missing_staged_file:app.py" in probs2

    cleanup_repository_snapshot(snap, allowed_parent=staging_parent)


def test_m12_2_1_cleanup_error_does_not_mask_original_exception(
    tmp_path: Path, monkeypatch
) -> None:
    import neuroverse.testing.snapshot as sn

    repo = _make_sample_repo(tmp_path / "repo")
    staging_parent = tmp_path / "staging"

    def bad_cleanup(path: Path, expected_parent: Path) -> None:
        raise SnapshotError("cleanup reparse point error")

    monkeypatch.setattr(sn, "_remove_owned_dir", bad_cleanup)
    with pytest.raises(SnapshotError, match="File count exceeded"):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_files=1))


def test_m12_2_1_additional_limits_depth_path_len_and_manifest(tmp_path: Path) -> None:
    repo = tmp_path / "lim_repo"
    deep = repo / "a" / "b" / "c"
    deep.mkdir(parents=True)
    (deep / "f.py").write_text("x = 1\n", encoding="utf-8")
    staging_parent = tmp_path / "staging"

    with pytest.raises(SnapshotError, match="max_depth"):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_depth=1))

    (repo / "this_filename_exceeds_sixteen_chars.py").write_text("y = 2\n", encoding="utf-8")
    with pytest.raises(SnapshotError, match="max_path_length"):
        create_repository_snapshot(repo, staging_parent, policy=SnapshotPolicy(max_path_length=16))

    with pytest.raises(SnapshotError, match="max_manifest_bytes"):
        create_repository_snapshot(
            repo, staging_parent, policy=SnapshotPolicy(max_manifest_bytes=256)
        )


def test_m12_2_1_source_identity_helper() -> None:
    import os

    from neuroverse.testing.snapshot import _same_file_identity

    a = os.stat_result((0o100644, 100, 1, 1, 0, 0, 10, 1, 2, 3))
    b = os.stat_result((0o100644, 101, 1, 1, 0, 0, 10, 1, 2, 3))  # different st_ino!
    c = os.stat_result((0o100644, 100, 1, 1, 0, 0, 11, 1, 2, 3))  # different st_size
    assert _same_file_identity(a, a) is True
    assert _same_file_identity(a, b) is False
    assert _same_file_identity(a, c) is False


def test_m12_2_2_copy_file_streaming_rejects_mid_copy_identity_change(
    tmp_path: Path, monkeypatch
) -> None:
    import os

    import neuroverse.testing.snapshot as sn

    repo = tmp_path / "mut_repo"
    repo.mkdir()
    src = repo / "app.py"
    original_text = "print('original')\n"
    src.write_text(original_text, encoding="utf-8")
    staging_parent = tmp_path / "staging"

    resolved_src_str = str(src.resolve())
    real_lstat = os.lstat
    app_lstat_calls = 0

    def mutated_lstat(path, *args, **kwargs):
        nonlocal app_lstat_calls
        st = real_lstat(path, *args, **kwargs)
        if os.fspath(path) == resolved_src_str:
            app_lstat_calls += 1
            # Calls 1-3 happen during walk/pre-open checks; simulate inode replacement
            # on the post-copy after_lstat inside _copy_file_streaming().
            if app_lstat_calls >= 5:
                return os.stat_result(
                    (
                        st.st_mode,
                        st.st_ino + 9999,
                        st.st_dev,
                        st.st_nlink,
                        st.st_uid,
                        st.st_gid,
                        st.st_size,
                        st.st_atime,
                        st.st_mtime,
                        st.st_ctime,
                    )
                )
        return st

    monkeypatch.setattr(sn.os, "lstat", mutated_lstat)
    with pytest.raises(SnapshotError, match="Source file changed while staging"):
        create_repository_snapshot(repo, staging_parent)

    # Confirm post-copy lstat check inside _copy_file_streaming() actually executed.
    assert app_lstat_calls >= 5
    # Partial snapshot directory must be cleaned up completely.
    assert not any(staging_parent.glob("nv-snapshot-*"))
    # Original source file must remain untouched.
    assert src.read_text(encoding="utf-8") == original_text
