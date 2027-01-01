#!/usr/bin/env python3
"""Read-only Git preflight, divergence, secret/artifact, and release-readiness checks."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _io_safe import run_cmd  # noqa: E402

MAX_UNTRACKED_SCAN = 2000

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private-key-header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"(?<![A-Za-z0-9])AKIA[0-9A-Z]{16}(?![A-Za-z0-9])")),
    ("github-token", re.compile(r"(?<![A-Za-z0-9])gh[pousr]_[A-Za-z0-9_]{30,}(?![A-Za-z0-9])")),
    ("github-fine-grained-token", re.compile(r"(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{22,}(?![A-Za-z0-9])")),
    ("openai-key", re.compile(r"(?<![A-Za-z0-9])sk-(?:proj-)?[A-Za-z0-9_-]{24,}(?![A-Za-z0-9])")),
    ("bearer-token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-+/=]{8,}\b")),
    ("url-basic-auth", re.compile(r"""(?i)\b[a-z][a-z0-9+.\-]*://[^\s:@/"']+:[^\s@/"']{4,}@[^\s/"']+""")),
    (
        "generic-secret-assign",
        re.compile(
            r"""(?i)\b(?:api_key|secret_key|secret_token|access_token|auth_token|client_secret|password|passwd)\s*[:=]\s*["']([^\s"']{6,})["']"""
        ),
    ),
    (
        "generic-secret-unquoted",
        re.compile(
            r"""(?i)\b(?:api_key|secret_key|secret_token|access_token|auth_token|client_secret|password|passwd)\s*=\s*([^\s"'`,;]{8,})"""
        ),
    ),
]

_PLACEHOLDER_VALUE_RE = re.compile(
    r"""(?i)^(?:replace(?:_with_[a-z_]+|_me|_this)?|placeholder(?:_[a-z_]+)?|changeme|change_me|your_[a-z_]+|redacted|todo|x{4,}|example(?:_[a-z_]+)?|dummy(?:_[a-z_]+)?|sample(?:_[a-z_]+)?|true|false|none|null|unknown)$"""
)

_BEARER_PLACEHOLDER_RE = re.compile(
    r"""(?i)^(?:your_[a-z_]+|token|placeholder(?:_[a-z_]+)?|redacted|x{4,}|<[^>]+>)$"""
)


def _match_secret_label(line: str) -> list[str]:
    """Return matched secret pattern labels for a single line without returning raw values."""
    matched: list[str] = []
    for label, pattern in SECRET_PATTERNS:
        for m in pattern.finditer(line):
            if label in ("generic-secret-assign", "generic-secret-unquoted"):
                val = m.group(1)
                if _PLACEHOLDER_VALUE_RE.fullmatch(val):
                    continue
                # Collapse unquoted label to generic-secret-assign for backwards compatibility.
                out_label = "generic-secret-assign"
                if out_label not in matched:
                    matched.append(out_label)
                continue
            if label == "bearer-token":
                tok = m.group(0).split(None, 1)[1]
                if _BEARER_PLACEHOLDER_RE.fullmatch(tok):
                    continue
            if label not in matched:
                matched.append(label)
    return matched

ARTIFACT_SUFFIXES = (
    ".pyc",
    ".pyo",
    ".zip",
    ".tar.gz",
    ".whl",
    ".db",
    ".sqlite",
    ".sqlite3",
    ".tsbuildinfo",
    ".pem",
    ".key",
    ".p12",
    ".pfx",
)

