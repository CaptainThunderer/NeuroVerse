"""Diagnostic report generation (Markdown and JSON)."""

from __future__ import annotations

from neuroverse.models.result import ScanResult
from neuroverse.redaction import redact_secrets


def generate_markdown_report(result: ScanResult) -> str:
    """Generate a comprehensive, evidence-backed Markdown diagnostic report."""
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
        f"| Python modules | {result.stats.python_modules} |",
        f"| Dependencies | {result.stats.dependencies_total} |",
        f"| Backend routes | {result.stats.routes} |",
        f"| Frontend API calls | {result.stats.api_calls} |",
        f"| API matches | {result.stats.api_matches} |",
        f"| Circular dependencies | {len(result.architecture.circular_dependencies)} |",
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
