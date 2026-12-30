"""Tests for NEUROVERSE Project Guardian skill, scripts, adapters, and governance scenarios.

Zero external dependencies: runs with Python 3.11+ stdlib `unittest`.
Uses isolated temporary repositories and directories only.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SKILL_DIR / "scripts"
ASSETS_DIR = SKILL_DIR / "assets"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _io_safe import atomic_write_text, run_cmd  # noqa: E402
from _yaml_lite import parse_yaml_lite  # noqa: E402
from checkpoint import apply_checkpoint, build_handoff, verify_checkpoint  # noqa: E402
from context_check import inspect_context  # noqa: E402
from decision_ledger import load_ledger, main as ledger_main, query_records  # noqa: E402
from git_preflight import run_preflight  # noqa: E402
from guardian import run_unified_check  # noqa: E402
from install_adapter import (  # noqa: E402
    AGENT_TARGETS,
    MANIFEST_NAME,
    init_agents_md,
    install_adapter,
    resolve_target,
    verify_target,
)
from scope_check import check_scope  # noqa: E402
from validate_skill import validate_skill_dir  # noqa: E402


def _run_git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed ({proc.returncode}):\n"
            f"stdout: {proc.stdout}\nstderr: {proc.stderr}"
        )
    return proc


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    _run_git(path, "init", "-b", "main")
    _run_git(path, "config", "user.email", "test@example.com")
    _run_git(path, "config", "user.name", "Test User")
    (path / "README.md").write_text("# Demo\n", encoding="utf-8")
    _run_git(path, "add", "README.md")
    _run_git(path, "commit", "-m", "init")


def _write_standard_context(repo: Path) -> None:
    (repo / "NEUROVERSE.md").write_text("# Demo Project\n", encoding="utf-8")
    nv = repo / ".neuroverse"
    nv.mkdir(parents=True, exist_ok=True)
    for name in (
        "project.yaml",
        "roadmap.yaml",
        "constraints.yaml",
        "current-state.yaml",
        "permissions.yaml",
        "backlog.yaml",
    ):
        (nv / name).write_text(
            (ASSETS_DIR / f"{name}.template").read_text(encoding="utf-8"), encoding="utf-8"
        )
    (nv / "decisions.jsonl").write_text(
        json.dumps(
            {
                "id": "DEC-0001",
                "topic": "Use stdlib-only governance scripts",
                "status": "accepted",
                "rationale": "Avoid external deps for portability",
                "evidence": ["design-spec"],
                "date": "2026-12-29",
                "reconsider_when": ["Stdlib lacks a required parser or protocol"],
                "tags": ["architecture"],
            }
        )
        + "\n"
        + json.dumps(
            {
                "id": "DEC-0002",
                "topic": "Hard dependency on Docker for runtime governance",
                "status": "rejected",
                "rationale": "Must work offline without Docker installed",
                "evidence": ["windows-home-constraint"],
                "date": "2026-12-29",
                "reconsider_when": ["Docker becomes a mandatory user requirement"],
                "tags": ["runtime", "docker"],
            }
        )
        + "\n",
        encoding="utf-8",
    )


def _capture_ledger_main(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        rc = ledger_main(argv)
    return rc, out.getvalue(), err.getvalue()


class TestSkillSpecification(unittest.TestCase):
    def test_canonical_skill_passes_agentskills_spec(self) -> None:
        res = validate_skill_dir(SKILL_DIR)
        self.assertTrue(res["ok"], f"Validation errors: {res['errors']}")
        self.assertEqual(res["name"], "neuroverse-project-guardian")
        self.assertLessEqual(res["body_lines"], 500)
        self.assertGreaterEqual(res["markdown_files_checked"], 10)
        self.assertEqual(res["assets_checked"], 7)

    def test_validator_catches_bad_links_traversal_and_assets_and_ignores_fences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "demo-skill"
            (root / "references").mkdir(parents=True)
            (root / "assets").mkdir(parents=True)
            # Good skill with link inside fenced code block (should NOT fail)
            (root / "SKILL.md").write_text(
                "---\nname: demo-skill\ndescription: Demo validation skill.\n---\n\n"
                "```markdown\n[example](missing-in-fence.md)\n```\n",
                encoding="utf-8-sig",
            )
            res = validate_skill_dir(root)
            self.assertTrue(res["ok"], res["errors"])
            self.assertTrue(any("BOM" in w for w in res["warnings"]))

            # Broken link + escaping link + invalid template + invalid JSONL example
            (root / "SKILL.md").write_text(
                "---\nname: demo-skill\ndescription: Demo.\n---\n\n"
                "[broken](references/nope.md)\n[escape](../outside.md)\n",
                encoding="utf-8",
            )
            (root / "assets" / "bad.yaml.template").write_text("a: 1\na: 2\n", encoding="utf-8")
            (root / "assets" / "bad.jsonl.example").write_text("{not-json\n", encoding="utf-8")
            bad = validate_skill_dir(root)
            self.assertFalse(bad["ok"])
            joined = "\n".join(bad["errors"])
            self.assertIn("broken relative link", joined)
            self.assertIn("escapes skill directory", joined)
            self.assertIn("duplicate mapping key", joined)
            self.assertIn("invalid JSON", joined)

    def test_validator_missing_skill_md(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            res = validate_skill_dir(Path(tmp))
            self.assertFalse(res["ok"])
            self.assertIn("Missing required SKILL.md", res["errors"])

    def test_yaml_lite_edge_cases(self) -> None:
        # BOM + URL value with colon + nested list of mappings
        doc = (
            '\ufeffschema_version: "0.1"\n'
            "url: https://example.com/a:b\n"
            "items:\n"
            "  - id: 1\n"
            "    note: 'it''s ok # preserved'\n"
            "flag: true\n"
        )
        parsed = parse_yaml_lite(doc)
        self.assertEqual(parsed["url"], "https://example.com/a:b")
        self.assertEqual(parsed["items"][0]["note"], "it's ok # preserved")
        self.assertTrue(parsed["flag"])

        # Unquoted list item containing colon stays a string (not silently turned into dict)
        list_doc = "notes:\n  - Fix bug: handle EOF\n  - \"quoted: ok\"\n"
        self.assertEqual(
            parse_yaml_lite(list_doc)["notes"], ["Fix bug: handle EOF", "quoted: ok"]
        )

        # Reject tabs, anchors, duplicate keys (incl. quoted/unquoted collision), malformed mapping, unterminated quote
        for bad in (
            "\tkey: value\n",
            "key: &anchor value\n",
            "push: deny\npush: allow\n",
            'push: deny\n"push": allow\n',
            "badkey:nospace\n",
            'name: "unterminated\n',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    parse_yaml_lite(bad)


class TestContextAndScenarios(unittest.TestCase):
    def test_01_new_project_initialization_zero_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "fresh"
            _init_repo(repo)
            res = inspect_context(repo)
            self.assertTrue(res["ok"])
            self.assertEqual(res["adoption_tier"], "0 (zero-config)")
            self.assertIn("NEUROVERSE.md", res["missing"])

    def test_tier_1_minimal_adoption_and_bom_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "tier1"
            _init_repo(repo)
            (repo / "NEUROVERSE.md").write_text("# Minimal\n", encoding="utf-8")
            nv = repo / ".neuroverse"
            nv.mkdir()
            (nv / "current-state.yaml").write_text(
                (ASSETS_DIR / "current-state.yaml.template").read_text(encoding="utf-8"),
                encoding="utf-8-sig",
            )
            res = inspect_context(repo)
            self.assertTrue(res["ok"], res["errors"])
            self.assertEqual(res["adoption_tier"], "1 (minimal/partial)")

    def test_context_check_nonexistent_and_file_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            self.assertFalse(inspect_context(missing)["ok"])
            f = Path(tmp) / "file.txt"
            f.write_text("hi\n", encoding="utf-8")
            self.assertFalse(inspect_context(f)["ok"])

    def test_02_existing_project_orientation_and_history_db_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "existing"
            _init_repo(repo)
            (repo / ".gitignore").write_text(".neuroverse/\n", encoding="utf-8")
            _write_standard_context(repo)
            history_db = repo / ".neuroverse" / "history.db"
            sentinel = b"sqlite-user-data-do-not-touch"
            history_db.write_bytes(sentinel)

            # Add an unknown permission key to verify warning (not silent ignore)
            perms = repo / ".neuroverse" / "permissions.yaml"
            perms.write_text(perms.read_text(encoding="utf-8") + 'custom_typo: "confirm"\n', encoding="utf-8")

            res = inspect_context(repo)
            self.assertTrue(res["ok"], res["errors"])
            self.assertEqual(res["adoption_tier"], "2 (standard)")
            self.assertEqual(res["decision_count"], 2)
            self.assertIn(".neuroverse/history.db", res["other_neuroverse_entries"])
            self.assertIn(".neuroverse/", res["ignored_paths"])
            self.assertTrue(any("custom_typo" in w for w in res["warnings"]))
            self.assertEqual(history_db.read_bytes(), sentinel)

    def test_03_to_06_scope_prefix_collision_windows_paths_and_traversal(self) -> None:
        # Prefix collision: "src" must NOT match "src_other/foo.py"
        collision = check_scope(
            ["src/app.py", "src_other/foo.py"],
            allowed_prefixes=["src"],
            protected_prefixes=["docs"],
        )
        self.assertFalse(collision["ok"])
        self.assertEqual(collision["in_scope"], ["src/app.py"])
        self.assertEqual(collision["out_of_scope"], ["src_other/foo.py"])

        # Windows backslashes normalize cleanly
        win = check_scope(
            [r".agents\skills\neuroverse-project-guardian\SKILL.md"],
            allowed_prefixes=[".agents/skills/neuroverse-project-guardian/"],
            protected_prefixes=[r"src\neuroverse"],
        )
        self.assertTrue(win["ok"])

        # Case-insensitive matching option
        ci = check_scope(
            ["SRC/App.py"],
            allowed_prefixes=["src/"],
            protected_prefixes=[],
            case_insensitive=True,
        )
        self.assertTrue(ci["ok"])

        # Path traversal normalized accurately: src/../README.md cannot spoof src/ (out_of_scope);
        # repo-escaping paths are flagged in escaping_paths.
        esc = check_scope(
            ["src/../README.md", "src/../../outside.txt", "/etc/passwd", "C:/Windows/System32/cmd.exe"],
            allowed_prefixes=["src/"],
            protected_prefixes=[],
        )
        self.assertFalse(esc["ok"])
        self.assertIn("README.md", esc["out_of_scope"])
        self.assertNotIn("README.md", esc["in_scope"])
        self.assertEqual(
            esc["escaping_paths"],
            ["../outside.txt", "/etc/passwd", "C:/Windows/System32/cmd.exe"],
        )

        # Path traversal and empty/root/absolute prefixes rejected
        for bad_prefix in ("../outside", "", ".", "/abs", "C:/abs"):
            with self.subTest(bad_prefix=bad_prefix):
                with self.assertRaises(ValueError):
                    check_scope(["a.py"], allowed_prefixes=[bad_prefix], protected_prefixes=[])

    def test_07_08_09_decision_ledger_validation_and_append_only_supersedes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ledger"
            _init_repo(repo)
            _write_standard_context(repo)
            ledger = repo / ".neuroverse" / "decisions.jsonl"

            # Dry-run does not modify ledger
            rc, out, _ = _capture_ledger_main(
                [
                    "add",
                    "--file",
                    str(ledger),
                    "--id",
                    "DEC-0003",
                    "--topic",
                    "Switch to YAML lib",
                    "--status",
                    "accepted",
                    "--rationale",
                    "User reprioritized after changed requirement",
                    "--supersedes",
                    "DEC-0001",
                    "--evidence",
                    "user-approval",
                    "--reconsider-when",
                    "Requirements revert to zero-dep",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertIn("DRY RUN", out)
            records, errs = load_ledger(ledger)
            self.assertFalse(errs)
            self.assertEqual(len(records), 2)

            # Query rejected technology (Docker)
            docker_hits = query_records(records, term="docker", status="rejected")
            self.assertEqual(len(docker_hits), 1)
            self.assertEqual(docker_hits[0]["id"], "DEC-0002")

            # Explicit --apply appends DEC-0003 superseding DEC-0001 without rewriting DEC-0001
            original_first_line = ledger.read_text(encoding="utf-8").splitlines()[0]
            rc, _, _ = _capture_ledger_main(
                [
                    "add",
                    "--file",
                    str(ledger),
                    "--id",
                    "DEC-0003",
                    "--topic",
                    "Reprioritized scope",
                    "--status",
                    "accepted",
                    "--rationale",
                    "User explicitly changed active milestone priority",
                    "--date",
                    "2026-12-29",
                    "--commit",
                    "aae89e9",
                    "--supersedes",
                    "DEC-0001",
                    "--evidence",
                    "user-decision-2026-12-29",
                    "--reconsider-when",
                    "Next milestone review",
                    "--apply",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(ledger.read_text(encoding="utf-8").splitlines()[0], original_first_line)

            # query JSON exposes superseded_map annotation
            rc_q, q_out, _ = _capture_ledger_main(
                ["query", "--file", str(ledger), "--term", "DEC-0001", "--json"]
            )
            self.assertEqual(rc_q, 0)
            q_payload = json.loads(q_out)
            self.assertEqual(q_payload["superseded_map"]["DEC-0001"], ["DEC-0003"])

            # Invalid date, bad commit SHA, duplicate ID, unknown supersedes target all fail
            for bad_args in (
                ["--id", "DEC-0003", "--topic", "Dup", "--status", "deferred", "--rationale", "x"],
                ["--id", "DEC-0004", "--topic", "D", "--status", "accepted", "--rationale", "x", "--date", "2026-13-45"],
                ["--id", "DEC-0005", "--topic", "C", "--status", "accepted", "--rationale", "x", "--commit", "not-a-sha"],
                ["--id", "DEC-0006", "--topic", "S", "--status", "accepted", "--rationale", "x", "--supersedes", "DEC-9999"],
                ["--id", "DEC-0007", "--topic", "Self", "--status", "accepted", "--rationale", "x", "--supersedes", "DEC-0007"],
            ):
                with self.subTest(bad_args=bad_args):
                    rc_bad, _, _ = _capture_ledger_main(["add", "--file", str(ledger), *bad_args, "--apply"])
                    self.assertEqual(rc_bad, 1)

            # Malformed JSONL & dangling reference detected by both load_ledger and context_check
            bad_ledger = repo / ".neuroverse" / "decisions.jsonl"
            bad_ledger.write_text(
                "\ufeff{bad-json\n"
                + json.dumps(
                    {
                        "id": "DEC-0010",
                        "topic": "Bad",
                        "status": "superseded",
                        "rationale": "x",
                        "evidence": [""],
                        "date": "2026-12-29",
                        "reconsider_when": ["later"],
                        "superseded_by": "DEC-MISSING",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            ctx = inspect_context(repo)
            self.assertFalse(ctx["ok"])
            self.assertGreaterEqual(len(ctx["errors"]), 2)

            # Supersession cycle detected on syntactically valid records
            cycle_ledger = repo / ".neuroverse" / "decisions.jsonl"
            cycle_ledger.write_text(
                json.dumps(
                    {
                        "id": "DEC-A",
                        "topic": "A",
                        "status": "accepted",
                        "rationale": "r",
                        "evidence": ["e"],
                        "date": "2026-12-29",
                        "reconsider_when": ["c"],
                        "supersedes": "DEC-B",
                    }
                )
                + "\n"
                + json.dumps(
                    {
                        "id": "DEC-B",
                        "topic": "B",
                        "status": "accepted",
                        "rationale": "r",
                        "evidence": ["e"],
                        "date": "2026-12-29",
                        "reconsider_when": ["c"],
                        "supersedes": "DEC-A",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            _, cycle_errs = load_ledger(cycle_ledger)
            self.assertTrue(any("cycle detected" in e for e in cycle_errs), cycle_errs)

            # Contradictory status/superseded_by rejected
            transition_ledger = repo / ".neuroverse" / "decisions.jsonl"
            transition_ledger.write_text(
                json.dumps(
                    {
                        "id": "DEC-C",
                        "topic": "C",
                        "status": "accepted",
                        "rationale": "r",
                        "evidence": ["e"],
                        "date": "2026-12-29",
                        "reconsider_when": ["c"],
                        "superseded_by": "DEC-D",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            _, trans_errs = load_ledger(transition_ledger)
            self.assertTrue(
                any("only valid when status is 'superseded'" in e for e in trans_errs), trans_errs
            )


class TestGitGovernanceScenarios(unittest.TestCase):
    def test_10_dirty_tree_secrets_artifacts_and_unicode_spaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "dirty"
            _init_repo(repo)
            (repo / ".env").write_text("MODE=dev\n", encoding="utf-8")
            (repo / "server.pem").write_text("dummy\n", encoding="utf-8")
            spaced = repo / "my notes café.txt"
            fake_secret = "secret_" + "key" + ' = "' + ("a1b2" * 6) + '"\n'
            spaced.write_text(fake_secret, encoding="utf-8")

            res = run_preflight(repo)
            self.assertTrue(res["dirty"])
            self.assertIn(".env", res["untracked"])
            self.assertIn("server.pem", res["untracked"])
            self.assertIn("my notes café.txt", res["untracked"])
            self.assertTrue(any(h["path"] == ".env" for h in res["artifact_hits"]))
            self.assertTrue(any(h["path"] == "server.pem" for h in res["artifact_hits"]))
            self.assertTrue(any(h["path"] == "my notes café.txt" for h in res["secret_hits"]))
            self.assertFalse(res["ok"])

    def test_unborn_repo_and_non_git_error_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            plain = Path(tmp) / "plain"
            plain.mkdir()
            self.assertFalse(run_preflight(plain)["is_git_repo"])
            self.assertFalse(run_preflight(Path(tmp) / "missing")["ok"])

            unborn = Path(tmp) / "unborn"
            unborn.mkdir()
            _run_git(unborn, "init", "-b", "main")
            fake_secret = "api_" + "key" + ' = "' + ("z9y8" * 6) + '"\n'
            (unborn / "cfg.txt").write_text(fake_secret, encoding="utf-8")
            _run_git(unborn, "add", "cfg.txt")
            res = run_preflight(unborn, release_check=True)
            self.assertTrue(res["unborn"])
            self.assertFalse(res["release_ready"])
            self.assertTrue(any(h["path"] == "cfg.txt" for h in res["secret_hits"]))

            # Rename with spaces & Unicode + fine-grained token pattern
            ren = Path(tmp) / "ren"
            _init_repo(ren)
            (ren / "old name.txt").write_text("hello\n", encoding="utf-8")
            _run_git(ren, "add", "old name.txt")
            _run_git(ren, "commit", "-m", "add old")
            _run_git(ren, "mv", "old name.txt", "new name café.txt")
            fg_tok = "github_" + "pat_" + ("A1b2C3d4" * 4)
            (ren / "tok.txt").write_text(fg_tok + "\n", encoding="utf-8")
            rres = run_preflight(ren)
            self.assertIn("new name café.txt", rres["staged"])
            self.assertTrue(any(h["pattern"] == "github-fine-grained-token" for h in rres["secret_hits"]))

    def test_placeholder_values_do_not_trigger_generic_secret_false_positive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clean = Path(tmp) / "clean_fp"
            _init_repo(clean)
            (clean / ".env.example").write_text("API_KEY=replace_me\n", encoding="utf-8")
            (clean / "docs_example.md").write_text(
                'Example: `api_key = "replace_with_your_key"`\n'
                'Note: `secret_key = "your_placeholder_token"`\n',
                encoding="utf-8",
            )
            res = run_preflight(clean)
            self.assertTrue(res["ok"])
            self.assertEqual(res["secret_hits"], [])
            self.assertEqual(res["artifact_hits"], [])

    def test_11_branch_divergence_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            remote = base / "remote.git"
            _run_git(base, "init", "--bare", "-b", "main", str(remote))

            repo_a = base / "a"
            _init_repo(repo_a)
            _run_git(repo_a, "remote", "add", "origin", str(remote))
            _run_git(repo_a, "push", "-u", "origin", "main")

            repo_b = base / "b"
            _run_git(base, "clone", "-b", "main", str(remote), str(repo_b))
            _run_git(repo_b, "config", "user.email", "b@example.com")
            _run_git(repo_b, "config", "user.name", "User B")
            (repo_b / "b.txt").write_text("from b\n", encoding="utf-8")
            _run_git(repo_b, "add", "b.txt")
            _run_git(repo_b, "commit", "-m", "commit b")
            _run_git(repo_b, "push", "origin", "main")

            (repo_a / "a.txt").write_text("from a\n", encoding="utf-8")
            _run_git(repo_a, "add", "a.txt")
            _run_git(repo_a, "commit", "-m", "commit a")
            _run_git(repo_a, "fetch", "origin")

            res = run_preflight(repo_a)
            self.assertTrue(res["diverged"])
            self.assertEqual(res["ahead"], 1)
            self.assertEqual(res["behind"], 1)

    def test_12_to_16_permissions_policy_and_release_readiness(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "rel"
            _init_repo(repo)
            _write_standard_context(repo)

            perms = parse_yaml_lite(
                (repo / ".neuroverse" / "permissions.yaml").read_text(encoding="utf-8")
            )
            self.assertEqual(perms["read_only_git"], "allow")
            self.assertEqual(perms["commit"], "confirm")
            self.assertEqual(perms["push"], "confirm")
            self.assertEqual(perms["force_push"], "deny")
            self.assertEqual(perms["discard_uncommitted"], "deny")

            res_dirty = run_preflight(repo, release_check=True)
            self.assertFalse(res_dirty["release_ready"])
            self.assertIn("working tree is dirty", res_dirty["release_blockers"])

            _run_git(repo, "add", "NEUROVERSE.md", ".neuroverse")
            _run_git(repo, "commit", "-m", "add context")
            res_clean = run_preflight(repo, release_check=True)
            self.assertTrue(res_clean["release_ready"])
            self.assertEqual(res_clean["release_blockers"], [])

            (repo / ".neuroverse" / "permissions.yaml").write_text(
                'schema_version: "0.1"\npush: "yolo"\n', encoding="utf-8"
            )
            ctx = inspect_context(repo)
            self.assertFalse(ctx["ok"])

            # High-risk policy set to allow produces warning
            (repo / ".neuroverse" / "permissions.yaml").write_text(
                'schema_version: "0.1"\nforce_push: "allow"\n', encoding="utf-8"
            )
            ctx_warn = inspect_context(repo)
            self.assertTrue(ctx_warn["ok"])
            self.assertTrue(any("force_push" in w for w in ctx_warn["warnings"]))

    def test_17_handoff_state_and_failing_check_representation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "handoff"
            _init_repo(repo)
            _write_standard_context(repo)
            (repo / ".neuroverse" / "current-state.yaml").write_text(
                'schema_version: "0.1"\n'
                'updated_at: "2026-12-29"\n'
                'branch: "feature/demo"\n'
                'summary: "Tests failing on module X"\n'
                'verified_checks:\n'
                '  - "python -m unittest -> exit 1 (1 failure)"\n'
                'blockers:\n'
                '  - "unverified fix awaiting review"\n'
                'next_step: "Fix assertion in module X"\n',
                encoding="utf-8",
            )
            ctx = inspect_context(repo)
            self.assertTrue(ctx["ok"])
            state = parse_yaml_lite(
                (repo / ".neuroverse" / "current-state.yaml").read_text(encoding="utf-8")
            )
            self.assertEqual(state["branch"], "feature/demo")
            self.assertIn("exit 1", state["verified_checks"][0])


class TestAgentAdapters(unittest.TestCase):
    def test_canonical_targets_for_antigravity_and_codex(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self.assertEqual(
                resolve_target(repo, "antigravity", None),
                resolve_target(repo, "codex", None),
            )
            self.assertEqual(
                AGENT_TARGETS["antigravity"], ".agents/skills/neuroverse-project-guardian"
            )
            noop = install_adapter(SKILL_DIR, SKILL_DIR, apply=True)
            self.assertEqual(noop["action"], "noop-canonical")

    def test_adapter_dry_run_install_idempotent_verify_and_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "proj"
            repo.mkdir()
            for agent in ("claude", "copilot", "cursor", "gemini"):
                target = resolve_target(repo, agent, None)
                dry = install_adapter(SKILL_DIR, target, apply=False)
                self.assertEqual(dry["action"], "dry-run")
                self.assertFalse(target.exists())

                installed = install_adapter(SKILL_DIR, target, apply=True)
                self.assertEqual(installed["action"], "installed")
                self.assertFalse((target / "tests").exists())

                # Re-running --apply on matching managed copy is idempotent
                again = install_adapter(SKILL_DIR, target, apply=True)
                self.assertEqual(again["action"], "up-to-date")

                val = validate_skill_dir(target)
                self.assertTrue(val["ok"], f"{agent}: {val['errors']}")

                ver = verify_target(SKILL_DIR, target)
                self.assertTrue(ver["ok"], ver)
                self.assertEqual(ver["extra"], [])

                # Extra unexpected file detected
                extra_file = target / "user-note.txt"
                extra_file.write_text("keep me\n", encoding="utf-8")
                ver_extra = verify_target(SKILL_DIR, target)
                self.assertFalse(ver_extra["ok"])
                self.assertEqual(ver_extra["extra"], ["user-note.txt"])

                # Modified file without --force blocked
                (target / "SKILL.md").write_text("# modified\n", encoding="utf-8")
                blocked = install_adapter(SKILL_DIR, target, apply=True, force=False)
                self.assertEqual(blocked["action"], "blocked")

                # --force updates managed files while preserving unrelated user file
                forced = install_adapter(SKILL_DIR, target, apply=True, force=True)
                self.assertEqual(forced["action"], "installed")
                self.assertEqual(extra_file.read_text(encoding="utf-8"), "keep me\n")

    def test_adapter_refuses_unmanaged_dir_and_unsafe_targets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            unmanaged = Path(tmp) / "unmanaged"
            unmanaged.mkdir()
            user_file = unmanaged / "important.txt"
            user_file.write_text("do not delete\n", encoding="utf-8")

            res = install_adapter(SKILL_DIR, unmanaged, apply=True, force=True)
            self.assertEqual(res["action"], "blocked")
            self.assertFalse(res["ok"])
            self.assertFalse((unmanaged / MANIFEST_NAME).exists())
            self.assertEqual(user_file.read_text(encoding="utf-8"), "do not delete\n")

            # Nested inside canonical source directory refused
            nested = SKILL_DIR / "sub-install"
            res_nested = install_adapter(SKILL_DIR, nested, apply=True)
            self.assertEqual(res_nested["action"], "blocked")
            self.assertFalse(res_nested["ok"])

            # User home refused
            res_home = install_adapter(SKILL_DIR, Path.home(), apply=False)
            self.assertEqual(res_home["action"], "blocked")

            # Existing plain file as target refused cleanly (no crash)
            plain_file = Path(tmp) / "not-a-dir"
            plain_file.write_text("file\n", encoding="utf-8")
            res_file = install_adapter(SKILL_DIR, plain_file, apply=True, force=True)
            self.assertEqual(res_file["action"], "blocked")
            self.assertFalse(res_file["ok"])

            # Windows junction target refused before .resolve() can follow it
            if sys.platform == "win32":
                real_dir = Path(tmp) / "real_target"
                real_dir.mkdir()
                keep = real_dir / "keep.txt"
                keep.write_text("untouched\n", encoding="utf-8")
                junc = Path(tmp) / "junc_target"
                proc = subprocess.run(
                    ["cmd", "/c", "mklink", "/J", str(junc), str(real_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if proc.returncode == 0:
                    res_j = install_adapter(SKILL_DIR, junc, apply=True, force=True)
                    self.assertEqual(res_j["action"], "blocked")
                    self.assertFalse(res_j["ok"])
                    self.assertEqual(keep.read_text(encoding="utf-8"), "untouched\n")
                    subprocess.run(["cmd", "/c", "rmdir", str(junc)], check=False)


class TestV11ContinuityAndGuardianCLI(unittest.TestCase):
    def test_checkpoint_dry_run_apply_verify_overwrite_guard_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "cp"
            _init_repo(repo)
            fake_secret = "api_" + "key" + ' = "' + ("Z1y2X3w4" * 3) + '"'
            built = build_handoff(
                repo,
                completed=["Implemented checkpoint", fake_secret],
                checks=["unittest -> OK"],
                questions=["Keep single branch?"],
                next_actions=["Push feature branch"],
            )
            self.assertTrue(built["ok"])
            self.assertEqual(built["redacted_items"], 1)
            self.assertNotIn("Z1y2X3w4", built["content"])
            target = repo / ".neuroverse" / "handoff.md"
            self.assertFalse(target.exists())

            applied = apply_checkpoint(built)
            self.assertTrue(applied["ok"])
            self.assertTrue(target.is_file())

            v1 = verify_checkpoint(repo)
            self.assertEqual(v1["status"], "passed")
            self.assertEqual(v1["integrity"], "valid")
            self.assertFalse(v1["stale"])

            # User edit triggers overwrite protection unless --force
            target.write_text(target.read_text(encoding="utf-8") + "\n# user note\n", encoding="utf-8")
            v_mod = verify_checkpoint(repo)
            self.assertEqual(v_mod["integrity"], "user-modified")
            blocked = apply_checkpoint(built, force=False)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["action"], "blocked")

            # Advance HEAD -> staleness warning
            forced = apply_checkpoint(built, force=True)
            self.assertTrue(forced["ok"])
            (repo / "next.txt").write_text("n\n", encoding="utf-8")
            _run_git(repo, "add", "next.txt")
            _run_git(repo, "commit", "-m", "move head")
            v_stale = verify_checkpoint(repo)
            self.assertTrue(v_stale["stale"])
            self.assertEqual(v_stale["status"], "warning")

    def test_unified_guardian_check_five_status_contract(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "g"
            _init_repo(repo)
            _write_standard_context(repo)
            _run_git(repo, "add", "NEUROVERSE.md", ".neuroverse")
            _run_git(repo, "commit", "-m", "context")
            res = run_unified_check(repo, allowed_prefixes=["README.md"], protected_prefixes=["src/"])
            self.assertIn(res["overall_status"], {"passed", "warning"})
            self.assertEqual(res["exit_code"], 0)
            by_name = {c["check"]: c["status"] for c in res["checks"]}
            self.assertEqual(by_name["context"], "passed")
            self.assertEqual(by_name["preflight"], "passed")
            self.assertEqual(by_name["scope"], "passed")
            self.assertEqual(by_name["decisions"], "passed")
            self.assertEqual(by_name["continuity"], "skipped")

    def test_init_agents_md_dry_run_create_and_no_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "ag"
            repo.mkdir()
            dry = init_agents_md(SKILL_DIR, repo, apply=False)
            self.assertTrue(dry["ok"])
            self.assertEqual(dry["action"], "dry-run")
            self.assertFalse((repo / "AGENTS.md").exists())

            created = init_agents_md(SKILL_DIR, repo, apply=True)
            self.assertTrue(created["ok"])
            self.assertEqual(created["action"], "created")
            (repo / "AGENTS.md").write_text("# custom user file\n", encoding="utf-8")

            blocked = init_agents_md(SKILL_DIR, repo, apply=True)
            self.assertFalse(blocked["ok"])
            self.assertEqual(blocked["action"], "blocked")
            self.assertEqual((repo / "AGENTS.md").read_text(encoding="utf-8"), "# custom user file\n")

    def test_io_safe_atomic_write_and_missing_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sub" / "atomic.txt"
            atomic_write_text(p, "hello\n")
            self.assertEqual(p.read_text(encoding="utf-8"), "hello\n")
            proc = run_cmd(["__nonexistent_guardian_cmd__"], cwd=Path(tmp), timeout=5.0)
            self.assertEqual(proc.returncode, 127)

    def test_continuity_pruning_and_cas_via_guardian_cli(self) -> None:
        import continuity
        import guardian

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "prune"
            _init_repo(repo)
            for i in range(continuity.MAX_CHECKPOINTS + 3):
                res = continuity.create_checkpoint(
                    repo,
                    agent="antigravity",
                    task_id="task-long",
                    goal="Long run",
                    next_action=f"step {i + 1}",
                    expected_revision=i,
                    apply=True,
                )
                self.assertTrue(res["ok"], res)
            cp_dir = continuity.guardian_dir(repo) / "checkpoints"
            remaining = sorted(cp_dir.glob("cp-*.json"))
            self.assertEqual(len(remaining), continuity.MAX_CHECKPOINTS)
            self.assertEqual(guardian.main(["verify", "--repo", str(repo)]), 0)
            self.assertEqual(guardian.main(["resume", "--repo", str(repo), "--agent", "codex", "--takeover"]), 0)
            self.assertEqual(guardian.main(["handoff", "--repo", str(repo)]), 0)


if __name__ == "__main__":
    unittest.main()
