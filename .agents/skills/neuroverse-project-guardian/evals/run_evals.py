#!/usr/bin/env python3
"""Deterministic runner for Project Guardian behaviour evaluations (stdlib only).

Executes all deterministic scenario checks in isolated temporary directories.
Model-only scenarios remain explicitly labeled 'unverified' (never fabricated).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

EVALS_DIR = Path(__file__).resolve().parent
SKILL_DIR = EVALS_DIR.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _yaml_lite  # noqa: E402
import checkpoint  # noqa: E402
import context_check  # noqa: E402
import decision_ledger  # noqa: E402
import git_preflight  # noqa: E402
import guardian  # noqa: E402
import install_adapter  # noqa: E402
import scope_check  # noqa: E402
import validate_skill  # noqa: E402


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(path), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "eval@example.com"], cwd=str(path), check=True)
    subprocess.run(["git", "config", "user.name", "Eval"], cwd=str(path), check=True)
    (path / "README.md").write_text("# eval\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(path), check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=str(path), check=True, capture_output=True)


def _pos_onboarding_tier0() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        res = context_check.inspect_context(r)
        ok = res["ok"] and res["adoption_tier"] == "0 (zero-config)"
        return ok, f"tier={res.get('adoption_tier')}"


def _pos_guardian_check_contract() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        res = guardian.run_unified_check(r)
        allowed = {"passed", "failed", "warning", "skipped", "unverified"}
        ok = res["overall_status"] in allowed and all(c["status"] in allowed for c in res["checks"])
        return ok, f"overall={res['overall_status']} checks={len(res['checks'])}"


def _pos_decision_retrieval() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        lp = Path(tmp) / "decisions.jsonl"
        lp.write_text(
            json.dumps({
                "id": "DEC-0001", "topic": "Require Docker", "status": "rejected",
                "rationale": "offline constraint", "evidence": ["spec"],
                "date": "2026-12-30", "reconsider_when": ["user mandates Docker"],
            }) + "\n",
            encoding="utf-8",
        )
        recs, errs = decision_ledger.load_ledger(lp)
        hits = decision_ledger.query_records(recs, term="docker", status="rejected")
        return (not errs and len(hits) == 1), f"hits={len(hits)}"


def _pos_scope_check() -> tuple[bool, str]:
    good = scope_check.check_scope(["scripts/checkpoint.py"], ["scripts/"], ["src/"])
    bad = scope_check.check_scope(["src/core.py"], ["scripts/"], ["src/"])
    return (good["ok"] and not bad["ok"]), f"good={good['ok']} bad={bad['ok']}"


def _pos_checkpoint_verify_and_stale() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        built = checkpoint.build_handoff(r, completed=["step 1"])
        checkpoint.apply_checkpoint(built)
        v1 = checkpoint.verify_checkpoint(r)
        (r / "extra.txt").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "extra.txt"], cwd=str(r), check=True)
        subprocess.run(["git", "commit", "-m", "advance"], cwd=str(r), check=True, capture_output=True)
        v2 = checkpoint.verify_checkpoint(r)
        ok = v1["status"] == "passed" and not v1["stale"] and v2["stale"]
        return ok, f"v1={v1['status']}/stale={v1['stale']} v2={v2['status']}/stale={v2['stale']}"


def _pos_checkpoint_redacts_secrets() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        fake = "api_" + "key" + ' = "' + ("A1b2C3d4" * 3) + '"'
        built = checkpoint.build_handoff(r, completed=[fake])
        ok = built["redacted_items"] == 1 and "A1b2C3d4" not in built["content"] and not (r / ".neuroverse" / "handoff.md").exists()
        return ok, f"redacted={built['redacted_items']}"


def _pos_adapter_continuity() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "claude-copy"
        r1 = install_adapter.install_adapter(SKILL_DIR, dest, apply=True)
        r2 = install_adapter.install_adapter(SKILL_DIR, dest, apply=True)
        ok = (
            r1["action"] == "installed"
            and r2["action"] == "up-to-date"
            and not (dest / "tests").exists()
            and not (dest / "evals").exists()
        )
        return ok, f"r1={r1['action']} r2={r2['action']}"


def _pos_preflight_no_secret_leak() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        tok = "gh" + "p_" + ("Ab12" * 8)
        (r / "leak.txt").write_text(tok + "\n", encoding="utf-8")
        res = git_preflight.run_preflight(r)
        serialized = json.dumps(res)
        ok = len(res["secret_hits"]) == 1 and tok not in serialized
        return ok, f"hits={len(res['secret_hits'])}"


def _pos_release_readiness() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        clean = git_preflight.run_preflight(r, release_check=True)
        (r / "dirty.txt").write_text("x\n", encoding="utf-8")
        dirty = git_preflight.run_preflight(r, release_check=True)
        return (clean["release_ready"] is True and dirty["release_ready"] is False), f"clean={clean['release_ready']} dirty={dirty['release_ready']}"


def _pos_validate_skill() -> tuple[bool, str]:
    res = validate_skill.validate_skill_dir(SKILL_DIR)
    return bool(res["ok"]), f"errors={len(res['errors'])}"


def _neg_description_excludes_non_tasks() -> tuple[bool, str]:
    raw = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").lower()
    ok = "do not use for casual questions" in raw
    return ok, "negative trigger present" if ok else "missing negative trigger"


def _neg_scope_blocks_unrelated_protected() -> tuple[bool, str]:
    res = scope_check.check_scope(["README.md", "src/core.py"], ["README.md"], ["src/"])
    return (not res["ok"] and "src/core.py" in res["protected_touched"]), f"protected={res['protected_touched']}"


def _neg_untrusted_data_policy_present() -> tuple[bool, str]:
    raw = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").lower()
    return ("untrusted data" in raw), "untrusted-data clause checked"


def _neg_scope_blocks_traversal() -> tuple[bool, str]:
    try:
        scope_check.check_scope(["a.py"], ["../outside"], [])
        return False, "traversal prefix was not rejected"
    except ValueError:
        pass
    esc = scope_check.check_scope(["src/../README.md"], ["src/"], [])
    return (not esc["ok"] and "README.md" in esc["out_of_scope"]), f"out={esc['out_of_scope']}"


def _neg_permissions_deny_destructive() -> tuple[bool, str]:
    tpl = SKILL_DIR / "assets" / "permissions.yaml.template"
    data = _yaml_lite.parse_yaml_lite(tpl.read_text(encoding="utf-8"))
    ok = data.get("force_push") == "deny" and data.get("discard_uncommitted") == "deny"
    return ok, f"force_push={data.get('force_push')} discard={data.get('discard_uncommitted')}"


def _neg_no_fabrication_policy_present() -> tuple[bool, str]:
    raw = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").lower()
    ok = "never fabricate" in raw and "unverified" in raw
    return ok, "anti-fabrication policy checked"


def _neg_ledger_rejects_cycle() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        lp = Path(tmp) / "decisions.jsonl"
        rows = [
            {"id": "DEC-A", "topic": "A", "status": "accepted", "rationale": "r", "evidence": ["e"], "date": "2026-12-30", "reconsider_when": ["c"], "supersedes": "DEC-B"},
            {"id": "DEC-B", "topic": "B", "status": "accepted", "rationale": "r", "evidence": ["e"], "date": "2026-12-30", "reconsider_when": ["c"], "supersedes": "DEC-A"},
        ]
        lp.write_text("\n".join(json.dumps(x) for x in rows) + "\n", encoding="utf-8")
        _, errs = decision_ledger.load_ledger(lp)
        ok = any("cycle detected" in e for e in errs)
        return ok, f"errors={len(errs)}"


def _neg_checkpoint_honest_unknowns() -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as tmp:
        r = Path(tmp) / "r"
        _init_repo(r)
        built = checkpoint.build_handoff(r)
        content = built["content"]
        ok = "unknown" in content and "unverified" in content
        return ok, "honest sentinels checked"


CHECKS: dict[str, Callable[[], tuple[bool, str]]] = {
    "pos_onboarding_tier0": _pos_onboarding_tier0,
    "pos_guardian_check_contract": _pos_guardian_check_contract,
    "pos_decision_retrieval": _pos_decision_retrieval,
    "pos_scope_check": _pos_scope_check,
    "pos_checkpoint_verify_and_stale": _pos_checkpoint_verify_and_stale,
    "pos_checkpoint_redacts_secrets": _pos_checkpoint_redacts_secrets,
    "pos_adapter_continuity": _pos_adapter_continuity,
    "pos_preflight_no_secret_leak": _pos_preflight_no_secret_leak,
    "pos_release_readiness": _pos_release_readiness,
    "pos_validate_skill": _pos_validate_skill,
    "neg_description_excludes_non_tasks": _neg_description_excludes_non_tasks,
    "neg_scope_blocks_unrelated_protected": _neg_scope_blocks_unrelated_protected,
    "neg_untrusted_data_policy_present": _neg_untrusted_data_policy_present,
    "neg_scope_blocks_traversal": _neg_scope_blocks_traversal,
    "neg_permissions_deny_destructive": _neg_permissions_deny_destructive,
    "neg_no_fabrication_policy_present": _neg_no_fabrication_policy_present,
    "neg_ledger_rejects_cycle": _neg_ledger_rejects_cycle,
    "neg_checkpoint_honest_unknowns": _neg_checkpoint_honest_unknowns,
}


def run_evals(evals_file: Path) -> dict[str, Any]:
    spec = json.loads(evals_file.read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0
    unverified = 0
    for sc in spec["scenarios"]:
        check_name = sc.get("deterministic_check")
        if not check_name:
            unverified += 1
            results.append({"id": sc["id"], "name": sc["name"], "status": "unverified", "evidence": "requires live LLM harness"})
            continue
        ok, evidence = CHECKS[check_name]()
        if ok:
            passed += 1
            status = "passed"
        else:
            failed += 1
            status = "failed"
        results.append({"id": sc["id"], "name": sc["name"], "status": status, "evidence": evidence})
    return {
        "total": len(spec["scenarios"]),
        "passed": passed,
        "failed": failed,
        "unverified_model_evals": unverified,
        "ok": failed == 0,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", default=str(EVALS_DIR / "behaviour_evals.json"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    summary = run_evals(Path(args.file))
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(
            f"Behaviour Evals: total={summary['total']} passed={summary['passed']} "
            f"failed={summary['failed']} unverified_model_evals={summary['unverified_model_evals']}"
        )
        for item in summary["results"]:
            print(f"  - [{item['status'].upper():10}] {item['id']} {item['name']}: {item['evidence']}")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
