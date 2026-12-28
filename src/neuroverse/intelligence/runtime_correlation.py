"""Deterministic, read-only correlation between static functions and runtime trace events.

Rules:
- Only unambiguous 1:1 matches are classified as ``both``.
- Ambiguous matches preserve their full ``candidates`` tuple.
- Unmatched static functions are classified as ``static_only`` (never as dead code).
- Unmatched runtime functions are classified as ``runtime_only``.
- Never mutates static graph edges or promotes runtime observations to static truth.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from neuroverse.intelligence.runtime_trace import RuntimeTraceEvent


@dataclass(frozen=True, slots=True)
class StaticFunctionRef:
    id: str
    path: str
    name: str
    qualname: str | None = None
    line: int | None = None


@dataclass(frozen=True, slots=True)
class CorrelationEntry:
    status: str  # "both" | "static_only" | "runtime_only" | "ambiguous" | "unresolved"
    runtime_key: str | None
    file_path: str | None
    function: str | None
    static_id: str | None = None
    candidates: tuple[str, ...] = ()
    observed_count: int = 0
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RuntimeCorrelationReport:
    entries: tuple[CorrelationEntry, ...]
    both_count: int
    static_only_count: int
    runtime_only_count: int
    ambiguous_count: int
    unresolved_count: int
    note: str = (
        "Not observed during a runtime session does NOT mean unreachable or dead code. "
        "Correlation preserves static and runtime provenance independently."
    )


_FUNCTION_EVENT_TYPES: frozenset[str] = frozenset(
    {"function_enter", "function_exit", "function_exception", "call", "return"}
)


def _norm_path(raw: str) -> str:
    return raw.replace("\\", "/")


def _tail_name(name: str) -> str:
    return name.rsplit(".", 1)[-1]


def correlate_runtime_with_static(
    static_functions: Sequence[StaticFunctionRef],
    trace_events: Sequence[RuntimeTraceEvent],
) -> RuntimeCorrelationReport:
    """Correlate validated runtime trace events against statically discovered functions."""
    by_path_and_qual: dict[tuple[str, str], list[StaticFunctionRef]] = defaultdict(list)
    by_path_and_name: dict[tuple[str, str], list[StaticFunctionRef]] = defaultdict(list)
    for fn in static_functions:
        norm = _norm_path(fn.path)
        if fn.qualname:
            by_path_and_qual[(norm, fn.qualname)].append(fn)
        by_path_and_name[(norm, fn.name)].append(fn)

    runtime_counts: dict[tuple[str | None, str | None], int] = defaultdict(int)
    for ev in trace_events:
        if ev.event_type not in _FUNCTION_EVENT_TYPES:
            continue
        if ev.file_path is None and ev.function is None:
            runtime_counts[(None, None)] += 1
            continue
        norm_file = _norm_path(ev.file_path) if ev.file_path else None
        runtime_counts[(norm_file, ev.function)] += 1

    entries: list[CorrelationEntry] = []
    matched_static_ids: set[str] = set()
    both_count = 0
    runtime_only_count = 0
    ambiguous_count = 0
    unresolved_count = 0

    for (norm_file, fn_name), count in sorted(
        runtime_counts.items(), key=lambda item: (item[0][0] or "", item[0][1] or "")
    ):
        if norm_file is None or fn_name is None:
            unresolved_count += 1
            entries.append(
                CorrelationEntry(
                    status="unresolved",
                    runtime_key=f"{norm_file or '<unknown>'}:{fn_name or '<unknown>'}",
                    file_path=norm_file,
                    function=fn_name,
                    observed_count=count,
                    reason="Missing repository-relative file_path or function identity.",
                )
            )
            continue

        runtime_key = f"{norm_file}:{fn_name}"
        exact_matches = by_path_and_qual.get((norm_file, fn_name), [])
        if not exact_matches:
            exact_matches = by_path_and_name.get((norm_file, fn_name), [])
        if not exact_matches:
            tail = _tail_name(fn_name)
            exact_matches = by_path_and_name.get((norm_file, tail), [])

        if len(exact_matches) == 1:
            target = exact_matches[0]
            matched_static_ids.add(target.id)
            both_count += 1
            entries.append(
                CorrelationEntry(
                    status="both",
                    runtime_key=runtime_key,
                    file_path=norm_file,
                    function=fn_name,
                    static_id=target.id,
                    candidates=(target.id,),
                    observed_count=count,
                    reason="Unambiguous match on repository-relative path and function identity.",
                )
            )
        elif len(exact_matches) > 1:
            ambiguous_count += 1
            cands = tuple(sorted(m.id for m in exact_matches))
            entries.append(
                CorrelationEntry(
                    status="ambiguous",
                    runtime_key=runtime_key,
                    file_path=norm_file,
                    function=fn_name,
                    candidates=cands,
                    observed_count=count,
                    reason="Multiple static functions share this path and name.",
                )
            )
        else:
            runtime_only_count += 1
            entries.append(
                CorrelationEntry(
                    status="runtime_only",
                    runtime_key=runtime_key,
                    file_path=norm_file,
                    function=fn_name,
                    observed_count=count,
                    reason="Observed at runtime with no matching static function identity.",
                )
            )

    static_only_count = 0
    for fn in sorted(static_functions, key=lambda f: (f.path, f.name, f.id)):
        if fn.id in matched_static_ids:
            continue
        static_only_count += 1
        entries.append(
            CorrelationEntry(
                status="static_only",
                runtime_key=None,
                file_path=_norm_path(fn.path),
                function=fn.qualname or fn.name,
                static_id=fn.id,
                candidates=(fn.id,),
                observed_count=0,
                reason="Statically discovered; not observed in this runtime trace.",
            )
        )

    return RuntimeCorrelationReport(
        entries=tuple(entries),
        both_count=both_count,
        static_only_count=static_only_count,
        runtime_only_count=runtime_only_count,
        ambiguous_count=ambiguous_count,
        unresolved_count=unresolved_count,
    )
