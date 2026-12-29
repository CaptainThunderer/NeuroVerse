"""NEUROVERSE V3 (M14) — Dynamic Data-Flow & Conservative Taint Intelligence.

Correlates validated schema ``1.0``/``1.1`` runtime trace events with static taint
source/sink classifications and advisory-only sanitizers.

Privacy guarantee:
- Operates solely on event metadata (function identity, caller/callee, file, line,
  event_type, provenance, sequence) — never stores or emits raw argument values,
  return values, local variables, credentials, or exception messages.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from neuroverse.intelligence.runtime_trace import RuntimeTraceEvent

_SOURCE_HINTS: tuple[str, ...] = ("request", "input", "recv", "read_body", "getenv", "environ")
_SINK_HINTS: tuple[str, ...] = ("execute", "system", "popen", "eval", "exec", "render_template")
_ADVISORY_SANITIZER_HINTS: tuple[str, ...] = (
    "html.escape",
    "bleach.clean",
    "shlex.quote",
    "path.basename",
    "encodeuricomponent",
    "dompurify",
)


@dataclass(frozen=True, slots=True)
class DynamicFlowFinding:
    finding_id: str
    source_event_id: str
    sink_event_id: str
    source_function: str
    sink_function: str
    source_location: str | None
    sink_location: str | None
    path_functions: tuple[str, ...]
    confidence: str  # "low" | "medium"
    provenance: str
    advisory_sanitizer_seen: bool
    reason: str


@dataclass(frozen=True, slots=True)
class DynamicTaintReport:
    findings: tuple[DynamicFlowFinding, ...]
    sources_observed: int
    sinks_observed: int
    events_analyzed: int
    truncated: bool
    note: str = (
        "Dynamic taint findings reflect instrumented source/sink observations within a "
        "single trace only. They do not prove universal dynamic taint coverage or runtime "
        "exploitability. Built-in sanitizers remain advisory-only."
    )


def _loc(ev: RuntimeTraceEvent) -> str | None:
    if ev.file_path and ev.line:
        return f"{ev.file_path}:{ev.line}"
    return ev.file_path


def _is_source(ev: RuntimeTraceEvent) -> bool:
    name = (ev.callee or ev.function or "").lower()
    return any(h in name for h in _SOURCE_HINTS)


def _is_sink(ev: RuntimeTraceEvent) -> bool:
    name = (ev.callee or ev.function or "").lower()
    return any(h in name for h in _SINK_HINTS)


def _is_sanitizer(ev: RuntimeTraceEvent) -> bool:
    name = (ev.callee or ev.function or "").lower()
    return any(h in name for h in _ADVISORY_SANITIZER_HINTS)


def analyze_dynamic_taint(
    events: Sequence[RuntimeTraceEvent],
    *,
    max_findings: int = 200,
    trace_provenance: str = "external_import",
) -> DynamicTaintReport:
    """Conservatively derive dynamic source-to-sink observations from ordered trace events."""
    ordered = sorted(
        events,
        key=lambda e: (e.sequence if e.sequence is not None else 0, e.event_id),
    )
    active_sources: list[RuntimeTraceEvent] = []
    seen_sanitizer = False
    sources_observed = 0
    sinks_observed = 0
    findings: list[DynamicFlowFinding] = []
    truncated = False

    for ev in ordered:
        if ev.event_type == "observation_truncated":
            truncated = True
            continue
        if _is_sanitizer(ev):
            seen_sanitizer = True
        if _is_source(ev):
            sources_observed += 1
            if len(active_sources) < 50:
                active_sources.append(ev)
        if _is_sink(ev):
            sinks_observed += 1
            if active_sources:
                src_ev = active_sources[-1]
                if len(findings) >= max_findings:
                    truncated = True
                    continue
                src_fn = src_ev.callee or src_ev.function or "<unknown>"
                sink_fn = ev.callee or ev.function or "<unknown>"
                findings.append(
                    DynamicFlowFinding(
                        finding_id=f"dt:{src_ev.event_id}->{ev.event_id}",
                        source_event_id=src_ev.event_id,
                        sink_event_id=ev.event_id,
                        source_function=src_fn,
                        sink_function=sink_fn,
                        source_location=_loc(src_ev),
                        sink_location=_loc(ev),
                        path_functions=(src_fn, sink_fn),
                        confidence="low" if seen_sanitizer else "medium",
                        provenance=ev.provenance or trace_provenance,
                        advisory_sanitizer_seen=seen_sanitizer,
                        reason=(
                            "Observed source call followed by sink call in same trace "
                            + (
                                "(advisory sanitizer observed; not cleared)."
                                if seen_sanitizer
                                else "."
                            )
                        ),
                    )
                )

    return DynamicTaintReport(
        findings=tuple(findings),
        sources_observed=sources_observed,
        sinks_observed=sinks_observed,
        events_analyzed=len(ordered),
        truncated=truncated,
    )
