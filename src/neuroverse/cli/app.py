"""Typer command-line interface."""

import json
import logging
import sys
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.markup import escape

from neuroverse._version import SCHEMA_VERSION, __version__
from neuroverse.cli.render import render_api, render_health, render_summary
from neuroverse.config import ScanConfig
from neuroverse.errors import NeuroverseError
from neuroverse.graph.builder import validate_graph
from neuroverse.graph.serialization import (
    build_graph_document,
    dump_graph_document,
    dump_scan_result,
    load_document,
    write_text_atomic,
)
from neuroverse.models.common import NeuroModel
from neuroverse.models.graph import GraphDocument
from neuroverse.models.result import ScanResult
from neuroverse.scanner.pipeline import ScanProgress, scan_repository
from neuroverse.viz import launch_browser_visualization

app = typer.Typer(
    name="neuroverse",
    help=(
        "NEUROVERSE: offline, read-only software repository intelligence "
        "and 3D architecture visualization."
    ),
    no_args_is_help=True,
    add_completion=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)

err = Console(stderr=True)
out = Console()

PathArg = Annotated[
    Path, typer.Argument(help="Repository directory to scan.", show_default="current directory")
]
ExcludeOpt = Annotated[
    Optional[list[str]],
    typer.Option("--exclude", "-x", help="Extra gitignore-style pattern to exclude (repeatable)."),
]
GitignoreOpt = Annotated[
    bool, typer.Option("--gitignore/--no-gitignore", help="Honour .gitignore files.")
]
MaxSizeOpt = Annotated[
    int,
    typer.Option("--max-file-size", min=1, help="Skip files above this many bytes."),
]
DisableOpt = Annotated[
    Optional[list[str]],
    typer.Option("--disable-analyzer", help="Disable an analyzer by name (repeatable)."),
]
BroadOpt = Annotated[
    bool, typer.Option("--allow-broad-root", help="Allow scanning your home directory.")
]
JsonOpt = Annotated[bool, typer.Option("--json", help="Print JSON to stdout instead of tables.")]
OutputOpt = Annotated[
    Optional[Path],
    typer.Option("--output", "-o", help="Write JSON to this file."),
]


def _fail(message: str) -> typer.Exit:
    err.print(f"[red]error:[/] {escape(message)}")
    return typer.Exit(code=1)


def _config(
    exclude: list[str] | None,
    gitignore: bool,
    max_file_size: int,
    disable_analyzer: list[str] | None,
    allow_broad_root: bool,
) -> ScanConfig:
    return ScanConfig(
        extra_excludes=list(exclude or []),
        respect_gitignore=gitignore,
        max_file_size_bytes=max_file_size,
        disabled_analyzers=list(disable_analyzer or []),
        allow_broad_root=allow_broad_root,
    )


def _run_scan(path: Path, config: ScanConfig, *, quiet: bool) -> ScanResult:
    try:
        if quiet:
            return scan_repository(path, config)
        with err.status("Scanning...") as status:

            def on_progress(update: ScanProgress) -> None:
                status.update(f"Scanning... {update.stage}")

            return scan_repository(path, config, progress=on_progress)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc


def _emit(text: str) -> None:
    sys.stdout.write(text)
    sys.stdout.flush()


def _write(path: Path, text: str, root: str) -> None:
    try:
        write_text_atomic(path, text)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc
    try:
        inside = path.resolve().is_relative_to(Path(root))
    except OSError:
        inside = False
    if inside:
        err.print(
            "[yellow]note:[/] output was written inside the scanned repository; "
            "add it to .gitignore or --exclude it on the next scan."
        )
    err.print(f"Wrote {escape(str(path))}")


def _version_callback(value: bool) -> None:
    if value:
        out.print(f"neuroverse {__version__} (schema {SCHEMA_VERSION})")
        raise typer.Exit(code=0)


@app.callback()
def _root(
    verbose: Annotated[bool, typer.Option("--verbose", "-v", help="Enable debug logging.")] = False,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            help="Show the package and JSON schema versions and exit.",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )


