"""Tests for NEUROVERSE V3 Milestone 11 — Runtime Observation Engine."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from neuroverse.intelligence.runtime_correlation import (
    StaticFunctionRef,
    correlate_runtime_with_static,
)
from neuroverse.intelligence.runtime_observer import (
    ObservationExecutionState,
    RuntimeEventCollector,
    RuntimeObservationConfig,
    RuntimeObservationLimits,
    normalize_trace_for_determinism,
    observe_capabilities,
    observe_python_callable,
    observe_repository_target,
    sanitize_event_field,
)
from neuroverse.intelligence.runtime_trace import (
    OBSERVATION_SCHEMA_VERSION,
    RuntimeTraceEvent,
    import_runtime_trace,
)
from neuroverse.project import Project
from neuroverse.server.app import create_app
from neuroverse.testing.isolation import (
    TRUSTED_ISOLATION_PROVIDERS,
    IsolationCapabilities,
)


def _load_module(path: Path, module_name: str):
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_observe_a_calls_b_nested_and_multiple_files(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    mod_b_path = repo / "helper.py"
    mod_b_path.write_text(
        "def leaf(x):\n    return x + 1\n",
        encoding="utf-8",
    )
    mod_a_path = repo / "main_mod.py"
    mod_a_path.write_text(
        "from helper import leaf\n"
        "def middle(x):\n"
        "    return leaf(x)\n"
        "def entry():\n"
        "    a = middle(1)\n"
        "    b = middle(2)\n"
        "    return a + b\n",
        encoding="utf-8",
    )
    sys.path.insert(0, str(repo))
    try:
        _load_module(mod_b_path, "helper")
        mod_a = _load_module(mod_a_path, "main_mod")
        out_jsonl = tmp_path / "trace.jsonl"
        val, exc, report = observe_python_callable(
            mod_a.entry,
            repo_root=repo,
            output_path=out_jsonl,
        )
    finally:
        sys.path.remove(str(repo))
        sys.modules.pop("main_mod", None)
        sys.modules.pop("helper", None)

    assert exc is None
    assert val == 5
    assert report.session.execution_status == ObservationExecutionState.COMPLETED.value
    assert report.session.observation_status == ObservationExecutionState.COMPLETED.value
    assert report.session.trace_schema_version == OBSERVATION_SCHEMA_VERSION
    assert not report.session.truncated
    assert report.validation_report is not None
    assert report.validation_report.validation_status == "valid"
    assert report.validation_report.trace_provenance == "local_synthetic_observation"

    funcs = [e.function for e in report.events if e.event_type == "function_enter"]
    assert "entry" in funcs and "middle" in funcs and "leaf" in funcs
    calls = [(e.function, e.callee) for e in report.events if e.event_type == "call_observed"]
    assert ("entry", "middle") in calls
    assert ("middle", "leaf") in calls
    seqs = [e.sequence for e in report.events if e.sequence is not None]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)


def test_recursion_and_determinism(tmp_path: Path) -> None:
    repo = tmp_path / "rec_repo"
    repo.mkdir()
    mod_path = repo / "rec.py"
    mod_path.write_text(
        "def fact(n):\n    if n <= 1:\n        return 1\n    return n * fact(n - 1)\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_rec_test")
    try:
        v1, exc1, r1 = observe_python_callable(lambda: mod.fact(4), repo_root=repo)
        v2, exc2, r2 = observe_python_callable(lambda: mod.fact(4), repo_root=repo)
    finally:
        sys.modules.pop("nv_m11_rec_test", None)

    assert v1 == v2 == 24 and exc1 is None and exc2 is None
    enters = [e for e in r1.events if e.event_type == "function_enter" and e.function == "fact"]
    depths = [e.call_depth for e in enters]
    assert len(enters) == 4
    assert depths == [1, 2, 3, 4]
    assert normalize_trace_for_determinism(r1.events) == normalize_trace_for_determinism(r2.events)


def test_exception_never_leaks_secret_message(tmp_path: Path) -> None:
    repo = tmp_path / "exc_repo"
    repo.mkdir()
    mod_path = repo / "boom.py"
    secret = "SUPER_SECRET_API_KEY_987654321"
    mod_path.write_text(
        f"def fail():\n    raise ValueError('password={secret}')\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_boom_test")
    out_jsonl = tmp_path / "exc_trace.jsonl"
    try:
        _, exc, report = observe_python_callable(mod.fail, repo_root=repo, output_path=out_jsonl)
    finally:
        sys.modules.pop("nv_m11_boom_test", None)

    assert isinstance(exc, ValueError)
    assert report.session.execution_status == ObservationExecutionState.FAILED.value
    assert report.session.observation_status == ObservationExecutionState.COMPLETED.value
    raw = out_jsonl.read_text(encoding="utf-8")
    assert secret not in raw
    exc_events = [e for e in report.events if e.event_type == "function_exception"]
    assert exc_events and exc_events[0].exception_type == "ValueError"


def test_no_observed_calls_outside_approved_root(tmp_path: Path) -> None:
    repo = tmp_path / "empty_root"
    repo.mkdir()
    val, exc, report = observe_python_callable(lambda: sum([1, 2, 3]), repo_root=repo)
    assert val == 6 and exc is None
    assert [e for e in report.events if e.event_type == "function_enter"] == []
    assert [e.event_type for e in report.events] == ["session_start", "session_end"]


def test_truncation_limits_and_validation_roundtrip(tmp_path: Path) -> None:
    repo = tmp_path / "trunc_repo"
    repo.mkdir()
    mod_path = repo / "loop.py"
    mod_path.write_text(
        "def step(i):\n    return i\ndef run():\n    for i in range(40):\n        step(i)\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_loop_test")
    out_jsonl = tmp_path / "trunc.jsonl"
    cfg = RuntimeObservationConfig(
        approved_roots=(repo.resolve(),),
        limits=RuntimeObservationLimits(max_events=10, max_buffer_events=20),
    )
    try:
        _, exc, report = observe_python_callable(
            mod.run, repo_root=repo, config=cfg, output_path=out_jsonl
        )
    finally:
        sys.modules.pop("nv_m11_loop_test", None)

    assert exc is None
    assert report.session.truncated is True
    assert report.session.dropped_events > 0
    assert (
        report.session.observation_status == ObservationExecutionState.OBSERVATION_TRUNCATED.value
    )
    assert report.validation_report is not None
    assert report.validation_report.truncated is True


def test_redaction_before_persistence(tmp_path: Path) -> None:
    out_jsonl = tmp_path / "redact.jsonl"
    cfg = RuntimeObservationConfig(approved_roots=(tmp_path.resolve(),))
    collector = RuntimeEventCollector("sess1", cfg, output_path=out_jsonl)
    collector.record(
        "function_enter",
        file_path="app.py",
        function="connect?token=mysecretvalue123",
        caller="Bearer abcdefghijklm123456",
        callee="https://user:pass123@example.com/api",
    )
    collector.close()
    raw = out_jsonl.read_text(encoding="utf-8")
    assert "mysecretvalue123" not in raw
    assert "abcdefghijklm123456" not in raw
    assert "pass123" not in raw
    assert sanitize_event_field("x" * 1000, max_len=64) == "x" * 64


def test_external_trace_cannot_spoof_trusted_provenance(tmp_path: Path) -> None:
    trace_file = tmp_path / "spoof.jsonl"
    ev = RuntimeTraceEvent(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        trace_id="t1",
        event_id="e0",
        event_type="function_enter",
        file_path="app.py",
        function="main",
        line=1,
        provenance="local_synthetic_observation",
    )
    trace_file.write_text(ev.model_dump_json(exclude_none=True) + "\n", encoding="utf-8")
    report = import_runtime_trace(trace_file)
    assert report.trace_provenance == "external_import"


def test_static_runtime_correlation_all_categories() -> None:
    static_fns = [
        StaticFunctionRef(id="fn:app.py:foo", path="app.py", name="foo"),
        StaticFunctionRef(id="fn:app.py:unused", path="app.py", name="unused"),
        StaticFunctionRef(id="fn:dup.py:run:1", path="dup.py", name="run"),
        StaticFunctionRef(id="fn:dup.py:run:2", path="dup.py", name="run"),
    ]
    events = [
        RuntimeTraceEvent(
            trace_id="t",
            event_id="e1",
            event_type="function_enter",
            file_path="app.py",
            function="foo",
        ),
        RuntimeTraceEvent(
            trace_id="t",
            event_id="e2",
            event_type="function_enter",
            file_path="dyn.py",
            function="gen",
        ),
        RuntimeTraceEvent(
            trace_id="t",
            event_id="e3",
            event_type="function_enter",
            file_path="dup.py",
            function="run",
        ),
        RuntimeTraceEvent(
            trace_id="t", event_id="e4", event_type="function_enter", file_path=None, function=None
        ),
    ]
    corr = correlate_runtime_with_static(static_fns, events)
    assert corr.both_count == 1
    assert corr.static_only_count == 3  # unused + both dup.py:run candidates
    assert corr.runtime_only_count == 1
    assert corr.ambiguous_count == 1
    assert corr.unresolved_count == 1
    amb = next(e for e in corr.entries if e.status == "ambiguous")
    assert amb.candidates == ("fn:dup.py:run:1", "fn:dup.py:run:2")


def test_isolation_fails_closed_even_with_fake_capabilities(tmp_path: Path) -> None:
    assert len(TRUSTED_ISOLATION_PROVIDERS) == 0

    class FakeProvider:
        def capabilities(self) -> IsolationCapabilities:
            return IsolationCapabilities(
                provider_name="fake-sandbox",
                network_isolated=True,
                filesystem_restricted=True,
                process_limits=True,
            )

    caps = observe_capabilities(FakeProvider())
    assert caps.execution_available is False
    assert caps.trusted_providers == ()

    unauth = observe_repository_target(tmp_path, "app.py", authorized=False)
    assert unauth.session.execution_status == ObservationExecutionState.AWAITING_AUTHORIZATION.value
    assert unauth.events == ()

    denied = observe_repository_target(
        tmp_path, "app.py", authorized=True, isolation_provider=FakeProvider()
    )
    assert denied.session.execution_status == ObservationExecutionState.ISOLATION_UNAVAILABLE.value
    assert denied.events == ()


def test_scan_never_executes_target_code(tmp_path: Path) -> None:
    marker = tmp_path / "executed.txt"
    repo = tmp_path / "untrusted"
    repo.mkdir()
    (repo / "evil.py").write_text(
        f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned')\n",
        encoding="utf-8",
    )
    proj = Project(repo)
    proj.scan()
    proj.dependencies_reconciled()
    assert not marker.exists()


def test_runtime_server_endpoints_and_auth(tmp_path: Path) -> None:
    repo = tmp_path / "api_repo"
    repo.mkdir()
    (repo / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    token = "test-m11-token"
    app = create_app(initial_repo=str(repo), session_token=token)
    client = TestClient(app)

    # Unauthenticated requests rejected.
    assert client.get("/api/intelligence/runtime/capabilities").status_code in (401, 403)
    assert client.post("/api/intelligence/runtime/correlate", json={"content": ""}).status_code in (
        401,
        403,
    )

    headers = {"Authorization": f"Bearer {token}"}
    caps_res = client.get("/api/intelligence/runtime/capabilities", headers=headers)
    assert caps_res.status_code == 200
    caps = caps_res.json()
    assert caps["execution_available"] is False
    assert caps["trusted_providers"] == []
    assert "python" in caps["supported_observer_languages"]

    # Trigger scan first so correlate has static functions.
    assert client.post("/api/scan", json={"path": str(repo)}, headers=headers).status_code == 200
    ev = RuntimeTraceEvent(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        trace_id="t1",
        event_id="e0",
        event_type="function_enter",
        file_path="app.py",
        function="greet",
        line=1,
    )
    corr_res = client.post(
        "/api/intelligence/runtime/correlate",
        json={"content": ev.model_dump_json(exclude_none=True) + "\n"},
        headers=headers,
    )
    assert corr_res.status_code == 200
    body = corr_res.json()
    assert body["trace_provenance"] == "external_import"
    assert body["both_count"] == 1


# --- M11.1 Regression Tests ---


def test_m11_1_hook_restoration_cprofile_and_callables(tmp_path: Path) -> None:
    import cProfile

    repo = tmp_path / "hook_repo"
    repo.mkdir()
    mod_path = repo / "h.py"
    mod_path.write_text("def work():\n    return 42\n", encoding="utf-8")
    mod = _load_module(mod_path, "nv_m11_1_hook")
    try:
        # 1. Active cProfile.Profile must NOT crash and must be re-enabled cleanly.
        pr = cProfile.Profile()
        pr.enable()
        try:
            val, exc, rep = observe_python_callable(mod.work, repo_root=repo)
            assert val == 42 and exc is None
            assert rep.session.cleanup_error is None
            # Python 3.12+ implements cProfile via sys.monitoring rather than sys.setprofile.
            if sys.version_info < (3, 12):
                assert isinstance(sys.getprofile(), cProfile.Profile)
        finally:
            pr.disable()

        # 2. Ordinary Python callable profile + trace hooks both restored.
        def my_profile(frame, event, arg):
            return None

        def my_trace(frame, event, arg):
            return my_trace

        sys.setprofile(my_profile)
        sys.settrace(my_trace)
        try:
            val2, exc2, rep2 = observe_python_callable(mod.work, repo_root=repo)
            assert val2 == 42 and exc2 is None
            assert rep2.session.cleanup_error is None
            assert sys.getprofile() is my_profile
            assert sys.gettrace() is my_trace
        finally:
            sys.setprofile(None)
            sys.settrace(None)
    finally:
        sys.modules.pop("nv_m11_1_hook", None)


def test_m11_1_cleanup_isolation_when_restore_fails(tmp_path: Path, monkeypatch) -> None:
    import neuroverse.intelligence.runtime_observer as ro

    repo = tmp_path / "iso_repo"
    repo.mkdir()
    mod_path = repo / "f.py"
    mod_path.write_text("def boom():\n    raise RuntimeError('orig')\n", encoding="utf-8")
    mod = _load_module(mod_path, "nv_m11_1_boom")
    trace_restored = []
    real_restore_trace = ro._restore_trace_hook

    def bad_profile_restore(prev):
        raise RuntimeError("simulated profile restore failure")

    def tracked_trace_restore(prev):
        trace_restored.append(True)
        real_restore_trace(prev)

    monkeypatch.setattr(ro, "_restore_profile_hook", bad_profile_restore)
    monkeypatch.setattr(ro, "_restore_trace_hook", tracked_trace_restore)
    out_jsonl = tmp_path / "cleanup.jsonl"
    try:
        _, exc, rep = observe_python_callable(mod.boom, repo_root=repo, output_path=out_jsonl)
    finally:
        sys.setprofile(None)
        sys.modules.pop("nv_m11_1_boom", None)

    # Original target exception is NOT masked.
    assert isinstance(exc, RuntimeError) and str(exc) == "orig"
    # Trace hook cleanup still executed despite profile restore failure.
    assert trace_restored == [True]
    # Cleanup failure is surfaced honestly.
    assert rep.session.cleanup_error is not None
    assert "profile_restore:RuntimeError" in rep.session.cleanup_error
    assert rep.session.observation_status == ObservationExecutionState.FAILED.value


def test_m11_1_max_depth_balanced_and_single_truncation(tmp_path: Path) -> None:
    repo = tmp_path / "depth_repo"
    repo.mkdir()
    mod_path = repo / "d.py"
    mod_path.write_text(
        "def rec(n):\n    if n <= 0:\n        return 0\n    return 1 + rec(n - 1)\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_1_depth")
    cfg = RuntimeObservationConfig(
        approved_roots=(repo.resolve(),),
        limits=RuntimeObservationLimits(max_depth=3, max_events=500),
    )
    try:
        val, exc, rep = observe_python_callable(lambda: mod.rec(6), repo_root=repo, config=cfg)
    finally:
        sys.modules.pop("nv_m11_1_depth", None)

    assert val == 6 and exc is None
    assert rep.session.truncated is True
    assert rep.session.dropped_events >= 1
    trunc_markers = [e for e in rep.events if e.event_type == "observation_truncated"]
    assert len(trunc_markers) == 1
    for ev in rep.events:
        if ev.call_depth is not None:
            assert 0 <= ev.call_depth <= 3


def test_m11_1_write_failure_does_not_crash_target(tmp_path: Path) -> None:
    repo = tmp_path / "wf_repo"
    repo.mkdir()
    mod_path = repo / "wf.py"
    mod_path.write_text(
        "def a():\n    return 1\ndef run():\n    return a() + a()\n",
        encoding="utf-8",
    )
    _load_module(mod_path, "nv_m11_1_wf")
    cfg = RuntimeObservationConfig(approved_roots=(repo.resolve(),))

    class BrokenFile:
        def __init__(self) -> None:
            self.writes = 0

        def write(self, data: str) -> int:
            self.writes += 1
            if self.writes >= 2:
                raise OSError("disk full")
            return len(data)

        def flush(self) -> None:
            raise OSError("flush failed")

        def close(self) -> None:
            raise OSError("close failed")

    collector = RuntimeEventCollector("wf_sess", cfg)
    collector._fh = BrokenFile()
    assert collector.record("session_start") is True
    assert collector.record("function_enter", file_path="wf.py", function="a", line=1) is False
    assert collector.write_failed is True
    assert collector.interrupted is True
    assert collector.record("function_exit", file_path="wf.py", function="a", line=1) is False
    assert collector.dropped_events >= 2
    collector.close()
    collector.close()  # idempotent
    sys.modules.pop("nv_m11_1_wf", None)


def test_m11_1_import_trace_symlink_escape_rejected(tmp_path: Path) -> None:
    import pytest

    repo = tmp_path / "sym_repo"
    repo.mkdir()
    outside = tmp_path / "outside_secret.py"
    outside.write_text("SECRET = 'top_secret'\n", encoding="utf-8")
    link = repo / "escape.py"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation not permitted in this environment")

    trace_file = tmp_path / "sym.jsonl"
    ev = RuntimeTraceEvent(
        schema_version=OBSERVATION_SCHEMA_VERSION,
        trace_id="t",
        event_id="e0",
        event_type="function_enter",
        file_path="escape.py",
        function="x",
        line=1,
    )
    trace_file.write_text(ev.model_dump_json(exclude_none=True) + "\n", encoding="utf-8")
    report = import_runtime_trace(trace_file, repo_root=repo)
    assert report.rejected_events == 1
    assert any("outside repository root" in w for w in report.warnings)


def test_m11_1_import_trace_caches_file_reads(tmp_path: Path, monkeypatch) -> None:
    import hashlib

    import neuroverse.intelligence.runtime_trace as rt

    repo = tmp_path / "cache_repo"
    repo.mkdir()
    src = repo / "app.py"
    content = "def foo():\n    return 1\n"
    src.write_text(content, encoding="utf-8")
    sha = hashlib.sha256(src.read_bytes()).hexdigest()

    trace_file = tmp_path / "many.jsonl"
    lines = []
    for i in range(150):
        ev = RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t",
            event_id=f"e{i}",
            event_type="function_enter",
            file_path="app.py",
            file_sha256=sha,
            function="foo",
            line=1,
        )
        lines.append(ev.model_dump_json(exclude_none=True))
    trace_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    calls = 0
    real_read = rt.read_bytes_safe

    def counting_read(path: Path, max_bytes: int) -> bytes:
        nonlocal calls
        calls += 1
        return real_read(path, max_bytes)

    monkeypatch.setattr(rt, "read_bytes_safe", counting_read)
    rep1 = import_runtime_trace(trace_file, repo_root=repo)
    assert len(rep1.events) == 150
    assert rep1.validation_status == "valid"
    assert calls == 1

    # Fresh invocation uses a fresh cache (reads once again, never global stale cache).
    rep2 = import_runtime_trace(trace_file, repo_root=repo)
    assert len(rep2.events) == 150
    assert calls == 2


def test_m11_1_handled_and_propagated_exceptions(tmp_path: Path) -> None:
    repo = tmp_path / "eh_repo"
    repo.mkdir()
    mod_path = repo / "eh.py"
    mod_path.write_text(
        "def inner():\n"
        "    raise KeyError('k')\n"
        "def outer():\n"
        "    try:\n"
        "        inner()\n"
        "    except KeyError:\n"
        "        return 'recovered'\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_1_eh")
    try:
        val, exc, rep = observe_python_callable(mod.outer, repo_root=repo)
    finally:
        sys.modules.pop("nv_m11_1_eh", None)

    assert val == "recovered" and exc is None
    assert rep.session.execution_status == ObservationExecutionState.COMPLETED.value
    exc_events = [e for e in rep.events if e.event_type == "function_exception"]
    assert any(e.exception_type == "KeyError" for e in exc_events)
    exits = [e.function for e in rep.events if e.event_type == "function_exit"]
    assert "inner" in exits and "outer" in exits


# --- M11.2 Final Acceptance Verification Tests ---


def test_m11_2_strict_max_events_small_limits(tmp_path: Path) -> None:
    repo = tmp_path / "small_lim"
    repo.mkdir()
    mod_path = repo / "s.py"
    mod_path.write_text(
        "def inner():\n    return 1\ndef run():\n    return sum(inner() for _ in range(5))\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_2_small_lim")
    try:
        for limit in (1, 2, 3, 10):
            out = tmp_path / f"trace_{limit}.jsonl"
            cfg = RuntimeObservationConfig(
                approved_roots=(repo.resolve(),),
                limits=RuntimeObservationLimits(max_events=limit),
            )
            val, exc, rep = observe_python_callable(
                mod.run, repo_root=repo, config=cfg, output_path=out
            )
            assert val == 5 and exc is None
            assert rep.session.event_count <= limit
            assert len(rep.events) <= limit
            assert rep.session.truncated is True
            assert rep.session.dropped_events >= 1
            persisted = [ln for ln in out.read_text(encoding="utf-8").splitlines() if ln.strip()]
            assert len(persisted) <= limit
            if limit >= 2:
                assert rep.validation_report is not None
                assert rep.validation_report.truncated is True
    finally:
        sys.modules.pop("nv_m11_2_small_lim", None)


def test_m11_2_cprofile_remains_operational_after_restore(tmp_path: Path) -> None:
    import cProfile

    repo = tmp_path / "cprof_repo"
    repo.mkdir()
    mod_path = repo / "cp.py"
    mod_path.write_text(
        "def before():\n    return 1\ndef during():\n    return 2\ndef after():\n    return 3\n",
        encoding="utf-8",
    )
    mod = _load_module(mod_path, "nv_m11_2_cprof")
    pr = cProfile.Profile()
    try:
        pr.enable()
        mod.before()
        val, exc, rep = observe_python_callable(mod.during, repo_root=repo)
        mod.after()
        pr.disable()
    finally:
        sys.modules.pop("nv_m11_2_cprof", None)

    assert val == 2 and exc is None
    assert rep.session.cleanup_error is None
    pr.create_stats()
    recorded_names = {k[2] for k in pr.stats}  # type: ignore[attr-defined]
    assert "before" in recorded_names
    assert "after" in recorded_names


def test_m11_2_flush_and_close_failure_with_target_exception(tmp_path: Path) -> None:
    cfg = RuntimeObservationConfig(approved_roots=(tmp_path.resolve(),))

    class FlushOnlyBroken:
        def write(self, data: str) -> int:
            return len(data)

        def flush(self) -> None:
            raise OSError("flush boom")

        def close(self) -> None:
            return None

    c1 = RuntimeEventCollector("flush_sess", cfg)
    c1._fh = FlushOnlyBroken()
    assert c1.record("session_start") is True
    c1.close()
    assert c1.write_failed is True and c1.interrupted is True
    c1.close()  # idempotent

    class CloseOnlyBroken:
        def write(self, data: str) -> int:
            return len(data)

        def flush(self) -> None:
            return None

        def close(self) -> None:
            raise OSError("close boom")

    c2 = RuntimeEventCollector("close_sess", cfg)
    c2._fh = CloseOnlyBroken()
    assert c2.record("session_start") is True
    c2.close()
    assert c2.write_failed is True and c2.interrupted is True
    c2.close()  # idempotent


def test_m11_2_import_cache_rejects_bad_sha_and_line_with_multiple_files(tmp_path: Path) -> None:
    import hashlib

    repo = tmp_path / "mcache"
    repo.mkdir()
    a = repo / "a.py"
    b = repo / "b.py"
    a.write_text("x = 1\n", encoding="utf-8")
    b.write_text("y = 2\nz = 3\n", encoding="utf-8")
    sha_a = hashlib.sha256(a.read_bytes()).hexdigest()
    sha_b = hashlib.sha256(b.read_bytes()).hexdigest()

    trace_file = tmp_path / "multi.jsonl"
    events = [
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t",
            event_id="e1",
            event_type="function_enter",
            file_path="a.py",
            file_sha256=sha_a,
            function="f",
            line=1,
        ),
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t",
            event_id="e2",
            event_type="function_enter",
            file_path="a.py",
            file_sha256="0" * 64,
            function="f",
            line=1,
        ),
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t",
            event_id="e3",
            event_type="function_enter",
            file_path="b.py",
            file_sha256=sha_b,
            function="g",
            line=99,
        ),
    ]
    trace_file.write_text(
        "\n".join(e.model_dump_json(exclude_none=True) for e in events) + "\n",
        encoding="utf-8",
    )
    rep = import_runtime_trace(trace_file, repo_root=repo)
    assert rep.stale is True
    assert rep.invalid_locations == 1
    assert rep.validation_status == "stale"
