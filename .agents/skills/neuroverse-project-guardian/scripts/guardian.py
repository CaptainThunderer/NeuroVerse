#!/usr/bin/env python3
"""Unified CLI coordinator for NEUROVERSE Project Guardian (stdlib only).

Delegates directly to existing standalone scripts without duplicating their logic.
Emits standardized statuses: passed | failed | warning | skipped | unverified.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import checkpoint as checkpoint_mod  # noqa: E402
import context_check  # noqa: E402
import continuity  # noqa: E402
import decision_ledger  # noqa: E402
import git_preflight  # noqa: E402
import install_adapter  # noqa: E402
import scope_check  # noqa: E402
import validate_skill  # noqa: E402


def _make_check(name: str, status: str, evidence: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"check": name, "status": status, "evidence": evidence, "details": details or {}}


def run_unified_check(
    repo: Path,
    allowed_prefixes: list[str] | None = None,
    protected_prefixes: list[str] | None = None,
    release_check: bool = False,
) -> dict[str, Any]:
    repo = repo.resolve()
    checks: list[dict[str, Any]] = []

    # 1. Context check
    ctx = context_check.inspect_context(repo)
    if not ctx["ok"]:
        checks.append(_make_check("context", "failed", "; ".join(ctx.get("errors", [])), ctx))
    elif ctx.get("warnings"):
        checks.append(
            _make_check("context", "warning", f"tier={ctx.get('adoption_tier')}; {len(ctx['warnings'])} warning(s)", ctx)
        )
    else:
        checks.append(_make_check("context", "passed", f"tier={ctx.get('adoption_tier')}", ctx))

    # 2. Git preflight
    pf = git_preflight.run_preflight(repo, release_check=release_check)
    if not pf.get("is_git_repo"):
        checks.append(_make_check("preflight", "failed", str(pf.get("error", "Not a Git repo")), pf))
    elif not pf.get("ok") or (release_check and pf.get("release_ready") is False):
        checks.append(
            _make_check(
                "preflight",
                "failed",
                f"branch={pf['branch']} dirty={pf['dirty']} secrets={len(pf['secret_hits'])} conflicts={len(pf['conflicts'])}",
                pf,
            )
        )
    elif pf.get("warnings"):
        checks.append(
            _make_check("preflight", "warning", f"branch={pf['branch']}; {len(pf['warnings'])} warning(s)", pf)
        )
    else:
        checks.append(_make_check("preflight", "passed", f"branch={pf['branch']} clean", pf))

    # 3. Scope check (only when prefixes supplied)
    if allowed_prefixes or protected_prefixes:
        if pf.get("is_git_repo"):
            try:
                sc = scope_check.check_scope(
                    pf["changed_files"],
                    allowed_prefixes=allowed_prefixes or [],
                    protected_prefixes=protected_prefixes or [],
                    repo_root=Path(pf["repo"]),
                )
                checks.append(
                    _make_check(
                        "scope",
                        "passed" if sc["ok"] else "failed",
                        f"in={len(sc['in_scope'])} out={len(sc['out_of_scope'])} protected={len(sc['protected_touched'])} escaping={len(sc['escaping_paths'])}",
                        sc,
                    )
                )
            except ValueError as exc:
                checks.append(_make_check("scope", "failed", str(exc)))
        else:
            checks.append(_make_check("scope", "skipped", "Not a Git repository"))
    else:
        checks.append(_make_check("scope", "skipped", "No --allowed-prefix or --protected-prefix provided"))

    # 4. Decision ledger integrity
    ledger_path = repo / ".neuroverse" / "decisions.jsonl"
    if ledger_path.is_file():
        records, errors = decision_ledger.load_ledger(ledger_path)
        checks.append(
            _make_check(
                "decisions",
                "failed" if errors else "passed",
                f"{len(records)} record(s), {len(errors)} error(s)",
                {"count": len(records), "errors": errors},
            )
        )
    else:
        checks.append(_make_check("decisions", "skipped", "No .neuroverse/decisions.jsonl present"))

    # 5. Continuity / checkpoint integrity (.neuroverse/guardian/ or legacy handoff.md)
    if continuity.guardian_dir(repo).is_dir():
        cv = continuity.verify_continuity(repo)
        checks.append(
            _make_check(
                "continuity",
                cv["status"],
                f"cp={cv.get('checkpoint_id') or 'none'} rev={cv.get('revision') or 0} warnings={len(cv.get('warnings', []))}",
                cv,
            )
        )
    elif (repo / ".neuroverse" / "handoff.md").is_file():
        cp = checkpoint_mod.verify_checkpoint(repo)
        checks.append(
            _make_check("checkpoint", cp["status"], f"integrity={cp.get('integrity')} stale={cp.get('stale')}", cp)
        )
    else:
        checks.append(_make_check("continuity", "skipped", "No .neuroverse/guardian/ or handoff.md present"))

    statuses = [c["status"] for c in checks]
    if "failed" in statuses:
        overall = "failed"
        failed_names = [c["check"] for c in checks if c["status"] == "failed"]
        next_action = f"Resolve failed check(s): {', '.join(failed_names)}"
        exit_code = 1
    elif "warning" in statuses:
        overall = "warning"
        warn_names = [c["check"] for c in checks if c["status"] == "warning"]
        next_action = f"Review warning(s): {', '.join(warn_names)}"
        exit_code = 0
    else:
        overall = "passed"
        next_action = "Ready to proceed with scoped implementation or review."
        exit_code = 0

    return {
        "repo": str(repo),
        "overall_status": overall,
        "exit_code": exit_code,
        "checks": checks,
        "next_action": next_action,
    }


def _print_check_text(result: dict[str, Any]) -> None:
    print(f"Guardian Check: {result['repo']}")
    print(f"Overall: {result['overall_status'].upper()} (exit {result['exit_code']})")
    for c in result["checks"]:
        print(f"  - [{c['status'].upper():10}] {c['check']}: {c['evidence']}")
    print(f"Next action: {result['next_action']}")


def _print_resume_markdown(res: dict[str, Any]) -> None:
    if not res.get("ok"):
        print(f"# Resume Unavailable ({res.get('status', 'failed').upper()})")
        print(f"- **Reason:** {res.get('reason')}")
        for w in res.get("warnings", []):
            print(f"- **Warning:** {w}")
        print(f"- **Fallback:** {res.get('fallback')}")
        return
    print(f"# Resume — {res.get('project')} (`{res['checkpoint_id']}`, rev `{res['revision']}`)")
    print(f"- **Status:** {res['status'].upper()} | **Task:** `{res['task_id']}` | **Milestone:** {res.get('milestone')}")
    print(f"- **Goal:** {res.get('goal')}")
    print(f"- **Recorded by:** `{res.get('recorded_by')}` | **Prev:** `{res.get('prev_checkpoint') or 'none'}`")
    print(f"- **Exact Next Action:** {res.get('next_action')}")
    if res.get("drift"):
        print("\n## State Drift Since Checkpoint")
        for d in res["drift"]:
            print(f"- WARNING: {d}")
    if res.get("warnings"):
        print("\n## Recovery Warnings")
        for w in res["warnings"]:
            print(f"- WARNING: {w}")
    if res.get("completed_items"):
        print("\n## Completed (Do Not Repeat)")
        for item in res["completed_items"]:
            print(f"- {item}")
    if res.get("unfinished_items"):
        print("\n## Unfinished")
        for item in res["unfinished_items"]:
            print(f"- {item}")
    if res.get("decision_refs"):
        print("\n## Decisions Referenced")
        for d in res["decision_refs"]:
            print(f"- `{d['id']}` ({d['status']}) — {d['topic']}")
    if res.get("files_to_read"):
        missing = set(res.get("missing_files", []))
        print("\n## Minimal Files to Read")
        for f in res["files_to_read"]:
            suffix = " *(MISSING)*" if f in missing else ""
            print(f"- `{f}`{suffix}")


def _handle_resume(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="guardian resume")
    p.add_argument("--repo", default=".")
    p.add_argument("--agent", default=None, help="Incoming agent name (e.g., codex, antigravity)")
    p.add_argument("--takeover", action="store_true", help="Transfer advisory session ownership to --agent")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    res = continuity.resume_from_continuity(Path(args.repo), agent=args.agent, takeover=args.takeover)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        _print_resume_markdown(res)
    return 0 if res.get("ok") else 1


def _handle_checkpoint(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="guardian checkpoint")
    p.add_argument("--repo", default=".")
    p.add_argument("--agent", default="unknown")
    p.add_argument("--task-id", default=None)
    p.add_argument("--goal", default=None)
    p.add_argument("--criteria", action="append", default=[])
    p.add_argument("--milestone", default=None)
    p.add_argument("--completed", action="append", default=[])
    p.add_argument("--unfinished", action="append", default=[])
    p.add_argument("--modified", action="append", default=[], help="path:short reason (repeatable)")
    p.add_argument("--test", action="append", default=[], help="cmd => outcome (repeatable)")
    p.add_argument("--blocker", action="append", default=[])
    p.add_argument("--question", action="append", default=[])
    p.add_argument("--next-action", default=None)
    p.add_argument("--ref", action="append", default=[], help="Minimal file path for next agent to read")
    p.add_argument("--expected-revision", type=int, default=None, help="CAS expected current revision")
    p.add_argument("--apply", action="store_true", help="Persist checkpoint under .neuroverse/guardian/")
    p.add_argument("--force-handoff", action="store_true", help="Overwrite user-edited handoff.md")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    res = continuity.create_checkpoint(
        Path(args.repo),
        agent=args.agent,
        task_id=args.task_id,
        goal=args.goal,
        acceptance_criteria=args.criteria,
        milestone=args.milestone,
        completed=args.completed,
        unfinished=args.unfinished,
        modified=args.modified,
        tests=args.test,
        blockers=args.blocker,
        questions=args.question,
        next_action=args.next_action,
        relevant_files=args.ref,
        expected_revision=args.expected_revision,
        apply=args.apply,
        force_handoff=args.force_handoff,
    )
    if args.json:
        print(json.dumps(res, indent=2))
    elif res.get("action") == "dry-run":
        cp = res["checkpoint"]
        print(f"DRY RUN — {cp['checkpoint_id']} (rev {cp['revision']}, prev {cp['prev_checkpoint'] or 'none'}, redacted={res['redacted_items']})")
        print(res["handoff_markdown"])
    else:
        print(f"Action: {res.get('action')} | cp={res.get('checkpoint_id', 'n/a')} rev={res.get('revision', res.get('current_revision', 'n/a'))}")
        if res.get("note"):
            print(f"Note: {res['note']}")
    return 0 if res.get("ok") else 1


def _handle_handoff(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="guardian handoff")
    p.add_argument("--repo", default=".")
    p.add_argument("--apply", action="store_true", help="Write/refresh .neuroverse/guardian/handoff.md")
    p.add_argument("--force", action="store_true", help="Overwrite user-edited handoff.md")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    gdir = continuity.guardian_dir(Path(args.repo))
    valid, warnings, hard_errors = continuity._scan_all_snapshots(gdir)
    if not valid:
        err = {"ok": False, "status": "failed", "reason": "No valid checkpoint found", "warnings": warnings, "errors": hard_errors}
        print(json.dumps(err, indent=2) if args.json else f"ERROR: {err['reason']}")
        return 1
    cp = valid[-1]
    md = continuity.render_handoff_markdown(cp)
    if args.apply:
        ok, info = continuity._write_handoff_safe(gdir, md, force=args.force)
        out = {"ok": ok, "action": "written" if ok else "blocked", "target": info, "checkpoint_id": cp["checkpoint_id"], "warnings": warnings}
        print(json.dumps(out, indent=2) if args.json else f"Action: {out['action']} | {info}")
        return 0 if ok else 1
    if args.json:
        print(json.dumps({"ok": True, "checkpoint_id": cp["checkpoint_id"], "markdown": md, "warnings": warnings}, indent=2))
    else:
        print(md)
    return 0


def _handle_recover(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="guardian recover")
    p.add_argument("--repo", default=".")
    p.add_argument("--apply", action="store_true", help="Rebuild derived index.json, state.json, and handoff.md")
    p.add_argument("--force-handoff", action="store_true", help="Overwrite user-edited handoff.md")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    res = continuity.recover_continuity(Path(args.repo), apply=args.apply, force_handoff=args.force_handoff)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Recover Action: {res.get('action')}")
        if res.get("recovered_checkpoint"):
            print(f"Latest valid snapshot: {res['recovered_checkpoint']} (rev {res['recovered_revision']}, {res.get('valid_snapshot_count')} valid)")
        if res.get("note"):
            print(f"Note: {res['note']}")
        for e in res.get("errors", []):
            print(f"  ERROR: {e}")
        for w in res.get("warnings", []):
            print(f"  WARN: {w}")
    return 0 if res.get("ok") else 1


def _handle_verify(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="guardian verify")
    p.add_argument("--repo", default=".")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    res = continuity.verify_continuity(Path(args.repo))
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"Continuity Verify: {res['status'].upper()} (cp={res.get('checkpoint_id') or 'none'}, rev={res.get('revision') or 0})")
        for w in res.get("warnings", []):
            print(f"  WARN: {w}")
        for e in res.get("errors", []):
            print(f"  ERROR: {e}")
    return 0 if res.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("check", "resume", "checkpoint", "handoff", "verify", "recover", "context", "scope", "decisions", "preflight", "validate", "install"):
        sub.add_parser(name, add_help=False)

    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] in ("-h", "--help"):
        parser.parse_args(raw_args)
        return 0

    cmd, rest = raw_args[0], raw_args[1:]
    if cmd == "check":
        p_check = argparse.ArgumentParser(prog="guardian check")
        p_check.add_argument("--repo", default=".")
        p_check.add_argument("--allowed-prefix", action="append", default=[])
        p_check.add_argument("--protected-prefix", action="append", default=[])
        p_check.add_argument("--release-check", action="store_true")
        p_check.add_argument("--json", action="store_true")
        args = p_check.parse_args(rest)
        result = run_unified_check(
            Path(args.repo),
            allowed_prefixes=args.allowed_prefix,
            protected_prefixes=args.protected_prefix,
            release_check=args.release_check,
        )
        if args.json:
            print(json.dumps(result, indent=2))
        else:
            _print_check_text(result)
        return result["exit_code"]

    handlers = {
        "resume": _handle_resume,
        "checkpoint": _handle_checkpoint,
        "handoff": _handle_handoff,
        "verify": _handle_verify,
        "recover": _handle_recover,
        "context": context_check.main,
        "scope": scope_check.main,
        "decisions": decision_ledger.main,
        "preflight": git_preflight.main,
        "validate": validate_skill.main,
        "install": install_adapter.main,
    }
    if cmd in handlers:
        return handlers[cmd](rest)

    parser.error(f"Unknown command: {cmd}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
