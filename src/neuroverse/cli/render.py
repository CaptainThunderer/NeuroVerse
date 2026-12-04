"""Rich rendering of scan results for the terminal."""

from __future__ import annotations

from rich.console import Group, RenderableType
from rich.markup import escape
from rich.panel import Panel
from rich.table import Table

from neuroverse.models.common import HealthStatus
from neuroverse.models.result import ScanResult

_STATUS_STYLE = {
    HealthStatus.HEALTHY: "green",
    HealthStatus.WARNING: "yellow",
    HealthStatus.FAILED: "red",
    HealthStatus.UNKNOWN: "cyan",
    HealthStatus.NOT_TESTED: "dim",
}


def status_text(status: HealthStatus) -> str:
    return f"[{_STATUS_STYLE[status]}]{status.value}[/]"


def render_summary(result: ScanResult) -> Group:
    """Overview of a scan: repository, languages, frameworks, graph, warnings."""
    repo = result.repository
    stats = result.stats
    overview = Table.grid(padding=(0, 2))
    overview.add_row("Repository", escape(repo.name))
    overview.add_row("Path", escape(repo.root_path))
    if repo.git and repo.git.commit:
        branch = repo.git.branch or "(detached)"
        overview.add_row("Git", f"{escape(branch)} @ {repo.git.commit[:12]}")
    overview.add_row("Files", f"{stats.files_total} ({stats.files_hashed} hashed)")
    overview.add_row("Python modules", f"{stats.python_modules} ({stats.imports_total} imports)")
    overview.add_row("Dependencies", str(stats.dependencies_total))
    overview.add_row("Routes / API calls", f"{stats.routes} / {stats.api_calls}")
    overview.add_row("Findings", str(stats.findings))
    overview.add_row("Graph", f"{stats.graph_nodes} nodes, {stats.graph_edges} edges")
    overview.add_row("Ignored entries", str(stats.ignored_entries))
    overview.add_row("Health", status_text(result.health.status))
    overview.add_row("Duration", f"{stats.duration_seconds:.2f}s")

    parts: list[RenderableType] = [Panel(overview, title="NEUROVERSE scan", expand=False)]

    if result.languages:
        table = Table(title="Languages", title_justify="left")
        table.add_column("Language")
        table.add_column("Category")
        table.add_column("Files", justify="right")
        for lang in result.languages[:10]:
            table.add_row(lang.language, lang.category.value, str(lang.file_count))
        parts.append(table)

    if result.frameworks:
        table = Table(title="Frameworks (evidence-based)", title_justify="left")
        table.add_column("Framework")
        table.add_column("Category")
        table.add_column("Evidence", justify="right")
        for fw in result.frameworks:
            table.add_row(fw.name, fw.category, str(fw.evidence_count))
        parts.append(table)

    if result.warnings:
        table = Table(title=f"Warnings ({len(result.warnings)})", title_justify="left")
        table.add_column("Code")
        table.add_column("Path")
        table.add_column("Message")
        for warning in result.warnings[:15]:
            table.add_row(warning.code, escape(warning.path or "-"), escape(warning.message))
        parts.append(table)
        if len(result.warnings) > 15:
            parts.append(f"[dim]... and {len(result.warnings) - 15} more (see JSON output)[/]")
    return Group(*parts)


def render_health(result: ScanResult) -> Group:
    health = result.health
    table = Table(title="Dimensions", title_justify="left")
    table.add_column("Dimension")
    table.add_column("Status")
    table.add_column("Explanation")
    for dim in health.dimensions:
        table.add_row(dim.name, status_text(dim.status), dim.explanation)
    score = "none (no evidence)" if health.score is None else f"{health.score:.1f}"
    header = Panel(
        f"Overall: {status_text(health.status)}   Score: {score}\n{escape(health.explanation)}",
        title="Project health",
    )
    return Group(header, table)


def render_api(result: ScanResult) -> Group:
    """Routes, frontend calls, their matches and the derived findings."""
    api = result.api
    parts: list[RenderableType] = []

    routes = Table(title=f"Backend routes ({len(api.routes)})", title_justify="left")
    for column in ("Method", "Path", "Framework", "Conf.", "Location"):
        routes.add_column(column, overflow="fold")
    for route in api.routes:
        routes.add_row(
            route.method, escape(route.path), route.framework, route.confidence.value,
            escape(f"{route.file}:{route.line}"),
        )  # fmt: skip
    parts.append(routes)

    calls = Table(title=f"Frontend API calls ({len(api.calls)})", title_justify="left")
    for column in ("Lib", "Method", "Path", "Conf.", "Notes", "Location"):
        calls.add_column(column, overflow="fold")
    for call in api.calls:
        notes = [n for n, on in (("dynamic", call.dynamic), ("external", call.external),
                                 ("base unresolved", call.base_unknown)) if on]  # fmt: skip
        calls.add_row(
            call.library, call.method or "?", escape(call.path or call.raw),
            call.confidence.value, ", ".join(notes) or "-", escape(f"{call.file}:{call.line}"),
        )  # fmt: skip
    parts.append(calls)

    by_call = {c.id: c for c in api.calls}
    by_route = {r.id: r for r in api.routes}
    matches = Table(title=f"Matches ({len(api.matches)})", title_justify="left")
    for column in ("Status", "Call", "Route", "Why"):
        matches.add_column(column, overflow="fold")
    style = {"confirmed": "green", "heuristic": "yellow", "method_mismatch": "red"}
    for match in api.matches:
        call, route = by_call[match.call_id], by_route[match.route_id]
        matches.add_row(
            f"[{style[match.status.value]}]{match.status.value}[/]",
            escape(f"{call.method or '?'} {call.path}"),
            escape(f"{route.method} {route.path}"),
            escape(match.reason),
        )
    parts.append(matches)

    findings = Table(title=f"Findings ({len(result.findings)})", title_justify="left")
    for column in ("Severity", "Kind", "ID", "Message"):
        findings.add_column(column, overflow="fold")
    for finding in result.findings:
        color = "yellow" if finding.severity.value == "warning" else "cyan"
        findings.add_row(
            f"[{color}]{finding.severity.value}[/]", finding.kind.value, finding.id,
            escape(finding.message),
        )  # fmt: skip
    parts.append(findings)
    return Group(*parts)
