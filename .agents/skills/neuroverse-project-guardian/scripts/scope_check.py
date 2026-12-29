#!/usr/bin/env python3
"""Deterministic changed-file scope checker for Project Guardian."""

from __future__ import annotations

import argparse
import json
import posixpath
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from git_preflight import run_preflight  # noqa: E402

_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def _norm_path(raw: str) -> tuple[str, bool]:
    """Normalize repo-relative path; return (normalized, escapes_repo)."""
    p = raw.replace("\\", "/")
    if p.startswith("/") or _DRIVE_RE.match(p):
        return p, True
    while p.startswith("./"):
        p = p[2:]
    normalized = posixpath.normpath(p)
    if normalized == ".." or normalized.startswith("../") or normalized.startswith("/"):
        return normalized, True
    return normalized, False


def _norm_prefix(prefix: str) -> str:
    p = prefix.replace("\\", "/")
    if p.startswith("/") or _DRIVE_RE.match(p):
        raise ValueError(f"Absolute path is not allowed in prefix: {prefix!r}")
    while p.startswith("./"):
        p = p[2:]
    p = p.rstrip("/")
    if not p or p == ".":
        return ""
    if ".." in p.split("/"):
        raise ValueError(f"Path traversal ('..') is not allowed in prefix: {prefix!r}")
    return p


def _matches_prefix(path: str, prefix: str, case_insensitive: bool = False) -> bool:
    left = path.lower() if case_insensitive else path
    right = prefix.lower() if case_insensitive else prefix
    if not right:
        return False
    return left == right or left.startswith(right + "/")


def _symlink_escapes_repo(repo_root: Path, rel_path: str) -> bool:
    candidate = repo_root / rel_path
    try:
        if not candidate.is_symlink():
            return False
        candidate.resolve().relative_to(repo_root.resolve())
        return False
    except ValueError:
        return True
    except OSError:
        return False


def check_scope(
    changed_files: list[str],
    allowed_prefixes: list[str],
    protected_prefixes: list[str],
    case_insensitive: bool = False,
    repo_root: Path | None = None,
) -> dict[str, Any]:
    allowed = [_norm_prefix(p) for p in allowed_prefixes]
    protected = [_norm_prefix(p) for p in protected_prefixes]
    if any(not p for p in allowed):
        raise ValueError("Allowed prefix must not be empty or '.'")
    if any(not p for p in protected):
        raise ValueError("Protected prefix must not be empty or '.'")

    seen: set[str] = set()
    in_scope: list[str] = []
    out_of_scope: list[str] = []
    protected_touched: list[str] = []
    escaping_paths: list[str] = []

    for raw in changed_files:
        path, escapes = _norm_path(raw)
        if path in seen:
            continue
        seen.add(path)
        if escapes or (repo_root is not None and _symlink_escapes_repo(repo_root, path)):
            escaping_paths.append(path)
            out_of_scope.append(path)
            continue
        if any(_matches_prefix(path, p, case_insensitive) for p in protected):
            protected_touched.append(path)
        if allowed:
            if any(_matches_prefix(path, p, case_insensitive) for p in allowed):
                in_scope.append(path)
            else:
                out_of_scope.append(path)
        else:
            in_scope.append(path)

    ok = len(out_of_scope) == 0 and len(protected_touched) == 0 and len(escaping_paths) == 0
    return {
        "changed_count": len(seen),
        "allowed_prefixes": allowed,
        "protected_prefixes": protected,
        "case_insensitive": case_insensitive,
        "in_scope": sorted(in_scope),
        "out_of_scope": sorted(out_of_scope),
        "protected_touched": sorted(protected_touched),
        "escaping_paths": sorted(escaping_paths),
        "ok": ok,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Path inside target Git repository")
    parser.add_argument(
        "--allowed-prefix",
        action="append",
        default=[],
        help="Allowed changed-file prefix (repeatable)",
    )
    parser.add_argument(
        "--protected-prefix",
        action="append",
        default=[],
        help="Protected path prefix that must not be modified (repeatable)",
    )
    parser.add_argument(
        "--case-insensitive",
        action="store_true",
        help="Match prefixes case-insensitively (useful on Windows)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    preflight = run_preflight(Path(args.repo), check_secrets=False, check_artifacts=False)
    if not preflight.get("is_git_repo"):
        print(json.dumps(preflight) if args.json else f"ERROR: {preflight.get('error')}")
        return 1

    try:
        result = check_scope(
            preflight["changed_files"],
            allowed_prefixes=args.allowed_prefix,
            protected_prefixes=args.protected_prefix,
            case_insensitive=args.case_insensitive,
            repo_root=Path(preflight["repo"]),
        )
    except ValueError as exc:
        err = {"ok": False, "error": str(exc)}
        print(json.dumps(err) if args.json else f"ERROR: {exc}")
        return 1

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Changed files: {result['changed_count']}")
        print(f"In scope: {len(result['in_scope'])}")
        if result["out_of_scope"]:
            print("OUT-OF-SCOPE:")
            for p in result["out_of_scope"]:
                print(f"  - {p}")
        if result["protected_touched"]:
            print("PROTECTED TOUCHED:")
            for p in result["protected_touched"]:
                print(f"  - {p}")
        if result["escaping_paths"]:
            print("ESCAPING PATHS:")
            for p in result["escaping_paths"]:
                print(f"  - {p}")
        print(f"Status: {'OK' if result['ok'] else 'SCOPE-VIOLATION'}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
