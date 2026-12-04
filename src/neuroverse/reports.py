"""Diagnostic report generation (Markdown and JSON)."""

from __future__ import annotations

from typing import Any

from neuroverse.models.result import ScanResult
from neuroverse.redaction import redact_secrets


def generate_markdown_report(result: ScanResult) -> str:
    """Generate a comprehensive, evidence-backed Markdown diagnostic report."""
    sa = result.static_analysis
    complexity_warnings = [c for c in sa.complexity_metrics if c.exceeded_thresholds]

    lines: list[str] = [
        f"# NEUROVERSE Diagnostic Report — {result.repository.name}",
        "",
        f"- **Scanned at**: `{result.scanned_at.isoformat()}`",
        f"- **Root**: `{result.repository.root_path}`",
        f"- **Health**: `{result.health.status.value}`"
        + (
            f" (Score: **{result.health.score}**/100)"
            if result.health.score is not None
            else " (No numeric score)"
        ),
        f"- **Summary**: {result.health.explanation}",
        "",
        "## Repository Metrics",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Files scanned | {result.stats.files_total} |",
        f"| Python / JS-TS modules | {result.stats.python_modules} |",
        f"| Dependencies | {result.stats.dependencies_total} |",
        f"| Backend routes | {result.stats.routes} |",
        f"| Frontend API calls | {result.stats.api_calls} |",
        f"| API matches | {result.stats.api_matches} |",
        f"| Circular dependencies | {len(result.architecture.circular_dependencies)} |",
        f"| Strongly connected components | {len(sa.sccs)} |",
        f"| Dead code candidates | {len(sa.dead_code)} |",
        f"| Complexity warnings | {len(complexity_warnings)} |",
        f"| Code hotspots | {len(sa.hotspots)} |",
        f"| Boundary violations | {len(sa.boundary_violations)} |",
        f"| Discovered test suites | {len(result.tests.discovered_suites)} |",
        f"| Findings | {len(result.findings)} |",
        "",
    ]

    if result.frameworks:
        lines += ["## Detected Frameworks", ""]
        for fw in result.frameworks:
            lines.append(
                f"- **{fw.name}** ({fw.language}, {fw.category}) — "
                f"confidence: `{fw.confidence.value}`"
            )
        lines.append("")

    if result.health.dimensions:
        lines += [
            "## Health Dimensions",
            "",
            "| Dimension | Status | Explanation |",
            "|---|---|---|",
        ]
        for d in result.health.dimensions:
            lines.append(f"| `{d.name}` | `{d.status.value}` | {d.explanation} |")
        lines.append("")

    if result.tests.latest_run is not None:
        tr = result.tests.latest_run
        lines += [
            "## Latest Test Execution",
            "",
            f"- **Framework**: `{tr.framework.value}`",
            f"- **Totals**: {tr.passed} passed, {tr.failed} failed, "
            f"{tr.skipped} skipped, {tr.errors} errors ({tr.duration_seconds}s)",
            "",
        ]

    if result.architecture.features:
        lines += ["## Discovered Features / Subsystems", ""]
        for feat in result.architecture.features:
            lines.append(
                f"- **{feat.name}** (`{feat.kind}`): {len(feat.file_paths)} file(s), "
                f"{len(feat.route_ids)} route(s), {len(feat.test_paths)} test(s), "
                f"{len(feat.finding_ids)} finding(s)"
            )
        lines.append("")

    if result.api.routes or result.api.calls:
        lines += [
            "## API Surface Summary",
            "",
            f"- **Routes discovered**: {len(result.api.routes)}",
            f"- **Frontend API calls**: {len(result.api.calls)}",
            f"- **Matched endpoints**: {len(result.api.matches)}",
            "",
        ]

    if sa.hotspots:
        lines += [
            "## Top Code Hotspots (Structural Coupling & Complexity)",
            "",
            "| Rank | Path | Score | Indicators |",
            "|---|---|---|---|",
        ]
        for h in sa.hotspots[:10]:
            detail = ", ".join(h.explanations[:3]) if h.explanations else "structural concentration"
            lines.append(f"| #{h.rank} | `{h.path}` | {h.score}/100 | {detail} |")
        lines.append("")

    if complexity_warnings:
        lines += ["## Complexity Threshold Warnings", ""]
        for cm in complexity_warnings[:15]:
            lines.append(
                f"- `{cm.path}:{cm.line}` (`{cm.kind}` `{cm.name}`): "
                f"{cm.explanation or ', '.join(cm.exceeded_thresholds)}"
            )
        lines.append("")

    if result.architecture.circular_dependencies or sa.sccs:
        lines += ["## Circular Dependencies & Strongly Connected Components", ""]
        for scc in sa.sccs[:10]:
            tag = "confirmed" if scc.all_confirmed else "mixed/heuristic"
            lines.append(
                f"- **SCC ({len(scc.modules)} modules, {scc.edge_count} edges, {tag})**: "
                + ", ".join(f"`{m}`" for m in scc.modules)
            )
        for cyc in result.architecture.circular_dependencies[:10]:
            tag = "confirmed" if cyc.all_confirmed else "heuristic"
            lines.append(f"- Cycle ({tag}): `{' -> '.join(cyc.cycle)}`")
        lines.append("")

    if sa.dead_code:
        confirmed_dc = sum(1 for d in sa.dead_code if d.confidence.value == "confirmed")
        likely_dc = sum(1 for d in sa.dead_code if d.confidence.value == "likely")
        uncertain_dc = sum(1 for d in sa.dead_code if d.confidence.value == "uncertain")
        lines += [
            "## Unused Code Candidates (Static Estimate)",
            "",
            f"- Confirmed imports: {confirmed_dc} | Likely unused: {likely_dc} | "
            f"Uncertain: {uncertain_dc}",
        ]
        for dc in sa.dead_code[:12]:
            lines.append(
                f"- `{dc.path}:{dc.line}` [`{dc.confidence.value}` `{dc.kind.value}`] "
                f"`{dc.symbol_name}` — {dc.reason}"
            )
        lines.append("")

    if sa.boundary_violations:
        lines += ["## Architecture Boundary Findings", ""]
        for bv in sa.boundary_violations[:12]:
            loc = f"{bv.path}:{bv.line}" if bv.path and bv.line else (bv.path or "repo")
            lines.append(f"- `{loc}` [`{bv.severity.value}`] **{bv.title}** — {bv.message}")
        lines.append("")

    if result.findings:
        lines += ["## Diagnostic Findings", ""]
        for f in result.findings:
            lines.append(f"### [{f.severity.value.upper()}] {f.title}")
            lines.append(
                f"- **ID**: `{f.id}` | **Kind**: `{f.kind.value}` | "
                f"**Confidence**: `{f.confidence.value}`"
            )
            lines.append(f"- {redact_secrets(f.message)}")
            for ev in f.evidence[:3]:
                loc = f"{ev.path}:{ev.line}" if ev.path and ev.line else (ev.path or "repo")
                lines.append(
                    f"  - Evidence (`{ev.analyzer}` @ `{loc}`): {redact_secrets(ev.detail)}"
                )
            lines.append("")
    else:
        lines += ["## Diagnostic Findings", "", "No diagnostic findings were recorded.", ""]

    return "\n".join(lines)


def generate_json_report(result: ScanResult) -> dict[str, Any]:
    """Generate a structured JSON diagnostic report combining scan metrics and static analysis."""
    return {
        "schema_version": result.schema_version,
        "scanned_at": result.scanned_at.isoformat(),
        "repository": result.repository.model_dump(mode="json"),
        "health": result.health.model_dump(mode="json"),
        "stats": result.stats.model_dump(mode="json"),
        "frameworks": [fw.model_dump(mode="json") for fw in result.frameworks],
        "api_summary": {
            "routes": len(result.api.routes),
            "calls": len(result.api.calls),
            "matches": len(result.api.matches),
        },
        "architecture": result.architecture.model_dump(mode="json"),
        "static_analysis": result.static_analysis.model_dump(mode="json"),
        "findings": [f.model_dump(mode="json") for f in result.findings],
        "markdown": generate_markdown_report(result),
    }