ARTIFACT_DIR_PARTS = {
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

SENSITIVE_BASENAMES = {
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".git-credentials",
    "id_rsa",
    "id_ed25519",
}


def _git(repo: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return run_cmd(["git", "-c", "core.quotepath=false", *args], cwd=repo, timeout=15.0)


def _in_artifact_dir(rel_path: str) -> bool:
    parts = rel_path.replace("\\", "/").split("/")
    return any(part in ARTIFACT_DIR_PARTS or part.endswith(".egg-info") for part in parts[:-1])


def _is_artifact_path(rel_path: str) -> str | None:
    p = rel_path.replace("\\", "/")
    parts = p.split("/")
    name = parts[-1]
    if name in SENSITIVE_BASENAMES or (name.startswith(".env.") and name != ".env.example"):
        return f"sensitive filename: {name}"
    for part in parts[:-1]:
        if part in ARTIFACT_DIR_PARTS or part.endswith(".egg-info"):
            return f"generated artifact directory: {part}"
    low = name.lower()
    for suffix in ARTIFACT_SUFFIXES:
        if low.endswith(suffix):
            return f"generated/binary/sensitive suffix: {suffix}"
    return None


def _scan_secrets_in_text(rel_path: str, text: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label in _match_secret_label(line):
            hits.append({"path": rel_path, "line": lineno, "pattern": label})
    return hits


def _parse_porcelain_z(stdout: str) -> tuple[list[str], list[str], list[str], list[str], set[str]]:
    """Parse `git status --porcelain=v1 -uall -z` losslessly (handles spaces/Unicode/renames)."""
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    conflicts: list[str] = []
    changed_all: set[str] = set()

    entries = stdout.split("\0")
    idx = 0
    while idx < len(entries):
        entry = entries[idx]
        idx += 1
        if len(entry) < 4:
            continue
        code = entry[:2]
        path = entry[3:]
        if "R" in code or "C" in code:
            # Next NUL field is the original source path; skip it after recording destination.
            if idx < len(entries):
                idx += 1
        norm = path.replace("\\", "/")
        changed_all.add(norm)
        if code == "??":
            untracked.append(norm)
        else:
            if "U" in code or code in ("AA", "DD"):
                conflicts.append(norm)
            if code[0] != " ":
                staged.append(norm)
            if code[1] != " ":
                unstaged.append(norm)
    return staged, unstaged, untracked, conflicts, changed_all


def _scan_diff_output(diff_text: str) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    current_file = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            for label in _match_secret_label(line[1:]):
                hits.append({"path": current_file or "<diff>", "line": 0, "pattern": label})
    return hits


def run_preflight(
    repo: Path,
    check_secrets: bool = True,
    check_artifacts: bool = True,
    release_check: bool = False,
) -> dict[str, Any]:
    repo = repo.resolve()
    if not repo.exists() or not repo.is_dir():
        return {
            "repo": str(repo),
            "is_git_repo": False,
            "error": f"Path does not exist or is not a directory: {repo}",
            "ok": False,
        }

    top = _git(repo, ["rev-parse", "--show-toplevel"])
    if top.returncode != 0:
        return {
            "repo": str(repo),
            "is_git_repo": False,
            "error": top.stderr.strip() or "Not a Git repository",
            "ok": False,
        }

    root = Path(top.stdout.strip())
    branch_proc = _git(root, ["branch", "--show-current"])
    branch = branch_proc.stdout.strip()
    head_proc = _git(root, ["rev-parse", "--verify", "HEAD"])
    head_sha = head_proc.stdout.strip() if head_proc.returncode == 0 else None
    detached = bool(head_sha and not branch)
    unborn = head_sha is None

    upstream_proc = _git(root, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"])
    upstream = upstream_proc.stdout.strip() if upstream_proc.returncode == 0 else None
    ahead = 0
    behind = 0
    diverged = False
    if upstream and head_sha:
        counts = _git(root, ["rev-list", "--left-right", "--count", f"{upstream}...HEAD"])
        if counts.returncode == 0:
            parts = counts.stdout.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                behind, ahead = int(parts[0]), int(parts[1])
                diverged = ahead > 0 and behind > 0

    status_proc = _git(root, ["status", "--porcelain=v1", "-uall", "-z"])
    staged, unstaged, untracked, conflicts, changed_all = _parse_porcelain_z(status_proc.stdout)

    artifact_hits: list[dict[str, str]] = []
    secret_hits: list[dict[str, Any]] = []
    scan_truncated = False

    if check_artifacts:
        for rel in sorted(changed_all):
            reason = _is_artifact_path(rel)
            if reason:
                artifact_hits.append({"path": rel, "reason": reason})

    if check_secrets:
        if head_sha:
            diff_proc = _git(root, ["diff", "HEAD", "-U0"])
            if diff_proc.returncode == 0:
                secret_hits.extend(_scan_diff_output(diff_proc.stdout))
        else:
            # Unborn repository (no commits yet): inspect staged and unstaged diffs separately.
            for diff_args in (["diff", "--cached", "-U0"], ["diff", "-U0"]):
                diff_proc = _git(root, diff_args)
                if diff_proc.returncode == 0:
                    secret_hits.extend(_scan_diff_output(diff_proc.stdout))
        scanned = 0
        for rel in sorted(untracked):
            if _in_artifact_dir(rel):
                # Already reported in artifact_hits; avoid stalling on node_modules/build trees.
                continue
            if scanned >= MAX_UNTRACKED_SCAN:
                scan_truncated = True
                break
            scanned += 1
            fpath = root / rel
            try:
                if fpath.is_symlink():
                    continue
                resolved = fpath.resolve()
                resolved.relative_to(root.resolve())
                if not resolved.is_file() or resolved.stat().st_size > 256_000:
                    continue
                content = resolved.read_text(encoding="utf-8")
            except (OSError, ValueError, UnicodeDecodeError):
                continue
            secret_hits.extend(_scan_secrets_in_text(rel, content))

    dirty = bool(staged or unstaged or untracked or conflicts)
    warnings: list[str] = []
    if unborn:
        warnings.append("Repository has no commits yet (unborn HEAD)")
    if detached:
        warnings.append("HEAD is detached")
    if diverged:
        warnings.append(f"Branch diverged from {upstream}: ahead {ahead}, behind {behind}")
    elif behind > 0:
        warnings.append(f"Branch is behind {upstream} by {behind} commit(s)")
    if conflicts:
        warnings.append(f"Merge conflicts present: {len(conflicts)} file(s)")
    if artifact_hits:
        warnings.append(f"Artifact/sensitive filenames detected: {len(artifact_hits)}")
    if secret_hits:
        warnings.append(f"Potential secret patterns detected: {len(secret_hits)}")
    if scan_truncated:
        warnings.append(f"Untracked secret scan capped at {MAX_UNTRACKED_SCAN} files")

    release_ready: bool | None = None
    release_blockers: list[str] = []
    if release_check:
        if unborn:
            release_blockers.append("repository has no commits yet")
        if dirty:
            release_blockers.append("working tree is dirty")
        if detached:
            release_blockers.append("HEAD is detached")
        if behind > 0:
            release_blockers.append(f"branch is behind {upstream} by {behind} commit(s)")
        if conflicts:
            release_blockers.append("unresolved merge conflicts")
        if artifact_hits:
            release_blockers.append("artifact/sensitive files present")
        if secret_hits:
            release_blockers.append("potential secrets detected")
        release_ready = len(release_blockers) == 0

    return {
        "repo": str(root),
        "is_git_repo": True,
        "branch": branch or ("(unborn)" if unborn else "(detached)"),
        "head": head_sha,
        "unborn": unborn,
        "detached": detached,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "diverged": diverged,
        "dirty": dirty,
        "staged": sorted(staged),
        "unstaged": sorted(unstaged),
        "untracked": sorted(untracked),
        "conflicts": sorted(conflicts),
        "changed_files": sorted(changed_all),
        "artifact_hits": artifact_hits,
        "secret_hits": secret_hits,
        "warnings": warnings,
        "release_ready": release_ready,
        "release_blockers": release_blockers,
        "ok": len(conflicts) == 0 and len(secret_hits) == 0,
    }


def _print_text(res: dict[str, Any]) -> None:
    if not res.get("is_git_repo"):
        print(f"ERROR: {res.get('error')}")
        return
    print(f"Repo: {res['repo']}")
    print(f"Branch: {res['branch']} @ {(res['head'] or 'none')[:12]}")
    if res["upstream"]:
        print(f"Upstream: {res['upstream']} (ahead {res['ahead']}, behind {res['behind']})")
    else:
        print("Upstream: none")
    print(
        f"Working tree: {'DIRTY' if res['dirty'] else 'CLEAN'} "
        f"(staged={len(res['staged'])}, unstaged={len(res['unstaged'])}, "
        f"untracked={len(res['untracked'])}, conflicts={len(res['conflicts'])})"
    )
    for hit in res["artifact_hits"]:
        print(f"ARTIFACT: {hit['path']} ({hit['reason']})")
    for hit in res["secret_hits"]:
        loc = f":{hit['line']}" if hit["line"] else ""
        print(f"SECRET-HINT: {hit['path']}{loc} ({hit['pattern']})")
    for warn in res["warnings"]:
        print(f"WARN: {warn}")
    if res["release_ready"] is not None:
        print(f"Release ready: {'YES' if res['release_ready'] else 'NO'}")
        for blocker in res["release_blockers"]:
            print(f"  BLOCKER: {blocker}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Path inside target Git repository")
    parser.add_argument("--no-secrets", action="store_true", help="Skip secret heuristic scan")
    parser.add_argument("--no-artifacts", action="store_true", help="Skip artifact filename scan")
    parser.add_argument("--release-check", action="store_true", help="Evaluate release readiness")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    result = run_preflight(
        Path(args.repo),
        check_secrets=not args.no_secrets,
        check_artifacts=not args.no_artifacts,
        release_check=args.release_check,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_text(result)
    if not result.get("ok"):
        return 1
    if args.release_check and result.get("release_ready") is False:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
