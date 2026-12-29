#!/usr/bin/env python3
"""Read-only inspector for Project Guardian context files (NEUROVERSE.md and .neuroverse/*)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _yaml_lite import parse_yaml_lite  # noqa: E402
from decision_ledger import load_ledger  # noqa: E402

SCHEMA_REQUIREMENTS: dict[str, list[str]] = {
    "project.yaml": ["schema_version", "name"],
    "roadmap.yaml": ["schema_version", "active_milestone"],
    "constraints.yaml": ["schema_version"],
    "current-state.yaml": ["schema_version", "updated_at", "summary"],
    "permissions.yaml": ["schema_version"],
    "backlog.yaml": ["schema_version", "items"],
}

STRING_REQUIRED_KEYS: dict[str, list[str]] = {
    "project.yaml": ["schema_version", "name"],
    "roadmap.yaml": ["schema_version", "active_milestone"],
    "constraints.yaml": ["schema_version"],
    "current-state.yaml": ["schema_version", "updated_at", "summary"],
    "permissions.yaml": ["schema_version"],
    "backlog.yaml": ["schema_version"],
}

KNOWN_PERMISSION_KEYS = {
    "schema_version",
    "read_only_git",
    "commit",
    "push",
    "merge",
    "rebase",
    "reset",
    "clean",
    "branch_delete",
    "tag",
    "release_publish",
    "force_push",
    "discard_uncommitted",
}

ALLOWED_POLICY_VALUES = {"allow", "confirm", "deny"}


def _count_sentinels(value: Any) -> tuple[int, int]:
    """Return (unknown_count, unverified_count) recursively."""
    unknowns = 0
    unverified = 0
    if isinstance(value, str):
        low = value.strip().lower()
        if low == "unknown":
            unknowns += 1
        elif low == "unverified":
            unverified += 1
    elif isinstance(value, list):
        for item in value:
            u, uv = _count_sentinels(item)
            unknowns += u
            unverified += uv
    elif isinstance(value, dict):
        for item in value.values():
            u, uv = _count_sentinels(item)
            unknowns += u
            unverified += uv
    return unknowns, unverified


def _is_git_ignored(repo: Path, rel_path: str) -> bool:
    try:
        proc = subprocess.run(
            ["git", "check-ignore", "-q", rel_path],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def inspect_context(repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    if not repo.exists():
        return {
            "repo": str(repo),
            "errors": [f"Repository path does not exist: {repo}"],
            "warnings": [],
            "ok": False,
        }
    if not repo.is_dir():
        return {
            "repo": str(repo),
            "errors": [f"Repository path is not a directory: {repo}"],
            "warnings": [],
            "ok": False,
        }

    nv_md = repo / "NEUROVERSE.md"
    nv_dir = repo / ".neuroverse"

    present_files: list[str] = []
    missing_files: list[str] = []
    other_entries: list[str] = []
    errors: list[str] = []
    warnings: list[str] = []
    unknown_count = 0
    unverified_count = 0
    ignored_paths: list[str] = []

    if nv_md.is_file():
        present_files.append("NEUROVERSE.md")
        if _is_git_ignored(repo, "NEUROVERSE.md"):
            ignored_paths.append("NEUROVERSE.md")
            warnings.append("NEUROVERSE.md is ignored by .gitignore")
    else:
        missing_files.append("NEUROVERSE.md")

    if nv_dir.is_dir():
        if _is_git_ignored(repo, ".neuroverse/"):
            ignored_paths.append(".neuroverse/")
            warnings.append(
                ".neuroverse/ is gitignored (may coexist with local runtime state like history.db)"
            )
        known_names = set(SCHEMA_REQUIREMENTS) | {"decisions.jsonl"}
        for child in sorted(nv_dir.iterdir()):
            if child.name not in known_names:
                other_entries.append(f".neuroverse/{child.name}")
    else:
        warnings.append(".neuroverse/ directory does not exist (zero-config mode)")

    for filename, required_keys in SCHEMA_REQUIREMENTS.items():
        path = nv_dir / filename
        rel = f".neuroverse/{filename}"
        if not path.is_file():
            missing_files.append(rel)
            continue
        present_files.append(rel)
        if _is_git_ignored(repo, rel):
            ignored_paths.append(rel)
        try:
            data = parse_yaml_lite(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            errors.append(f"{rel}: parse error: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"{rel}: root document must be a mapping")
            continue
        for key in required_keys:
            if key not in data:
                errors.append(f"{rel}: missing required key '{key}'")
        for key in STRING_REQUIRED_KEYS.get(filename, []):
            if key in data and not isinstance(data[key], str):
                errors.append(f"{rel}: key '{key}' must be a string, got {type(data[key]).__name__}")
        if filename == "permissions.yaml":
            for key, val in data.items():
                if key == "schema_version":
                    continue
                if key not in KNOWN_PERMISSION_KEYS:
                    warnings.append(f"{rel}: unknown permission key '{key}'")
                if val not in ALLOWED_POLICY_VALUES:
                    errors.append(
                        f"{rel}: policy '{key}' must be one of {sorted(ALLOWED_POLICY_VALUES)}, "
                        f"got {val!r}"
                    )
                elif key in ("force_push", "discard_uncommitted") and val == "allow":
                    warnings.append(f"{rel}: high-risk policy '{key}' is set to 'allow'")
        if filename == "backlog.yaml" and "items" in data and not isinstance(data["items"], list):
            errors.append(f"{rel}: 'items' must be a list")
        u, uv = _count_sentinels(data)
        unknown_count += u
        unverified_count += uv

    ledger_path = nv_dir / "decisions.jsonl"
    ledger_count = 0
    if ledger_path.is_file():
        present_files.append(".neuroverse/decisions.jsonl")
        if _is_git_ignored(repo, ".neuroverse/decisions.jsonl"):
            ignored_paths.append(".neuroverse/decisions.jsonl")
        records, ledger_errors = load_ledger(ledger_path)
        ledger_count = len(records)
        for err in ledger_errors:
            errors.append(f".neuroverse/decisions.jsonl: {err}")
        for rec in records:
            u, uv = _count_sentinels(rec)
            unknown_count += u
            unverified_count += uv
    else:
        missing_files.append(".neuroverse/decisions.jsonl")

    if len(present_files) == 0:
        tier = "0 (zero-config)"
    elif "NEUROVERSE.md" in present_files and all(
        f in present_files
        for f in (
            ".neuroverse/project.yaml",
            ".neuroverse/roadmap.yaml",
            ".neuroverse/constraints.yaml",
        )
    ):
        tier = "2 (standard)"
    else:
        tier = "1 (minimal/partial)"

    return {
        "repo": str(repo),
        "adoption_tier": tier,
        "present": present_files,
        "missing": missing_files,
        "other_neuroverse_entries": other_entries,
        "ignored_paths": sorted(set(ignored_paths)),
        "decision_count": ledger_count,
        "unknown_markers": unknown_count,
        "unverified_markers": unverified_count,
        "warnings": warnings,
        "errors": errors,
        "ok": len(errors) == 0,
    }


def _print_text(result: dict[str, Any]) -> None:
    print(f"Repo: {result['repo']}")
    if "adoption_tier" in result:
        print(f"Adoption tier: {result['adoption_tier']}")
        print(f"Present ({len(result['present'])}): {', '.join(result['present']) or 'none'}")
        print(f"Missing ({len(result['missing'])}): {', '.join(result['missing']) or 'none'}")
        if result["other_neuroverse_entries"]:
            print(f"Other .neuroverse entries: {', '.join(result['other_neuroverse_entries'])}")
        print(
            f"Decisions: {result['decision_count']} | "
            f"unknown markers: {result['unknown_markers']} | "
            f"unverified markers: {result['unverified_markers']}"
        )
    for warn in result.get("warnings", []):
        print(f"WARN: {warn}")
    for err in result.get("errors", []):
        print(f"ERROR: {err}")
    print(f"Status: {'OK' if result['ok'] else 'ERRORS'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Path to repository root (default: .)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    result = inspect_context(Path(args.repo))
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_text(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
