"""Tests for NEUROVERSE V3 Workstreams B/C/D (M13 Node.js detection, M14 dynamic taint)."""

from __future__ import annotations

from neuroverse.intelligence.dynamic_taint import analyze_dynamic_taint
from neuroverse.intelligence.js_runtime_observer import detect_node_runtime
from neuroverse.intelligence.runtime_trace import OBSERVATION_SCHEMA_VERSION, RuntimeTraceEvent


def test_detect_node_runtime_never_crashes(monkeypatch) -> None:
    caps = detect_node_runtime()
    assert isinstance(caps.available, bool)
    assert caps.reason

    import neuroverse.intelligence.js_runtime_observer as jro

    monkeypatch.setattr(jro.shutil, "which", lambda name: None)
    missing = detect_node_runtime()
    assert missing.available is False
    assert missing.native_typescript_supported is False


def test_dynamic_taint_detects_source_to_sink_and_keeps_sanitizer_advisory() -> None:
    events = [
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t1",
            event_id="e0",
            sequence=0,
            event_type="call_observed",
            file_path="app.py",
            line=10,
            function="handler",
            callee="request.args.get",
            provenance="isolated_runtime_observation",
        ),
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t1",
            event_id="e1",
            sequence=1,
            event_type="call_observed",
            file_path="app.py",
            line=11,
            function="handler",
            callee="html.escape",
            provenance="isolated_runtime_observation",
        ),
        RuntimeTraceEvent(
            schema_version=OBSERVATION_SCHEMA_VERSION,
            trace_id="t1",
            event_id="e2",
            sequence=2,
            event_type="call_observed",
            file_path="app.py",
            line=12,
            function="handler",
            callee="cursor.execute",
            provenance="isolated_runtime_observation",
        ),
    ]
    rep = analyze_dynamic_taint(events)
    assert rep.sources_observed == 1
    assert rep.sinks_observed == 1
    assert len(rep.findings) == 1
    f = rep.findings[0]
    assert f.advisory_sanitizer_seen is True
    assert f.confidence == "low"
    assert f.provenance == "isolated_runtime_observation"
