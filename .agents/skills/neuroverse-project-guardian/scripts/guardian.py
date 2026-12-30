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
SKILL_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import checkpoint as checkpoint_mod  # noqa: E402
import context_check  # noqa: E402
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
                status = "passed" if sc["ok"] else "failed"
                checks.append(
                    _make_check(
                        "scope",
                        status,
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

    # 5. Checkpoint / handoff integrity
    handoff_path = repo / ".neuroverse" / "handoff.md"
    if handoff_path.is_file():
        cp = checkpoint_mod.verify_checkpoint(repo)
        checks.append(
            _make_check(
                "checkpoint",
                cp["status"],
                f"integrity={cp.get('integrity')} stale={cp.get('stale')}",
                cp,
            )
        )
    else:
        checks.append(_make_check("checkpoint", "skipped", "No .neuroverse/handoff.md present"))

    # Overall status & next recommended action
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Run coordinated Guardian checks")
    p_check.add_argument("--repo", default=".")
    p_check.add_argument("--allowed-prefix", action="append", default=[])
    p_check.add_argument("--protected-prefix", action="append", default=[])
    p_check.add_argument("--release-check", action="store_true")
    p_check.add_argument("--json", action="store_true")

    # Pass-through subcommands keep existing script flags intact with zero duplication.
    delegates = {
        "context": context_check.main,
        "scope": scope_check.main,
        "decisions": decision_ledger.main,
        "checkpoint": checkpoint_mod.main,
        "preflight": git_preflight.main,
        "validate": validate_skill.main,
        "install": install_adapter.main,
    }
    for name in delegates:
        sub.add_parser(name, add_help=False)

    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args or raw_args[0] in ("-h", "--help"):
        parser.parse_args(raw_args)
        return 0

    cmd, rest = raw_args[0], raw_args[1:]
    if cmd == "check":
        args = parser.parse_args(raw_args)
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

    if cmd in delegates:
        return delegates[cmd](rest)

    parser.error(f"Unknown command: {cmd}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
