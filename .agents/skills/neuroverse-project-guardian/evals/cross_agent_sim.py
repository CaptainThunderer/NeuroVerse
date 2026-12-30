#!/usr/bin/env python3
"""Isolated cross-agent continuity simulation (Antigravity -> Codex, etc.).

Measures real recovery metrics with ZERO shared conversation state:
- Context recovery accuracy
- Completed-task preservation
- Decision recovery
- Next-action accuracy
- Relevant-file read count & bytes read vs full repository size
- Recovery latency (ms)
- CAS conflict, uncommitted-change drift, corrupt checkpoint recovery, missing handoff fallback
- Token usage is reported honestly as 'unavailable' (no LLM API call made).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

EVALS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = EVALS_DIR.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import continuity  # noqa: E402
import guardian  # noqa: E402


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "sim@example.com"], cwd=str(repo), check=True)
    subprocess.run(["git", "config", "user.name", "Sim"], cwd=str(repo), check=True)

    # Create a realistic multi-file repository so "relevant bytes vs full repo bytes" is meaningful.
    (repo / "src").mkdir()
    (repo / "tests").mkdir()
    (repo / "docs").mkdir()
    for i in range(12):
        (repo / "src" / f"module_{i:02d}.py").write_text(f'"""Unrelated module {i}."""\n' + ("# filler\n" * 120), encoding="utf-8")
    for i in range(6):
        (repo / "docs" / f"guide_{i:02d}.md").write_text(f"# Guide {i}\n" + ("Documentation line.\n" * 80), encoding="utf-8")
    (repo / "src" / "auth.py").write_text("def refresh_token():\n    return 'ok'\n", encoding="utf-8")
    (repo / "tests" / "test_auth.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=str(repo), check=True)
    subprocess.run(["git", "commit", "-m", "init fixture"], cwd=str(repo), check=True, capture_output=True)

    # Add durable project context + decision + untouched history.db sentinel
    nv = repo / ".neuroverse"
    nv.mkdir()
    (nv / "history.db").write_bytes(b"sqlite-sentinel")
    (nv / "project.yaml").write_text('schema_version: "0.1"\nname: "sim-app"\nvision: "Reliable auth service"\n', encoding="utf-8")
    (nv / "roadmap.yaml").write_text('schema_version: "0.1"\nactive_milestone: "M2-Auth"\n', encoding="utf-8")
    (nv / "decisions.jsonl").write_text(
        json.dumps({
            "id": "DEC-0001", "topic": "Use threading.Lock for token refresh",
            "status": "accepted", "rationale": "Avoid duplicate refresh calls",
            "evidence": ["load-test-note"], "date": "2026-12-30",
            "reconsider_when": ["Move to multi-process workers"],
        }) + "\n",
        encoding="utf-8",
    )


def run_simulation() -> dict[str, Any]:
    checks: dict[str, bool] = {}
    metrics: dict[str, Any] = {}

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "sim_repo"
        _init_repo(repo)
        full_repo_bytes = sum(
            p.stat().st_size for p in repo.rglob("*")
            if p.is_file() and ".git" not in p.parts and ".neuroverse" not in p.parts
        )

        # --- Missing handoff fallback ---
        missing = continuity.resume_from_continuity(repo, agent="codex")
        checks["missing_handoff_fallback"] = (not missing["ok"] and missing["status"] == "skipped" and "fallback" in missing)

        # --- Session 1: Antigravity makes uncommitted partial edit & writes cp-0001, cp-0002 ---
        (repo / "src" / "auth.py").write_text(
            "import threading\n_LOCK = threading.Lock()\ndef refresh_token():\n    with _LOCK:\n        return 'ok'\n",
            encoding="utf-8",
        )
        fake_secret = "api_" + "key" + ' = "' + ("S1e2C3r4" * 3) + '"'
        c1 = continuity.create_checkpoint(
            repo,
            agent="antigravity",
            task_id="task-auth-race",
            goal="Fix concurrent token refresh race",
            acceptance_criteria=["Single refresh under concurrency", "Retry test passes"],
            milestone="M2-Auth",
            completed=["Added threading.Lock in src/auth.py"],
            unfinished=["Add concurrent retry test in tests/test_auth.py"],
            modified=["src/auth.py:guard refresh_token with lock"],
            tests=["pytest tests/test_auth.py => 1 passed"],
            blockers=[fake_secret],
            next_action="Add concurrent retry test in tests/test_auth.py",
            relevant_files=["src/auth.py", "tests/test_auth.py"],
            expected_revision=0,
            apply=True,
        )
        checks["cp1_written_and_secret_redacted"] = (c1["ok"] and c1["revision"] == 1 and c1["redacted_items"] == 1)

        # CAS conflict test: stale writer with expected_revision=0 MUST be rejected
        stale_write = continuity.create_checkpoint(
            repo, agent="old-antigravity", goal="Stale overwrite", expected_revision=0, apply=True
        )
        checks["cas_blocks_stale_writer"] = (not stale_write["ok"] and stale_write["action"] == "conflict")

        # Second checkpoint linked to cp-0001
        c2 = continuity.create_checkpoint(
            repo,
            agent="antigravity",
            completed=["Added threading.Lock in src/auth.py", "Verified existing smoke test"],
            unfinished=["Add concurrent retry test in tests/test_auth.py"],
            modified=["src/auth.py:guard refresh_token with lock"],
            tests=["pytest tests/test_auth.py => 1 passed"],
            next_action="Add concurrent retry test in tests/test_auth.py",
            relevant_files=["src/auth.py", "tests/test_auth.py"],
            expected_revision=1,
            apply=True,
        )
        checks["cp2_links_prev"] = (c2["ok"] and c2["revision"] == 2 and c2["prev_checkpoint"] == "cp-0001")

        # --- Session 2: Fresh Codex session resumes with ZERO prior chat ---
        t0 = time.perf_counter()
        resumed = continuity.resume_from_continuity(repo, agent="codex", takeover=True)
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

        files_to_read = resumed["files_to_read"]
        bytes_read = sum((repo / rel).stat().st_size for rel in files_to_read if (repo / rel).is_file())
        ratio = round(bytes_read / max(1, full_repo_bytes), 4)

        checks["context_recovered"] = (
            resumed["ok"]
            and resumed["task_id"] == "task-auth-race"
            and resumed["milestone"] == "M2-Auth"
            and resumed["goal"] == "Fix concurrent token refresh race"
            and resumed["session_owner"]["agent"] == "codex"
        )
        checks["completed_preserved"] = ("Added threading.Lock in src/auth.py" in resumed["completed_items"])
        checks["decision_recovered"] = any(d["id"] == "DEC-0001" for d in resumed["decision_refs"])
        checks["next_action_accurate"] = (resumed["next_action"] == "Add concurrent retry test in tests/test_auth.py")
        checks["low_read_footprint"] = (len(files_to_read) == 3 and bytes_read < full_repo_bytes * 0.25)
        checks["secret_not_persisted"] = ("S1e2C3r4" not in (repo / ".neuroverse" / "guardian" / "handoff.md").read_text(encoding="utf-8"))
        checks["history_db_untouched"] = ((repo / ".neuroverse" / "history.db").read_bytes() == b"sqlite-sentinel")

        # --- Unexpected uncommitted file drift detected ---
        (repo / "src" / "module_00.py").write_text("# unexpected edit\n", encoding="utf-8")
        drifted = continuity.resume_from_continuity(repo, agent="codex")
        checks["unexpected_drift_detected"] = (drifted["status"] == "warning" and any("unexpected" in d for d in drifted["drift"]))

        # --- Corrupt latest checkpoint -> automatic fallback to cp-0001 ---
        (repo / ".neuroverse" / "guardian" / "checkpoints" / "cp-0002.json").write_text("{corrupt", encoding="utf-8")
        recovered = continuity.resume_from_continuity(repo, agent="gemini")
        checks["corrupt_latest_recovers_prev"] = (
            recovered["ok"]
            and recovered["checkpoint_id"] == "cp-0001"
            and any("cp-0002" in w for w in recovered["warnings"])
        )

        # --- Verify guardian CLI check integrates continuity ---
        gcheck = guardian.run_unified_check(repo)
        checks["unified_check_reports_continuity"] = any(c["check"] == "continuity" for c in gcheck["checks"])

        metrics = {
            "full_repo_bytes": full_repo_bytes,
            "bytes_read_on_resume": bytes_read,
            "read_ratio_vs_full_repo": ratio,
            "files_read_on_resume": len(files_to_read),
            "recovery_latency_ms": latency_ms,
            "token_usage": "unavailable (deterministic offline simulation; no LLM API call)",
        }

    all_ok = all(checks.values())
    return {"ok": all_ok, "checks": checks, "metrics": metrics}


def main() -> int:
    result = run_simulation()
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
