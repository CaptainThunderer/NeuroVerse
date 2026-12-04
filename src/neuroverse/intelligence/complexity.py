"""M14.4 — Deterministic code complexity metrics and threshold warnings."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

from neuroverse.models.code import ModuleInfo, ParseStatus, SymbolKind
from neuroverse.models.config import ScanConfig
from neuroverse.models.findings import Severity
from neuroverse.models.intelligence import ComplexityMetric


def _metric_id(target_id: str) -> str:
    return f"cx:{hashlib.sha256(target_id.encode('utf-8')).hexdigest()[:12]}"


def analyze_complexity(
    modules: Sequence[ModuleInfo],
    config: ScanConfig | None = None,
) -> list[ComplexityMetric]:
    """Compute deterministic complexity metrics for functions, methods, classes, and modules.

    Unsupported metrics are left ``None`` rather than reported as zero.
    """
    cfg = config or ScanConfig()
    metrics: list[ComplexityMetric] = []

    for mod in modules:
        if mod.parse_status is not ParseStatus.PARSED:
            continue

        methods_by_class: dict[str, list[float]] = {}
        method_counts: dict[str, int] = {}
        fn_scores: list[float] = []

        for sym in mod.symbols:
            if sym.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD):
                if sym.kind is SymbolKind.METHOD and sym.parent:
                    nid = f"method:{mod.path}:{sym.parent}.{sym.name}"
                    display = f"{sym.parent}.{sym.name}"
                    method_counts[sym.parent] = method_counts.get(sym.parent, 0) + 1
                else:
                    nid = f"func:{mod.path}:{sym.name}"
                    display = sym.name

                cc = sym.cyclomatic_complexity
                depth = sym.nesting_depth
                lcnt = sym.line_count
                pcnt = len(sym.parameters)

                exceeded: list[str] = []
                if cc is not None and cc > cfg.cyclomatic_warning_threshold:
                    exceeded.append(f"cyclomatic {cc} > {cfg.cyclomatic_warning_threshold}")
                if lcnt is not None and lcnt > cfg.function_length_warning_threshold:
                    exceeded.append(f"length {lcnt}L > {cfg.function_length_warning_threshold}L")
                if depth is not None and depth > cfg.nesting_warning_threshold:
                    exceeded.append(f"nesting {depth} > {cfg.nesting_warning_threshold}")
                if pcnt > cfg.parameter_warning_threshold:
                    exceeded.append(f"params {pcnt} > {cfg.parameter_warning_threshold}")

                struct_val: float | None = None
                if cc is not None or lcnt is not None or depth is not None:
                    struct_val = round(
                        (cc or 1) * 1.5 + (depth or 0) * 2.0 + ((lcnt or 1) / 15.0) + pcnt * 0.8,
                        2,
                    )
                    fn_scores.append(struct_val)
                    if sym.kind is SymbolKind.METHOD and sym.parent:
                        methods_by_class.setdefault(sym.parent, []).append(struct_val)

                parts: list[str] = []
                if cc is not None:
                    parts.append(f"CC={cc}")
                if depth is not None:
                    parts.append(f"nesting={depth}")
                if lcnt is not None:
                    parts.append(f"{lcnt}L")
                parts.append(f"{pcnt} params")
                if exceeded:
                    parts.append("exceeds: " + ", ".join(exceeded))

                metrics.append(
                    ComplexityMetric(
                        id=_metric_id(nid),
                        target_id=nid,
                        name=display,
                        kind=sym.kind.value,
                        language=mod.language,
                        path=mod.path,
                        line=sym.line,
                        end_line=sym.end_line,
                        cyclomatic_complexity=cc,
                        line_count=lcnt,
                        nesting_depth=depth,
                        parameter_count=pcnt,
                        method_count=None,
                        structural_complexity=struct_val,
                        exceeded_thresholds=exceeded,
                        severity=Severity.WARNING if exceeded else Severity.INFO,
                        explanation="; ".join(parts),
                    )
                )

        # Class entries
        for sym in mod.symbols:
            if sym.kind is not SymbolKind.CLASS:
                continue
            nid = f"class:{mod.path}:{sym.name}"
            mcnt = method_counts.get(sym.name, 0)
            mscores = methods_by_class.get(sym.name, [])
            struct_val = round(sum(mscores) + mcnt * 1.2, 2) if (mscores or mcnt > 0) else None
            exceeded = []
            if mcnt > cfg.class_methods_warning_threshold:
                exceeded.append(f"methods {mcnt} > {cfg.class_methods_warning_threshold}")
            parts = [f"{mcnt} method(s)"]
            if sym.line_count is not None:
                parts.append(f"{sym.line_count}L")
            if exceeded:
                parts.append("exceeds: " + ", ".join(exceeded))
            metrics.append(
                ComplexityMetric(
                    id=_metric_id(nid),
                    target_id=nid,
                    name=sym.name,
                    kind="class",
                    language=mod.language,
                    path=mod.path,
                    line=sym.line,
                    end_line=sym.end_line,
                    cyclomatic_complexity=None,
                    line_count=sym.line_count,
                    nesting_depth=None,
                    parameter_count=None,
                    method_count=mcnt,
                    structural_complexity=struct_val,
                    exceeded_thresholds=exceeded,
                    severity=Severity.WARNING if exceeded else Severity.INFO,
                    explanation="; ".join(parts),
                )
            )

        # Module entry
        mod_nid = f"module:{mod.path}" if mod.language == "python" else f"file:{mod.path}"
        mod_lcnt = mod.line_count
        mod_exceeded: list[str] = []
        if mod_lcnt is not None and mod_lcnt > cfg.module_size_warning_threshold:
            mod_exceeded.append(f"module lines {mod_lcnt} > {cfg.module_size_warning_threshold}")
        mod_struct: float | None = None
        if mod_lcnt is not None or fn_scores:
            mod_struct = round(
                sum(fn_scores)
                + len(mod.symbols) * 0.6
                + len(mod.imports) * 0.4
                + ((mod_lcnt or 0) / 40.0),
                2,
            )
        mod_parts = [f"{len(mod.symbols)} symbols", f"{len(mod.imports)} imports"]
        if mod_lcnt is not None:
            mod_parts.append(f"{mod_lcnt}L")
        if mod_exceeded:
            mod_parts.append("exceeds: " + ", ".join(mod_exceeded))
        metrics.append(
            ComplexityMetric(
                id=_metric_id(mod_nid),
                target_id=mod_nid,
                name=mod.name,
                kind="module",
                language=mod.language,
                path=mod.path,
                line=1,
                end_line=mod_lcnt,
                cyclomatic_complexity=None,
                line_count=mod_lcnt,
                nesting_depth=None,
                parameter_count=None,
                method_count=None,
                structural_complexity=mod_struct,
                exceeded_thresholds=mod_exceeded,
                severity=Severity.WARNING if mod_exceeded else Severity.INFO,
                explanation="; ".join(mod_parts),
            )
        )

    metrics.sort(
        key=lambda m: (
            -(m.structural_complexity or 0.0),
            -(m.cyclomatic_complexity or 0),
            m.path,
            m.line,
        )
    )
    return metrics
