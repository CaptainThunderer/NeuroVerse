"""Tests for Phase 5 static bug-pattern diagnostics and optional security analysis."""

from __future__ import annotations

from pathlib import Path

from neuroverse import Project, ScanConfig
from neuroverse.models.findings import FindingKind


def test_bug_pattern_diagnostics_rules(tmp_path: Path) -> None:
    (tmp_path / "buggy.py").write_text(
        """
def unreachable_fn():
    return 1
    x = 2
    return x

def mutable_arg(items=[]):
    items.append(1)
    return items

def identity_check(val):
    if val is "hello":
        return True
    try:
        fh = open("data.txt")
        return fh.read()
    except Exception:
        pass
""".lstrip(),
        encoding="utf-8",
    )

    findings = Project(tmp_path).diagnose()
    rule_ids = {f.rule_id for f in findings if f.kind is FindingKind.BUG_PATTERN}
    assert {"NV-BUG-001", "NV-BUG-002", "NV-BUG-003", "NV-BUG-004", "NV-BUG-005"} <= rule_ids


def test_security_analysis_is_optional_and_redacts_secrets(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("SECRET=should_never_be_read\n", encoding="utf-8")
    (tmp_path / "unsafe.py").write_text(
        """
import hashlib
import pickle
import subprocess

api_key = "super_secret_token_12345"

def run(cmd, payload):
    subprocess.run(cmd, shell=True)
    h = hashlib.md5(b"abc").hexdigest()
    return pickle.loads(payload), h
""".lstrip(),
        encoding="utf-8",
    )

    # Default scan does NOT run security rules
    proj = Project(tmp_path, ScanConfig())
    default_findings = proj.scan().findings
    assert not any(f.kind is FindingKind.SECURITY_PATTERN for f in default_findings)

    # Explicit security_scan() runs offline security rules and never leaks secret values
    sec = proj.security_scan()
    sec_rules = {f.rule_id for f in sec}
    assert {"NV-SEC-001", "NV-SEC-002", "NV-SEC-003", "NV-SEC-004", "NV-SEC-005"} <= sec_rules
    for item in sec:
        assert "super_secret_token_12345" not in item.message
        assert all("super_secret_token_12345" not in ev.detail for ev in item.evidence)
