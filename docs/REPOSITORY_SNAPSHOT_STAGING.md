# Repository Snapshot Staging (M12.2)

**Status:** Implemented on `v3-development`. **Not a security sandbox.**

## Purpose
Prepares a deterministic, bounded, verified copy of a repository inside a uniquely owned temporary directory for a future trusted isolation provider. The original repository is never modified and no staged code is ever executed.

## Architecture & Data Flow
1. Validate `source_root` and `staging_parent` (reject non-directories, symlinks/reparse points, and source/destination overlap including Windows case-insensitive paths).
2. Walk `source_root` deterministically without following symlinks or Windows junctions/reparse points.
3. Apply mandatory sensitive-file exclusions (`.env`, `.env.*`, `.pem`, `.key`, `.p12`, `.pfx`, `.p8`, `.jks`, `.keystore`, `.ssh`, `.aws`, `.azure`, `.gcloud`, `.kube`, `.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`, `credentials.json`, `service-account.json`, SSH keys) plus default metadata/cache dir exclusions (`.git`, `.hg`, `.svn`, `__pycache__`, `.venv`, `venv`, `node_modules`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`). Source manifests and lockfiles are **preserved**.
4. Stream-copy each included regular file while computing SHA-256, verify source size/mtime did not change mid-copy, verify staged file SHA-256, and mark staged files read-only where supported.
5. Write `.neuroverse-snapshot-manifest.json` atomically with a canonical SHA-256 `integrity_digest` (excluding the `integrity_digest` field itself) and zero host-absolute paths.
6. On any error, limit breach, or cancellation, delete only the uniquely owned `nv-snapshot-<id>` directory.

## Resource Limits (`SnapshotPolicy`)
- `max_files=10_000`
- `max_total_bytes=100 MB`
- `max_file_bytes=10 MB`
- `max_depth=32`
- `max_path_length=240`
- `max_manifest_bytes=5 MB`

## Verification & Cleanup
- `verify_repository_snapshot(staging_root)` verifies manifest schema, canonical digest, included counts/bytes, per-file SHA-256, absence of symlinks/reparse points, and absence of unexpected extra files.
- `cleanup_repository_snapshot(snapshot, allowed_parent=...)` verifies prefix (`nv-snapshot-`) and parent containment before removing only the owned directory.

## Critical Limitations
- **Integrity vs. authenticity:** The manifest `integrity_digest` (SHA-256) detects accidental or partial tampering relative to the recorded manifest, but is **not** a digital signature or cryptographic authenticity guarantee. An attacker with write access to both the staged files and the manifest can recompute the digest.
- **Best-effort consistency vs. atomic snapshot:** Per-file `lstat()`/`fstat()` checks (`st_dev`, `st_ino` where non-zero, `st_size`, `st_mtime_ns`) and post-copy SHA-256 verification detect common concurrent mutations, but do **not** provide an OS-level atomic filesystem snapshot or eliminate every concurrent-writer race.
- **Hard-link policy:** Hard-linked regular files inside `source_root` are treated as ordinary regular files during staging; NEUROVERSE cannot guarantee exclusive repository ownership of a hard-linked inode across filesystems or Windows volumes.
- **Filename filtering cannot guarantee secret-free content:** Credentials embedded inside ordinary `.py`, `.js`, `.ts`, or `.json` files are not detected or removed.
- **Read-only permissions are not a sandbox:** A future trusted execution provider must independently enforce a read-only mount, network isolation, credential isolation, and resource limits.
