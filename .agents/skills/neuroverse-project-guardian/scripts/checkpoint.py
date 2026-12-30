#!/usr/bin/env python3
"""Lightweight, bounded session checkpoint & handoff generator for Project Guardian."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _io_safe import atomic_write_text  # noqa: E402
from _yaml_lite import parse_yaml_lite  # noqa: E402
from decision_ledger import load_ledger  # noqa: E402
from git_preflight import _match_secret_label, run_preflight  # noqa: E402

MAX_HANDOFF_BYTES = 16_384
MARKER_RE = re.compile(r"<!--\s*guardian-checkpoint-sha256:\s*([0-9a-f]{64})\s*-->")
HEAD_RE = re.compile(r"\*\*HEAD:\*\*\s*`([0-9a-fA-F]{7,40}|none)`")


def _body_digest(body: str) -> str:
    return hashlib.sha256(body.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _redact_user_line(text: str) -> tuple[str, bool]:
    """Redact lines matching secret heuristics so credentials are never persisted."""
    if _match_secret_label(text):
        return "[REDACTED — matched secret heuristic]", True
    return text.strip(), False


def _read_yaml_safe(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = parse_yaml_lite(path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, UnicodeDecodeError, ValueError):
        return {}


def build_handoff(
    repo: Path,
    completed: list[str] | None = None,
    checks: list[str] | None = None,
    blockers: list[str] | None = None,
    questions: list[str] | None = None,
    next_actions: list[str] | None = None,
    refs: list[str] | None = None,
) -> dict[str, Any]:
    repo = repo.resolve()
    nv = repo / ".neuroverse"
    project = _read_yaml_safe(nv / "project.yaml")
    roadmap = _read_yaml_safe(nv / "roadmap.yaml")
    state = _read_yaml_safe(nv / "current-state.yaml")

    preflight = run_preflight(repo, check_secrets=False, check_artifacts=False)
    is_git = bool(preflight.get("is_git_repo"))
    branch = str(preflight.get("branch", "unknown")) if is_git else "unknown (not a Git repo)"
    head_sha = str(preflight.get("head") or "none") if is_git else "none"
    dirty_summary = (
        f"{'DIRTY' if preflight.get('dirty') else 'CLEAN'} "
        f"(staged={len(preflight.get('staged', []))}, "
        f"unstaged={len(preflight.get('unstaged', []))}, "
        f"untracked={len(preflight.get('untracked', []))}, "
        f"conflicts={len(preflight.get('conflicts', []))})"
        if is_git
        else "unverified (not a Git repo)"
    )

    recent_decisions: list[str] = []
    ledger_path = nv / "decisions.jsonl"
    if ledger_path.is_file():
        records, _ = load_ledger(ledger_path)
        for rec in records[-5:]:
            recent_decisions.append(f"`{rec['id']}` ({rec['status']}) — {rec['topic']}")

    redacted_count = 0

    def clean_list(items: list[str] | None, fallback: list[str] | None = None) -> list[str]:
        nonlocal redacted_count
        src = items if items else (fallback or [])
        out: list[str] = []
        for raw in src:
            cleaned, was_redacted = _redact_user_line(str(raw))
            if was_redacted:
                redacted_count += 1
            if cleaned:
                out.append(cleaned)
        return out

    completed_list = clean_list(completed)
    checks_list = clean_list(checks, state.get("verified_checks") if isinstance(state.get("verified_checks"), list) else None)
    blockers_list = clean_list(blockers, state.get("blockers") if isinstance(state.get("blockers"), list) else None)
    questions_list = clean_list(questions)
    next_list = clean_list(
        next_actions,
        [state["next_step"]] if isinstance(state.get("next_step"), str) and state["next_step"] != "unknown" else None,
    )
    refs_list = clean_list(refs)

    project_name = str(project.get("name") or repo.name)
    objective = str(project.get("vision") or state.get("summary") or "unknown")
    milestone = str(roadmap.get("active_milestone") or "unknown")
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def bullets(items: list[str], empty_label: str) -> str:
        return "\n".join(f"- {item}" for item in items) if items else f"- {empty_label}"

    body_lines = [
        f"# Project Checkpoint — {project_name}",
        "",
        f"> Generated at `{timestamp}` (bounded, secret-redacted; no conversation transcript).",
        "",
        "## Verified Facts",
        f"- **Project:** {project_name}",
        f"- **Active Objective:** {objective}",
        f"- **Current Milestone:** {milestone}",
        f"- **Branch:** `{branch}`",
        f"- **HEAD:** `{head_sha}`",
        f"- **Working Tree:** {dirty_summary}",
        "",
        "### Completed Work",
        bullets(completed_list, "none recorded"),
        "",
        "### Tests Executed",
        bullets(checks_list, "unverified (none recorded in this checkpoint)"),
        "",
        "### Recent Decisions",
        bullets(recent_decisions, "none recorded"),
        "",
        "## Unverified / Open Items",
        "### Blockers",
        bullets(blockers_list, "none recorded"),
        "",
        "### Unresolved Questions",
        bullets(questions_list, "none recorded"),
        "",
        "### Recommended Next Actions",
        bullets(next_list, "unknown"),
        "",
        "### Relevant References",
        bullets(refs_list, "NEUROVERSE.md / .neuroverse/current-state.yaml (if present)"),
        "",
    ]
    body = "\n".join(body_lines)
    digest = _body_digest(body)
    content = f"{body}<!-- guardian-checkpoint-sha256: {digest} -->\n"

    encoded_size = len(content.encode("utf-8"))
    if encoded_size > MAX_HANDOFF_BYTES:
        return {
            "ok": False,
            "error": f"Generated handoff ({encoded_size} bytes) exceeds limit ({MAX_HANDOFF_BYTES} bytes)",
            "size_bytes": encoded_size,
        }

    return {
        "ok": True,
        "repo": str(repo),
        "target": str(nv / "handoff.md"),
        "branch": branch,
        "head": head_sha,
        "size_bytes": encoded_size,
        "redacted_items": redacted_count,
        "sha256": digest,
        "content": content,
    }


def _check_marker_integrity(text: str) -> str:
    """Return 'valid', 'user-modified', or 'unmanaged' for an existing handoff file."""
    match = MARKER_RE.search(text)
    if not match:
        return "unmanaged"
    body = text[: match.start()]
    trailing = text[match.end() :].strip()
    if trailing or _body_digest(body) != match.group(1):
        return "user-modified"
    return "valid"


def apply_checkpoint(payload: dict[str, Any], force: bool = False) -> dict[str, Any]:
    target = Path(payload["target"])
    if target.exists():
        if target.is_symlink() or not target.is_file():
            return {"ok": False, "action": "blocked", "note": "Target handoff path is a symlink or non-file"}
        existing = target.read_text(encoding="utf-8-sig")
        integrity = _check_marker_integrity(existing)
        if integrity == "unmanaged" and not force:
            return {
                "ok": False,
                "action": "blocked",
                "note": "Existing handoff.md appears user-maintained (missing marker); pass --force to replace.",
            }
        if integrity == "user-modified" and not force:
            return {
                "ok": False,
                "action": "blocked",
                "note": "Existing handoff.md was modified by the user; pass --force to replace.",
            }

    atomic_write_text(target, payload["content"])
    return {
        "ok": True,
        "action": "written",
        "target": str(target),
        "size_bytes": payload["size_bytes"],
        "redacted_items": payload["redacted_items"],
        "sha256": payload["sha256"],
    }


def verify_checkpoint(repo: Path) -> dict[str, Any]:
    repo = repo.resolve()
    target = repo / ".neuroverse" / "handoff.md"
    if not target.is_file():
        return {"ok": False, "status": "skipped", "target": str(target), "reason": "No handoff.md present"}
    raw = target.read_bytes()
    size = len(raw)
    warnings: list[str] = []
    errors: list[str] = []
    if size > MAX_HANDOFF_BYTES:
        errors.append(f"handoff.md ({size} bytes) exceeds limit ({MAX_HANDOFF_BYTES} bytes)")
    text = raw.decode("utf-8-sig", errors="replace")

    integrity = _check_marker_integrity(text)
    if integrity == "user-modified":
        warnings.append("handoff.md integrity marker differs from body (user-modified)")

    secret_hits = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for label in _match_secret_label(line):
            secret_hits.append({"line": lineno, "pattern": label})
    if secret_hits:
        errors.append(f"Potential secret pattern(s) found in handoff.md: {len(secret_hits)}")

    stale = False
    head_match = HEAD_RE.search(text)
    pf = run_preflight(repo, check_secrets=False, check_artifacts=False)
    if head_match and pf.get("is_git_repo") and pf.get("head"):
        recorded = head_match.group(1)
        if recorded != "none" and not str(pf["head"]).startswith(recorded) and not recorded.startswith(str(pf["head"])):
            stale = True
            warnings.append(f"handoff.md recorded HEAD {recorded[:12]}, current HEAD is {str(pf['head'])[:12]}")

    status = "failed" if errors else ("warning" if warnings else "passed")
    return {
        "ok": len(errors) == 0,
        "status": status,
        "target": str(target),
        "size_bytes": size,
        "integrity": integrity,
        "stale": stale,
        "secret_hits": secret_hits,
        "warnings": warnings,
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="Repository root path")
    parser.add_argument("--apply", action="store_true", help="Write .neuroverse/handoff.md atomically")
    parser.add_argument("--force", action="store_true", help="Overwrite user-modified handoff.md")
    parser.add_argument("--verify", action="store_true", help="Verify existing .neuroverse/handoff.md")
    parser.add_argument("--completed", action="append", default=[])
    parser.add_argument("--check", action="append", default=[], help="Executed test/check command + result")
    parser.add_argument("--blocker", action="append", default=[])
    parser.add_argument("--question", action="append", default=[])
    parser.add_argument("--next-action", action="append", default=[])
    parser.add_argument("--ref", action="append", default=[])
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    repo = Path(args.repo)
    if args.verify:
        result = verify_checkpoint(repo)
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            print(f"Checkpoint: {result['target']}")
            print(f"Status: {result['status'].upper()} | integrity={result.get('integrity', 'n/a')} | stale={result.get('stale', False)}")
            for w in result.get("warnings", []):
                print(f"WARN: {w}")
            for e in result.get("errors", []):
                print(f"ERROR: {e}")
        return 0 if result["ok"] else 1

    built = build_handoff(
        repo,
        completed=args.completed,
        checks=args.check,
        blockers=args.blocker,
        questions=args.question,
        next_actions=args.next_action,
        refs=args.ref,
    )
    if not built["ok"]:
        print(json.dumps(built) if args.json else f"ERROR: {built.get('error')}", file=sys.stderr)
        return 1

    if not args.apply:
        if args.json:
            print(json.dumps({**built, "action": "dry-run"}, indent=2))
        else:
            print(f"DRY RUN (pass --apply to write {built['target']} | {built['size_bytes']} bytes):")
            print(built["content"])
        return 0

    written = apply_checkpoint(built, force=args.force)
    if args.json:
        print(json.dumps(written, indent=2))
    else:
        print(f"Action: {written['action']} | Target: {written.get('target', built['target'])}")
        if written.get("note"):
            print(f"Note: {written['note']}")
    return 0 if written["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