@app.command()
def scan(
    path: PathArg = Path("."),
    output: OutputOpt = None,
    graph_output: Annotated[
        Optional[Path],
        typer.Option("--graph-output", help="Also write the standalone graph document."),
    ] = None,
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    max_file_size: MaxSizeOpt = 2 * 1024 * 1024,
    disable_analyzer: DisableOpt = None,
    allow_broad_root: BroadOpt = False,
    json_output: Annotated[
        bool, typer.Option("--json", help="Print the scan JSON to stdout.")
    ] = False,
) -> None:
    """Scan a repository (read-only) and summarize its structure."""
    config = _config(exclude, gitignore, max_file_size, disable_analyzer, allow_broad_root)
    result = _run_scan(path, config, quiet=json_output)
    if output is not None:
        _write(output, dump_scan_result(result), result.repository.root_path)
    if graph_output is not None:
        _write(
            graph_output,
            dump_graph_document(build_graph_document(result)),
            result.repository.root_path,
        )
    if json_output:
        _emit(dump_scan_result(result))
    else:
        out.print(render_summary(result))


@app.command()
def graph(
    path: PathArg = Path("."),
    output: OutputOpt = None,
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    max_file_size: MaxSizeOpt = 2 * 1024 * 1024,
    disable_analyzer: DisableOpt = None,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Export the architecture graph as JSON (stdout, or a file with -o)."""
    config = _config(exclude, gitignore, max_file_size, disable_analyzer, allow_broad_root)
    result = _run_scan(path, config, quiet=output is None)
    text = dump_graph_document(build_graph_document(result))
    if output is None:
        _emit(text)
    else:
        _write(output, text, result.repository.root_path)


@app.command()
def health(
    path: PathArg = Path("."),
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    allow_broad_root: BroadOpt = False,
    json_output: JsonOpt = False,
) -> None:
    """Show evidence-based project health dimensions and warnings."""
    config = _config(exclude, gitignore, 2 * 1024 * 1024, None, allow_broad_root)
    result = _run_scan(path, config, quiet=json_output)
    if json_output:
        _emit(result.health.model_dump_json(indent=2) + "\n")
    else:
        out.print(render_health(result))


@app.command()
def routes(
    path: PathArg = Path("."),
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    allow_broad_root: BroadOpt = False,
    json_output: JsonOpt = False,
) -> None:
    """Show backend routes, frontend API calls, how they match, and API findings."""
    config = _config(exclude, gitignore, 2 * 1024 * 1024, None, allow_broad_root)
    result = _run_scan(path, config, quiet=json_output)
    if json_output:
        payload = {
            "api": result.api.model_dump(mode="json"),
            "findings": [f.model_dump(mode="json") for f in result.findings],
        }
        _emit(json.dumps(payload, indent=2) + "\n")
    else:
        out.print(render_api(result))


@app.command()
def validate(
    file: Annotated[Path, typer.Argument(help="Scan result or graph JSON file.")],
) -> None:
    """Validate a NEUROVERSE JSON file (schema version, structure, graph integrity)."""
    try:
        document = load_document(file)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc
    graph_part = document.graph
    problems = validate_graph(graph_part)
    kind = "scan result" if isinstance(document, ScanResult) else "graph document"
    if problems:
        for problem in problems:
            err.print(f"[red]invalid:[/] {escape(problem)}")
        raise typer.Exit(code=1)
    out.print(
        f"OK: {kind}, schema {document.schema_version}, "
        f"{len(graph_part.nodes)} nodes, {len(graph_part.edges)} edges."
    )


_SCHEMAS: dict[str, type[NeuroModel]] = {
    "scan-result": ScanResult,
    "graph-document": GraphDocument,
}


@app.command()
def schema(
    name: Annotated[str, typer.Argument(help="scan-result or graph-document")],
) -> None:
    """Print the JSON Schema of an output format to stdout."""
    model = _SCHEMAS.get(name)
    if model is None:
        raise _fail(f"Unknown schema '{name}'. Choose: {', '.join(_SCHEMAS)}")
    _emit(json.dumps(model.model_json_schema(), indent=2) + "\n")


@app.command()
def version() -> None:
    """Print the package and JSON schema versions."""
    out.print(f"neuroverse {__version__} (schema {SCHEMA_VERSION})")


def _run_analysis(
    path: Path,
    json_output: bool,
    exclude: list[str] | None,
    gitignore: bool,
    allow_broad_root: bool,
) -> None:
    """Shared static diagnostics and intelligence output helper."""
    config = _config(exclude, gitignore, 2 * 1024 * 1024, None, allow_broad_root)
    result = _run_scan(path, config, quiet=json_output)
    if json_output:
        payload = {
            "health": result.health.model_dump(mode="json"),
            "findings": [f.model_dump(mode="json") for f in result.findings],
            "circular_dependencies": [
                c.model_dump(mode="json") for c in result.architecture.circular_dependencies
            ],
            "features": [ft.model_dump(mode="json") for ft in result.architecture.features],
            "static_analysis": result.static_analysis.model_dump(mode="json"),
        }
        _emit(json.dumps(payload, indent=2) + "\n")
        return

    sa = result.static_analysis
    complexity_warnings = sum(1 for m in sa.complexity_metrics if m.exceeded_thresholds)
    out.print(render_summary(result))
    out.print(
        f"\n[bold]Static Intelligence:[/] "
        f"{len(result.architecture.circular_dependencies)} circular deps, "
        f"{len(sa.dead_code)} dead-code candidates, "
        f"{complexity_warnings} complexity warnings, "
        f"{len(sa.hotspots)} hotspots, "
        f"{len(sa.boundary_violations)} boundary violations"
    )
    if sa.hotspots:
        top = ", ".join(f"{h.path} ({h.score:.1f}/100)" for h in sa.hotspots[:3])
        out.print(f"[bold]Top Hotspots:[/] {escape(top)}")
    if result.findings:
        out.print(f"\n[bold]Findings ({len(result.findings)}):[/]")
        for f in result.findings:
            out.print(f"  • [{f.severity.value}] {escape(f.title)} — {escape(f.message)}")


@app.command()
def analyze(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Run full static analysis (dependencies, cycles, hotspots, boundaries, APIs)."""
    _run_analysis(path, json_output, exclude, gitignore, allow_broad_root)


@app.command()
def diagnose(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Run full static diagnostics (API, dependencies, cycles, features)."""
    _run_analysis(path, json_output, exclude, gitignore, allow_broad_root)


@app.command()
def test(
    path: PathArg = Path("."),
    yes: Annotated[
        bool, typer.Option("--yes", "-y", help="Explicitly authorize executing repository tests.")
    ] = False,
    framework: Annotated[
        str, typer.Option("--framework", "-f", help="Test runner: pytest or playwright.")
    ] = "pytest",
    baseline: Annotated[
        bool, typer.Option("--baseline", help="Save this test run as the regression baseline.")
    ] = False,
    json_output: JsonOpt = False,
) -> None:
    """Discover and (with explicit authorization) execute repository tests."""
    from neuroverse.models.testing import TestFramework
    from neuroverse.scanner.paths import resolve_root
    from neuroverse.storage.db import HistoryStore, default_db_path
    from neuroverse.testing.regression import compare_test_runs
    from neuroverse.testing.runner import run_tests as exec_tests

    try:
        root = resolve_root(path)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if not yes and not typer.confirm(f"Authorize executing {framework} tests in '{root}'?"):
        raise _fail("Test execution cancelled (explicit authorization required).")

    try:
        fw = TestFramework(framework.lower())
    except ValueError as exc:
        raise _fail(f"Unsupported test framework '{framework}'. Use pytest or playwright.") from exc

    try:
        run = exec_tests(root, authorized=True, framework=fw)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    store = HistoryStore(default_db_path(root))
    prev_baseline = store.get_baseline_test_run(str(root))
    regressions = compare_test_runs(run, prev_baseline)
    store.save_test_run(str(root), run, as_baseline=baseline)

    if json_output:
        _emit(
            json.dumps(
                {
                    "run": run.model_dump(mode="json"),
                    "regressions": [r.model_dump(mode="json") for r in regressions],
                },
                indent=2,
            )
            + "\n"
        )
    else:
        out.print(
            f"Tests ({fw.value}): {run.passed} passed, {run.failed} failed, "
            f"{run.skipped} skipped, {run.errors} errors ({run.duration_seconds}s)"
        )
        if regressions:
            out.print(f"[yellow]Regressions/changes vs baseline: {len(regressions)}[/]")
    if run.failed > 0 or run.errors > 0:
        raise typer.Exit(code=1)


@app.command()
def report(
    path: PathArg = Path("."),
    output: OutputOpt = None,
    exclude: ExcludeOpt = None,
    gitignore: GitignoreOpt = True,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Generate a Markdown diagnostic report for the repository."""
    from neuroverse.reports import generate_markdown_report

    config = _config(exclude, gitignore, 2 * 1024 * 1024, None, allow_broad_root)
    result = _run_scan(path, config, quiet=output is None)
    md = generate_markdown_report(result)
    if output is not None:
        _write(output, md, result.repository.root_path)
    else:
        _emit(md + "\n")


@app.command()
def watch(
    path: PathArg = Path("."),
) -> None:
    """Monitor a repository for file changes and report deltas live."""
    import time

    try:
        from neuroverse.scanner.paths import resolve_root
        from neuroverse.watcher import RepositoryWatcher
    except ImportError as exc:
        raise _fail(
            "The 'watch' command requires optional visualization dependencies. "
            'Install them with: pip install "neuroverse[viz]"'
        ) from exc

    try:
        root = resolve_root(path)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    out.print(f"Watching [cyan]{escape(str(root))}[/] for changes (Ctrl+C to stop)...")

    def on_change(paths: list[str]) -> None:
        out.print(f"[yellow]change detected[/]: {', '.join(paths[:8])}")
        res = scan_repository(root)
        out.print(
            f"  re-scanned: {res.stats.files_total} files, {len(res.findings)} finding(s), "
            f"health={res.health.status.value}"
        )

    watcher = RepositoryWatcher(root, on_change)
    watcher.start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        watcher.stop()
        out.print("Stopped watching.")


def _run_visualize(path: Path, port: int, no_browser: bool, allow_broad_root: bool) -> None:
    """Shared handler for ``neuroverse visualize`` and ``neuroverse launch``."""
    try:
        launch_browser_visualization(
            path,
            port=port,
            open_browser=not no_browser,
            allow_broad_root=allow_broad_root,
            on_info=lambda msg: out.print(escape(msg)),
            on_warn=lambda msg: err.print(f"[yellow]{escape(msg)}[/]"),
        )
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc


@app.command()
def visualize(
    path: PathArg = Path("."),
    port: Annotated[int, typer.Option("--port", help="Port to bind (0 for ephemeral).")] = 0,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Do not open a browser tab.")
    ] = False,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Launch the local NEUROVERSE server and open interactive 3D visualization in a browser."""
    _run_visualize(path, port, no_browser, allow_broad_root)


@app.command()
def launch(
    path: PathArg = Path("."),
    port: Annotated[int, typer.Option("--port", help="Port to bind (0 for ephemeral).")] = 0,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Do not open a browser tab.")
    ] = False,
    allow_broad_root: BroadOpt = False,
) -> None:
    """Alias for ``visualize`` — launch the interactive 3D visualization in a browser."""
    _run_visualize(path, port, no_browser, allow_broad_root)


@app.command(hidden=True)
def serve(
    ephemeral: Annotated[
        bool, typer.Option("--ephemeral", help="Bind to an ephemeral port.")
    ] = True,
    port: Annotated[int, typer.Option("--port")] = 0,
) -> None:
    """Internal sidecar entrypoint for the optional desktop companion."""
    try:
        from neuroverse.server.app import run_server
        from neuroverse.viz import resolve_static_dir
    except ImportError as exc:
        raise _fail(
            'Optional visualization dependencies missing: pip install "neuroverse[viz]"'
        ) from exc

    run_server(
        host="127.0.0.1",
        port=0 if ephemeral else port,
        static_dir=resolve_static_dir(),
        print_ready=True,
    )


@app.command(name="diff-impact")
def diff_impact_cmd(
    path: PathArg = Path("."),
    rev: Annotated[
        str | None, typer.Option("--rev", help="Optional Git revision range (read-only).")
    ] = None,
    json_output: JsonOpt = False,
) -> None:
    """Analyze potential downstream impact for files changed in Git (read-only)."""
    from neuroverse.project import Project

    try:
        proj = Project(path)
        reports = proj.diff_impact(rev_range=rev)
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(json.dumps([r.model_dump(mode="json") for r in reports], indent=2) + "\n")
    elif not reports:
        out.print("No changed files reported by git diff.")
    else:
        for r in reports:
            out.print(
                f"{r.target} ({r.target_kind}): {len(r.direct_dependents)} direct, "
                f"{len(r.transitive_dependents)} transitive"
            )


@app.command()
def coverage(
    report_file: Annotated[
        Path, typer.Option("--report", "-r", help="Path to coverage.py JSON or LCOV file.")
    ],
    json_output: JsonOpt = False,
) -> None:
    """Import an explicit coverage.py JSON or LCOV report without executing code."""
    from neuroverse.intelligence.coverage_import import import_coverage_py_json, import_lcov

    if not report_file.is_file():
        raise _fail(f"Coverage report not found: {report_file}")
    snap = (
        import_coverage_py_json(report_file)
        if report_file.suffix.lower() == ".json"
        else import_lcov(report_file)
    )
    payload = {
        "source_path": snap.source_path,
        "format": snap.format,
        "imported_at": snap.imported_at,
        "files_covered": len(snap.covered_lines),
        "total_covered_lines": sum(len(v) for v in snap.covered_lines.values()),
        "total_uncovered_lines": sum(len(v) for v in snap.uncovered_lines.values()),
        "note": snap.note,
    }
    if json_output:
        _emit(json.dumps(payload, indent=2) + "\n")
    else:
        out.print(
            f"Coverage ({snap.format}): {payload['files_covered']} files, "
            f"{payload['total_covered_lines']} covered / "
            f"{payload['total_uncovered_lines']} uncovered lines"
        )
        out.print(f"[dim]{snap.note}[/]")


@app.command(name="api-specs")
def api_specs_cmd(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
) -> None:
    """Discover local OpenAPI JSON, GraphQL SDL, and Proto specs and match OpenAPI routes."""
    from dataclasses import asdict

    from neuroverse.project import Project

    try:
        proj = Project(path)
        specs = proj.api_specs()
        matches = proj.match_api_specs()
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(
            json.dumps(
                {
                    "operations": [asdict(s) for s in specs],  # type: ignore[call-overload]
                    "openapi_matches": [asdict(m) for m in matches],  # type: ignore[call-overload]
                },
                indent=2,
            )
            + "\n"
        )
    else:
        out.print(f"API spec operations: {len(specs)} | OpenAPI route matches: {len(matches)}")
        for m in matches:
            out.print(f"  {m.method} {m.path} -> {m.status}")  # type: ignore[attr-defined]


@app.command()
def deps(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
) -> None:
    """Inspect declared manifest dependencies reconciled against local lockfiles."""
    from dataclasses import asdict

    from neuroverse.project import Project

    try:
        proj = Project(path)
        items = proj.dependencies_reconciled()
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(
            json.dumps(
                {"dependencies": [asdict(i) for i in items]},  # type: ignore[call-overload]
                indent=2,
            )
            + "\n"
        )
    else:
        direct = sum(1 for i in items if getattr(i, "relationship", None) == "direct")
        trans = sum(1 for i in items if getattr(i, "relationship", None) == "transitive")
        conflicts = sum(1 for i in items if getattr(i, "status", None) == "conflict")
        out.print(
            f"Dependencies: {len(items)} total ({direct} direct, {trans} transitive, "
            f"{conflicts} conflicts)"
        )


@app.command()
def taint(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
) -> None:
    """Run conservative intraprocedural Python taint analysis (potential flows only)."""
    from dataclasses import asdict

    from neuroverse.project import Project

    try:
        findings = Project(path).analyze_taint()
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(
            json.dumps(
                {"findings": [asdict(f) for f in findings]},  # type: ignore[call-overload]
                indent=2,
            )
            + "\n"
        )
    else:
        out.print(f"Taint findings (intraprocedural, potential): {len(findings)}")
        for f in findings:
            out.print(
                f"  {f.path}:{f.sink_line} [{f.status}] {f.source_rule} -> {f.sink_rule}"  # type: ignore[attr-defined]
            )


@app.command()
def trace(
    trace_file: Annotated[
        Path, typer.Option("--file", "-f", help="Path to external JSONL runtime trace.")
    ],
    expected_rev: Annotated[
        str | None, typer.Option("--expected-rev", help="Expected repository revision.")
    ] = None,
    json_output: JsonOpt = False,
) -> None:
    """Validate and inspect an external JSONL runtime trace without executing code."""
    from dataclasses import asdict

    from neuroverse.intelligence.runtime_trace import import_runtime_trace

    if not trace_file.is_file():
        raise _fail(f"Trace file not found: {trace_file}")
    try:
        report = import_runtime_trace(trace_file, expected_revision=expected_rev)
    except ValueError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        payload = {
            "source_path": report.source_path,
            "events": [e.model_dump(mode="json") for e in report.events],
            "malformed_lines": report.malformed_lines,
            "rejected_events": report.rejected_events,
            "unknown_event_types": list(report.unknown_event_types),
            "stale": report.stale,
            "warnings": list(report.warnings),
            "note": report.note,
        }
        _emit(json.dumps(payload, indent=2) + "\n")
    else:
        out.print(
            f"Runtime trace: {len(report.events)} valid events, "
            f"{report.malformed_lines} malformed, {report.rejected_events} rejected, "
            f"stale={report.stale}"
        )
        _ = asdict(report)


@app.command()
def dataflow(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
) -> None:
    """Run intraprocedural Python AST data-flow analysis."""
    from dataclasses import asdict

    from neuroverse.project import Project

    try:
        flows = Project(path).analyze_dataflow()
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(
            json.dumps(
                {"flows": [asdict(f) for f in flows]},  # type: ignore[call-overload]
                indent=2,
            )
            + "\n"
        )
    else:
        truncated = sum(1 for f in flows if getattr(f, "truncated", False))
        out.print(f"Data-flow functions: {len(flows)} ({truncated} truncated)")


@app.command()
def interproc(
    path: PathArg = Path("."),
    json_output: JsonOpt = False,
) -> None:
    """Run conservative interprocedural Python data-flow and taint analysis."""
    from dataclasses import asdict

    from neuroverse.project import Project

    try:
        report = Project(path).analyze_interprocedural_dataflow()
    except NeuroverseError as exc:
        raise _fail(str(exc)) from exc

    if json_output:
        _emit(json.dumps(asdict(report), indent=2) + "\n")  # type: ignore[call-overload]
    else:
        out.print(
            f"Interprocedural: {len(report.summaries)} functions, "  # type: ignore[attr-defined]
            f"{len(report.dataflow_edges)} edges, "  # type: ignore[attr-defined]
            f"{len(report.taint_findings)} taint findings, "  # type: ignore[attr-defined]
            f"{len(report.recursive_functions)} recursive"  # type: ignore[attr-defined]
        )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
