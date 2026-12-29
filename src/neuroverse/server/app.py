"""FastAPI application and WebSocket hub for NEUROVERSE."""

from __future__ import annotations

import asyncio
import dataclasses
import inspect
import logging
import socket
import sqlite3
import tempfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import Body, Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from neuroverse._version import __version__
from neuroverse.analyzers.api_specs import (
    ApiSpecOperation,
    match_graphql_to_symbols,
    match_openapi_to_routes,
    match_proto_to_symbols,
    parse_graphql_sdl,
    parse_openapi_json,
    parse_proto_services,
)
from neuroverse.analyzers.lockfiles import (
    LockfilePackage,
    parse_cargo_lock,
    parse_composer_lock,
    parse_gemfile_lock,
    parse_go_sum,
    parse_package_lock_json,
    parse_package_resolved,
    parse_packages_lock_json,
    parse_pnpm_lock_yaml,
    parse_python_toml_lock,
    parse_yarn_lock,
    reconcile_manifest_and_lockfiles,
)
from neuroverse.config import ScanConfig
from neuroverse.errors import AuthorizationError, NeuroverseError
from neuroverse.graph.builder import build_graph
from neuroverse.health.summary import compute_health
from neuroverse.intelligence.call_chains import analyze_call_chain
from neuroverse.intelligence.coverage_import import (
    import_coverage_py_json,
    import_lcov,
)
from neuroverse.intelligence.dataflow import analyze_python_dataflow
from neuroverse.intelligence.diff_impact import get_git_changed_files
from neuroverse.intelligence.dynamic_taint import analyze_dynamic_taint
from neuroverse.intelligence.flow import discover_architecture_flows, find_component_paths
from neuroverse.intelligence.impact import analyze_impact
from neuroverse.intelligence.interprocedural import analyze_interprocedural
from neuroverse.intelligence.js_dataflow import (
    JS_PARTIAL_SANITIZERS,
    analyze_jsts_dataflow,
    analyze_jsts_taint,
)
from neuroverse.intelligence.js_interprocedural import analyze_jsts_interprocedural
from neuroverse.intelligence.runtime_correlation import (
    StaticFunctionRef,
    correlate_runtime_with_static,
)
from neuroverse.intelligence.runtime_observer import observe_capabilities
from neuroverse.intelligence.runtime_trace import (
    MAX_TRACE_BYTES,
    _is_safe_rel_path,
    import_runtime_trace,
)
from neuroverse.intelligence.taint import PARTIAL_SANITIZERS, analyze_python_taint
from neuroverse.models.result import ScanResult
from neuroverse.models.testing import TestFramework, TestIntelligence
from neuroverse.reports import generate_json_report, generate_markdown_report
from neuroverse.scanner.paths import read_bytes_safe, resolve_root
from neuroverse.scanner.pipeline import ScanProgress, scan_repository
from neuroverse.server.auth import (
    generate_session_token,
    make_token_dependency,
    validate_websocket,
)
from neuroverse.server.source import SourceAccessError, read_repository_source
from neuroverse.storage.db import HistoryStore, default_db_path
from neuroverse.testing.regression import build_test_findings, compare_test_runs
from neuroverse.testing.runner import run_tests
from neuroverse.watcher import RepositoryWatcher

logger = logging.getLogger(__name__)


class ScanRequest(BaseModel):
    path: str
    respect_gitignore: bool = True
    extra_excludes: list[str] = []


class ImpactRequest(BaseModel):
    target: str


class ReportRequest(BaseModel):
    snapshot_id: str | None = None
    repo_path: str | None = None
    format: str = "markdown"


class CallChainRequest(BaseModel):
    target: str
    direction: str = "both"
    max_depth: int = 5
    include_unresolved: bool = True


class PathRequest(BaseModel):
    source: str
    target: str
    direction: str = "directed"
    max_depth: int = 6
    max_paths: int = 5


class TestRunRequest(BaseModel):
    authorized: bool = False
    framework: TestFramework = TestFramework.PYTEST
    target: str | None = None
    timeout_seconds: int = 120
    save_as_baseline: bool = False


class WatchRequest(BaseModel):
    path: str | None = None


class TraceImportRequest(BaseModel):
    trace_path: str | None = None
    content: str | None = None
    expected_repository: str | None = None
    expected_revision: str | None = None
    max_events: int = 5000


class CoverageImportRequest(BaseModel):
    coverage_path: str | None = None
    content: str | None = None
    format: str | None = None  # "coverage_py_json" | "lcov" | None (auto)


class ServerState:
    def __init__(self, session_token: str, initial_repo: str | None = None) -> None:
        self.session_token = session_token
        self.repo_path: Path | None = resolve_root(initial_repo) if initial_repo else None
        self.latest_result: ScanResult | None = None
        self.latest_snapshot_id: str | None = None
        self.scan_in_progress: bool = False
        self.scan_version: int = 0
        self.impact_cache: dict[tuple[int, str], dict[str, Any]] = {}
        self.call_chain_cache: dict[tuple[int, str, str, int, bool], dict[str, Any]] = {}
        self.flow_cache: dict[tuple[int, int], dict[str, Any]] = {}
        self.path_cache: dict[tuple[int, str, str, str, int, int], dict[str, Any]] = {}
        self.dataflow_cache: dict[tuple[int, int], dict[str, Any]] = {}
        self.taint_cache: dict[tuple[int, int], dict[str, Any]] = {}
        self.interproc_cache: dict[tuple[int, int], dict[str, Any]] = {}
        self.deps_cache: dict[int, dict[str, Any]] = {}
        self.api_specs_cache: dict[int, dict[str, Any]] = {}
        self.watcher: RepositoryWatcher | None = None
        self.ws_clients: set[WebSocket] = set()
        self.loop: asyncio.AbstractEventLoop | None = None

    def set_scan_result(self, result: ScanResult, *, snapshot_id: str | None = None) -> None:
        self.latest_result = result
        self.latest_snapshot_id = snapshot_id
        self.scan_version += 1
        self.impact_cache.clear()
        self.call_chain_cache.clear()
        self.flow_cache.clear()
        self.path_cache.clear()
        self.dataflow_cache.clear()
        self.taint_cache.clear()
        self.interproc_cache.clear()
        self.deps_cache.clear()
        self.api_specs_cache.clear()

    def store(self) -> HistoryStore | None:
        if self.repo_path is None:
            return None
        try:
            return HistoryStore(default_db_path(self.repo_path))
        except (OSError, sqlite3.Error) as exc:
            logger.warning("HistoryStore unavailable at %s: %s", self.repo_path, exc)
            return None

    async def broadcast(self, event: str, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        message = {"event": event, "data": payload}
        for ws in list(self.ws_clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.ws_clients.discard(ws)

    def broadcast_threadsafe(self, event: str, payload: dict[str, Any]) -> None:
        if self.loop is not None and self.loop.is_running():
            asyncio.run_coroutine_threadsafe(self.broadcast(event, payload), self.loop)

    def stop_watcher(self) -> None:
        if self.watcher is not None:
            try:
                self.watcher.stop()
            finally:
                self.watcher = None


def create_app(
    *,
    session_token: str | None = None,
    initial_repo: str | None = None,
    static_dir: Path | None = None,
) -> FastAPI:
    token = session_token or generate_session_token()
    state = ServerState(session_token=token, initial_repo=initial_repo)
    require_token = make_token_dependency(token)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        state.loop = asyncio.get_running_loop()
        yield
        state.stop_watcher()

    fastapi_kwargs: dict[str, Any] = {
        "title": "NEUROVERSE Local Engine API",
        "version": __version__,
        "lifespan": lifespan,
    }
    if "telemetry" in inspect.signature(FastAPI.__init__).parameters:
        fastapi_kwargs["telemetry"] = {
            "tracing": False,
            "metrics": False,
            "logs": False,
            "operation_spans": False,
        }
    app = FastAPI(**fastapi_kwargs)
    app.state.nv = state

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(https?://(127\.0\.0\.1|localhost)(:\d+)?|tauri://localhost|https?://tauri\.localhost)$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    async def api_health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "repo_path": str(state.repo_path) if state.repo_path else None,
            "has_scan": state.latest_result is not None,
            "scanning": state.scan_in_progress,
        }

    @app.post("/api/scan", dependencies=[Depends(require_token)])
    async def api_scan(req: ScanRequest) -> dict[str, Any]:
        try:
            root = resolve_root(req.path)
        except NeuroverseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        state.repo_path = root
        cfg = ScanConfig(
            respect_gitignore=req.respect_gitignore,
            extra_excludes=req.extra_excludes,
        )

        def on_progress(p: ScanProgress) -> None:
            state.broadcast_threadsafe(
                "scan_progress",
                {"stage": p.stage, "completed": p.completed, "total": p.total},
            )

        state.scan_in_progress = True
        try:
            result = await asyncio.to_thread(scan_repository, root, cfg, progress=on_progress)
        except NeuroverseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        finally:
            state.scan_in_progress = False

        store = state.store()
        snap_id: str | None = None
        if store is not None:
            try:
                snap_id = store.save_snapshot(result)
            except (OSError, sqlite3.Error) as exc:
                logger.warning("Failed to save snapshot (non-fatal): %s", exc)
        state.set_scan_result(result, snapshot_id=snap_id)
        await state.broadcast(
            "scan_completed",
            {
                "snapshot_id": snap_id,
                "repository": result.repository.name,
                "health": result.health.status.value,
                "findings": len(result.findings),
            },
        )
        return {"snapshot_id": snap_id, "result": result.model_dump(mode="json")}

    @app.get("/api/scan/latest", dependencies=[Depends(require_token)])
    async def api_scan_latest() -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="No scan has been run in this session.")
        return {"result": state.latest_result.model_dump(mode="json")}

    @app.get("/api/source", dependencies=[Depends(require_token)])
    async def api_source(
        path: str = Query(..., description="Repository-relative source file path."),
        max_bytes: int = Query(default=512 * 1024, ge=1024, le=1024 * 1024),
    ) -> dict[str, Any]:
        if state.repo_path is None:
            raise HTTPException(status_code=400, detail="Select and scan a repository first.")
        try:
            payload = await asyncio.to_thread(
                read_repository_source, state.repo_path, path, max_bytes=max_bytes
            )
        except SourceAccessError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {
            "path": payload.path,
            "language": payload.language,
            "size_bytes": payload.size_bytes,
            "total_lines": payload.total_lines,
            "truncated": payload.truncated,
            "is_binary": payload.is_binary,
            "content": payload.content,
        }

    @app.post("/api/impact", dependencies=[Depends(require_token)])
    async def api_impact(req: ImpactRequest) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before requesting impact analysis."
            )
        cache_key = (state.scan_version, req.target)
        cached = state.impact_cache.get(cache_key)
        if cached is not None:
            return cached
        report_obj = await asyncio.to_thread(analyze_impact, state.latest_result, req.target)
        report = report_obj.model_dump(mode="json")
        if len(state.impact_cache) >= 256:
            state.impact_cache.clear()
        state.impact_cache[cache_key] = report
        return report

    @app.post("/api/intelligence/call-chain", dependencies=[Depends(require_token)])
    async def api_call_chain(req: CallChainRequest) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before tracing call chains.")
        if req.direction not in ("callers", "callees", "both"):
            raise HTTPException(
                status_code=400, detail="direction must be 'callers', 'callees', or 'both'."
            )
        depth = max(1, min(12, req.max_depth))
        key = (state.scan_version, req.target, req.direction, depth, req.include_unresolved)
        cached = state.call_chain_cache.get(key)
        if cached is not None:
            return cached
        report_obj = await asyncio.to_thread(
            analyze_call_chain,
            state.latest_result,
            req.target,
            direction=req.direction,
            max_depth=depth,
            include_unresolved=req.include_unresolved,
        )
        report = report_obj.model_dump(mode="json")
        if len(state.call_chain_cache) >= 256:
            state.call_chain_cache.clear()
        state.call_chain_cache[key] = report
        return report

    @app.get("/api/intelligence/static-analysis", dependencies=[Depends(require_token)])
    async def api_static_analysis(limit: int = Query(default=200, ge=1, le=2000)) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before reading static analysis."
            )
        sa = state.latest_result.static_analysis
        return {
            "summary_counts": sa.summary_counts,
            "entry_point_callers": sa.entry_point_callers[:limit],
            "circular_dependencies": [
                c.model_dump(mode="json")
                for c in state.latest_result.architecture.circular_dependencies[:limit]
            ],
            "sccs": [s.model_dump(mode="json") for s in sa.sccs[:limit]],
            "dead_code": [d.model_dump(mode="json") for d in sa.dead_code[:limit]],
            "complexity_metrics": [
                c.model_dump(mode="json") for c in sa.complexity_metrics[:limit]
            ],
            "hotspots": [h.model_dump(mode="json") for h in sa.hotspots[:limit]],
            "boundary_violations": [
                b.model_dump(mode="json") for b in sa.boundary_violations[:limit]
            ],
        }

    @app.get("/api/intelligence/dead-code", dependencies=[Depends(require_token)])
    async def api_dead_code(
        confidence: str | None = Query(default=None),
        kind: str | None = Query(default=None),
        limit: int = Query(default=250, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before querying dead code.")
        items = state.latest_result.static_analysis.dead_code
        if confidence:
            items = [i for i in items if i.confidence.value == confidence]
        if kind:
            items = [i for i in items if i.kind.value == kind]
        return {"total": len(items), "items": [i.model_dump(mode="json") for i in items[:limit]]}

    @app.get("/api/intelligence/cycles", dependencies=[Depends(require_token)])
    async def api_cycles(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before querying cycles.")
        cycles = state.latest_result.architecture.circular_dependencies
        sccs = state.latest_result.static_analysis.sccs
        return {
            "cycles": [c.model_dump(mode="json") for c in cycles[:limit]],
            "sccs": [s.model_dump(mode="json") for s in sccs[:limit]],
        }

    @app.get("/api/intelligence/complexity", dependencies=[Depends(require_token)])
    async def api_complexity(
        only_warnings: bool = Query(default=False),
        kind: str | None = Query(default=None),
        limit: int = Query(default=250, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before querying complexity.")
        items = state.latest_result.static_analysis.complexity_metrics
        if only_warnings:
            items = [i for i in items if i.exceeded_thresholds]
        if kind:
            items = [i for i in items if i.kind == kind]
        return {"total": len(items), "items": [i.model_dump(mode="json") for i in items[:limit]]}

    @app.get("/api/intelligence/hotspots", dependencies=[Depends(require_token)])
    async def api_hotspots(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before querying hotspots.")
        items = state.latest_result.static_analysis.hotspots
        return {"total": len(items), "items": [i.model_dump(mode="json") for i in items[:limit]]}

    @app.get("/api/intelligence/boundaries", dependencies=[Depends(require_token)])
    async def api_boundaries(
        kind: str | None = Query(default=None),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(status_code=404, detail="Run a scan before querying boundaries.")
        items = state.latest_result.static_analysis.boundary_violations
        if kind:
            items = [i for i in items if i.kind.value == kind]
        return {"total": len(items), "items": [i.model_dump(mode="json") for i in items[:limit]]}

    @app.get("/api/intelligence/flows", dependencies=[Depends(require_token)])
    async def api_flows(
        max_flows: int = Query(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before exploring architecture flows."
            )
        cache_key = (state.scan_version, max_flows)
        cached = state.flow_cache.get(cache_key)
        if cached is not None:
            return cached
        report = await asyncio.to_thread(
            discover_architecture_flows, state.latest_result, max_flows=max_flows
        )
        payload = report.model_dump(mode="json")
        state.flow_cache[cache_key] = payload
        return payload

    @app.post("/api/intelligence/path", dependencies=[Depends(require_token)])
    async def api_path(req: PathRequest) -> dict[str, Any]:
        if state.latest_result is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before searching component paths."
            )
        depth = max(1, min(8, req.max_depth))
        max_paths = max(1, min(10, req.max_paths))
        cache_key = (
            state.scan_version,
            req.source,
            req.target,
            req.direction,
            depth,
            max_paths,
        )
        cached = state.path_cache.get(cache_key)
        if cached is not None:
            return cached
        try:
            report = await asyncio.to_thread(
                find_component_paths,
                state.latest_result,
                req.source,
                req.target,
                direction=req.direction,
                max_depth=depth,
                max_paths=max_paths,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        payload = report.model_dump(mode="json")
        state.path_cache[cache_key] = payload
        return payload

    def _collect_python_sources(max_bytes_per_file: int = 1024 * 1024) -> dict[str, str]:
        if state.latest_result is None or state.repo_path is None:
            return {}
        out: dict[str, str] = {}
        for f in state.latest_result.files:
            if f.skipped_reason is not None or f.language != "python":
                continue
            target = state.repo_path / f.path
            try:
                raw = read_bytes_safe(target, max_bytes_per_file)
            except OSError:
                continue
            out[f.path] = raw.decode("utf-8", errors="replace")
        return out

    def _collect_jsts_sources(max_bytes_per_file: int = 1024 * 1024) -> dict[str, str]:
        if state.latest_result is None or state.repo_path is None:
            return {}
        out: dict[str, str] = {}
        for f in state.latest_result.files:
            if f.skipped_reason is not None or f.language not in (
                "javascript",
                "typescript",
                "tsx",
            ):
                continue
            target = state.repo_path / f.path
            try:
                raw = read_bytes_safe(target, max_bytes_per_file)
            except OSError:
                continue
            out[f.path] = raw.decode("utf-8", errors="replace")
        return out

    @app.get("/api/intelligence/dataflow", dependencies=[Depends(require_token)])
    async def api_intelligence_dataflow(
        limit: int = Query(default=200, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before running data-flow analysis."
            )
        cache_key = (state.scan_version, limit)
        cached = state.dataflow_cache.get(cache_key)
        if cached is not None:
            return cached

        def _compute() -> dict[str, Any]:
            assert state.latest_result is not None
            py_sources = _collect_python_sources()
            js_sources = _collect_jsts_sources()
            all_flows: list[Any] = []
            for rel_path in sorted(py_sources):
                all_flows.extend(analyze_python_dataflow(rel_path, py_sources[rel_path]))
            for rel_path in sorted(js_sources):
                all_flows.extend(analyze_jsts_dataflow(rel_path, js_sources[rel_path]))
            supported = ["python", "javascript", "typescript", "tsx"]
            other_langs = sorted(
                {
                    lang.language
                    for lang in state.latest_result.languages
                    if lang.language not in supported
                }
            )
            truncated_fns = sum(1 for fl in all_flows if fl.truncated)
            steps_total = sum(len(fl.steps) for fl in all_flows)
            return {
                "supported_languages": supported,
                "unsupported_languages": other_langs,
                "python_files_analyzed": len(py_sources),
                "jsts_files_analyzed": len(js_sources),
                "functions_total": len(all_flows),
                "steps_total": steps_total,
                "truncated_functions": truncated_fns,
                "truncated": len(all_flows) > limit or truncated_fns > 0,
                "functions": [dataclasses.asdict(fl) for fl in all_flows[:limit]],
                "limitations": [
                    (
                        "Intraprocedural analysis covers Python AST and JS/TS Tree-sitter; "
                        "other languages are not analyzed for data flow."
                    ),
                    (
                        "Per-function flow step limit is bounded; "
                        "inspect truncated flags for capped scopes."
                    ),
                ],
            }

        payload = await asyncio.to_thread(_compute)
        state.dataflow_cache[cache_key] = payload
        return payload

    @app.get("/api/intelligence/taint", dependencies=[Depends(require_token)])
    async def api_intelligence_taint(
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(status_code=404, detail="Run a scan before running taint analysis.")
        cache_key = (state.scan_version, limit)
        cached = state.taint_cache.get(cache_key)
        if cached is not None:
            return cached

        def _compute() -> dict[str, Any]:
            assert state.latest_result is not None
            py_sources = _collect_python_sources()
            js_sources = _collect_jsts_sources()
            findings: list[Any] = []
            for rel_path in sorted(py_sources):
                findings.extend(analyze_python_taint(rel_path, py_sources[rel_path]))
            for rel_path in sorted(js_sources):
                findings.extend(analyze_jsts_taint(rel_path, js_sources[rel_path]))
            supported = ["python", "javascript", "typescript", "tsx"]
            other_langs = sorted(
                {
                    lang.language
                    for lang in state.latest_result.languages
                    if lang.language not in supported
                }
            )
            combined_advisory = {
                name: {"context": ctx, "note": note}
                for name, (ctx, note) in {**PARTIAL_SANITIZERS, **JS_PARTIAL_SANITIZERS}.items()
            }
            return {
                "supported_languages": supported,
                "unsupported_languages": other_langs,
                "python_files_analyzed": len(py_sources),
                "jsts_files_analyzed": len(js_sources),
                "total": len(findings),
                "truncated": len(findings) > limit,
                "findings": [dataclasses.asdict(f) for f in findings[:limit]],
                "advisory_sanitizers": combined_advisory,
                "sanitizer_policy": (
                    "All built-in sanitizers (Python: html.escape, bleach.clean, shlex.quote, "
                    "os.path.basename; JS/TS: DOMPurify.sanitize, escapeHtml, encodeURIComponent, "
                    "path.basename) are advisory-only and never unconditionally clear taint; "
                    "matching findings remain visible with confidence='low'."
                ),
            }

        payload = await asyncio.to_thread(_compute)
        state.taint_cache[cache_key] = payload
        return payload

    @app.get("/api/intelligence/interproc", dependencies=[Depends(require_token)])
    async def api_intelligence_interproc(
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before running interprocedural analysis."
            )
        cache_key = (state.scan_version, limit)
        cached = state.interproc_cache.get(cache_key)
        if cached is not None:
            return cached

        def _compute() -> dict[str, Any]:
            assert state.latest_result is not None
            py_sources = _collect_python_sources()
            js_sources = _collect_jsts_sources()
            py_rep = analyze_interprocedural(py_sources)
            js_rep = analyze_jsts_interprocedural(js_sources)
            supported = ["python", "javascript", "typescript", "tsx"]
            other_langs = sorted(
                {
                    lang.language
                    for lang in state.latest_result.languages
                    if lang.language not in supported
                }
            )
            all_summaries = list(py_rep.summaries) + list(js_rep.summaries)
            all_resolutions = list(py_rep.call_resolutions) + list(js_rep.call_resolutions)
            all_edges = list(py_rep.dataflow_edges) + list(js_rep.dataflow_edges)
            all_findings = list(py_rep.taint_findings) + list(js_rep.taint_findings)
            all_recursive = list(py_rep.recursive_functions) + list(js_rep.recursive_functions)
            return {
                "supported_languages": supported,
                "unsupported_languages": other_langs,
                "python_files_analyzed": len(py_sources),
                "jsts_files_analyzed": len(js_sources),
                "totals": {
                    "summaries": len(all_summaries),
                    "call_resolutions": len(all_resolutions),
                    "dataflow_edges": len(all_edges),
                    "taint_findings": len(all_findings),
                    "recursive_functions": len(all_recursive),
                },
                "summaries": [dataclasses.asdict(s) for s in all_summaries[:limit]],
                "call_resolutions": [dataclasses.asdict(c) for c in all_resolutions[:limit]],
                "dataflow_edges": [dataclasses.asdict(e) for e in all_edges[:limit]],
                "taint_findings": [dataclasses.asdict(f) for f in all_findings[:limit]],
                "recursive_functions": all_recursive,
                "fixed_point_converged": py_rep.fixed_point_converged
                and js_rep.fixed_point_converged,
                "truncated": py_rep.truncated
                or js_rep.truncated
                or len(all_summaries) > limit
                or len(all_resolutions) > limit
                or len(all_edges) > limit
                or len(all_findings) > limit,
                "limitations": list(py_rep.limitations) + list(js_rep.limitations),
                "persistence_note": (
                    "Function summaries are computed on demand for the current scan; "
                    "they are not persisted in SQLite."
                ),
            }

        payload = await asyncio.to_thread(_compute)
        state.interproc_cache[cache_key] = payload
        return payload

    @app.post("/api/intelligence/trace", dependencies=[Depends(require_token)])
    async def api_intelligence_trace(req: TraceImportRequest) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before importing a runtime trace."
            )
        if not req.trace_path and req.content is None:
            raise HTTPException(
                status_code=400, detail="Provide either 'trace_path' or 'content' (JSONL)."
            )
        max_events = max(1, min(50_000, req.max_events))
        expected_repo = (
            req.expected_repository
            if req.expected_repository is not None
            else state.latest_result.repository.name
        )
        expected_rev = (
            req.expected_revision
            if req.expected_revision is not None
            else (
                state.latest_result.repository.git.commit
                if state.latest_result.repository.git is not None
                else None
            )
        )
        repo_root = state.repo_path

        def _import() -> dict[str, Any]:
            if req.trace_path:
                if not _is_safe_rel_path(req.trace_path):
                    raise HTTPException(
                        status_code=400,
                        detail="trace_path must be a safe repository-relative path.",
                    )
                resolved_repo = repo_root.resolve()
                target = (repo_root / req.trace_path.replace("\\", "/")).resolve()
                if resolved_repo not in target.parents and target != resolved_repo:
                    raise HTTPException(
                        status_code=400,
                        detail="trace_path resolves outside the repository root.",
                    )
                if not target.is_file():
                    raise HTTPException(
                        status_code=404,
                        detail=f"Trace file not found: {req.trace_path}",
                    )
                report = import_runtime_trace(
                    target,
                    expected_repository=expected_repo,
                    expected_revision=expected_rev,
                    repo_root=repo_root,
                    max_events=max_events,
                )
                source_label = req.trace_path.replace("\\", "/")
            else:
                raw_text = req.content or ""
                encoded = raw_text.encode("utf-8", errors="replace")
                if len(encoded) > MAX_TRACE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Trace content exceeds max size limit ({MAX_TRACE_BYTES} bytes).",
                    )
                tmp_path: Path | None = None
                try:
                    with tempfile.NamedTemporaryFile(
                        mode="wb", suffix=".jsonl", delete=False
                    ) as tmp:
                        tmp.write(encoded)
                        tmp_path = Path(tmp.name)
                    report = import_runtime_trace(
                        tmp_path,
                        expected_repository=expected_repo,
                        expected_revision=expected_rev,
                        repo_root=repo_root,
                        max_events=max_events,
                    )
                finally:
                    if tmp_path is not None and tmp_path.exists():
                        with suppress(OSError):
                            tmp_path.unlink()
                source_label = "<uploaded-jsonl>"

            display_limit = 500
            return {
                "source_path": source_label,
                "validation_status": report.validation_status,
                "trace_provenance": report.trace_provenance,
                "dropped_events": report.dropped_events,
                "stale": report.stale,
                "incompatible": report.incompatible,
                "malformed_lines": report.malformed_lines,
                "rejected_events": report.rejected_events,
                "invalid_locations": report.invalid_locations,
                "missing_files": list(report.missing_files),
                "unknown_event_types": list(report.unknown_event_types),
                "warnings": list(report.warnings),
                "note": report.note,
                "total_events": len(report.events),
                "truncated": report.truncated or len(report.events) > display_limit,
                "events": [e.model_dump(mode="json") for e in report.events[:display_limit]],
            }

        try:
            return await asyncio.to_thread(_import)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/intelligence/runtime/capabilities", dependencies=[Depends(require_token)])
    async def api_intelligence_runtime_capabilities() -> dict[str, Any]:
        caps = observe_capabilities()
        return {
            "execution_available": caps.execution_available,
            "reason": caps.reason,
            "trusted_providers": list(caps.trusted_providers),
            "supported_observer_languages": list(caps.supported_observer_languages),
            "isolation_requirements": list(caps.isolation_requirements),
            "default_limits": dict(caps.default_limits),
            "limitations": list(caps.limitations),
        }

    @app.post("/api/intelligence/runtime/correlate", dependencies=[Depends(require_token)])
    async def api_intelligence_runtime_correlate(req: TraceImportRequest) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before correlating a runtime trace."
            )
        imported = await api_intelligence_trace(req)
        raw_events = imported.get("events", [])
        from neuroverse.intelligence.runtime_trace import RuntimeTraceEvent

        parsed_events = [RuntimeTraceEvent.model_validate(e) for e in raw_events]
        static_fns = [
            StaticFunctionRef(
                id=n.id,
                path=n.path or "",
                name=n.label,
                qualname=n.label,
                line=n.line,
            )
            for n in state.latest_result.graph.nodes
            if n.kind.value in ("function", "method") and n.path
        ]
        corr = correlate_runtime_with_static(static_fns, parsed_events)
        display_limit = 500
        return {
            "source_path": imported["source_path"],
            "trace_provenance": imported.get("trace_provenance", "external_import"),
            "validation_status": imported["validation_status"],
            "truncated": imported["truncated"],
            "both_count": corr.both_count,
            "static_only_count": corr.static_only_count,
            "runtime_only_count": corr.runtime_only_count,
            "ambiguous_count": corr.ambiguous_count,
            "unresolved_count": corr.unresolved_count,
            "note": corr.note,
            "entries": [
                {
                    "status": e.status,
                    "runtime_key": e.runtime_key,
                    "file_path": e.file_path,
                    "function": e.function,
                    "static_id": e.static_id,
                    "candidates": list(e.candidates),
                    "observed_count": e.observed_count,
                    "reason": e.reason,
                }
                for e in corr.entries[:display_limit]
            ],
        }

    @app.post("/api/intelligence/runtime/dynamic-taint", dependencies=[Depends(require_token)])
    async def api_intelligence_runtime_dynamic_taint(req: TraceImportRequest) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before analyzing dynamic taint."
            )
        imported = await api_intelligence_trace(req)
        from neuroverse.intelligence.runtime_trace import RuntimeTraceEvent

        parsed_events = [RuntimeTraceEvent.model_validate(e) for e in imported.get("events", [])]
        dt = analyze_dynamic_taint(
            parsed_events,
            trace_provenance=imported.get("trace_provenance", "external_import"),
        )
        return {
            "source_path": imported["source_path"],
            "trace_provenance": imported.get("trace_provenance", "external_import"),
            "validation_status": imported["validation_status"],
            "sources_observed": dt.sources_observed,
            "sinks_observed": dt.sinks_observed,
            "events_analyzed": dt.events_analyzed,
            "truncated": imported["truncated"] or dt.truncated,
            "note": dt.note,
            "findings": [
                {
                    "finding_id": f.finding_id,
                    "source_event_id": f.source_event_id,
                    "sink_event_id": f.sink_event_id,
                    "source_function": f.source_function,
                    "sink_function": f.sink_function,
                    "source_location": f.source_location,
                    "sink_location": f.sink_location,
                    "path_functions": list(f.path_functions),
                    "confidence": f.confidence,
                    "provenance": f.provenance,
                    "advisory_sanitizer_seen": f.advisory_sanitizer_seen,
                    "reason": f.reason,
                }
                for f in dt.findings
            ],
        }

    @app.get("/api/intelligence/dependencies", dependencies=[Depends(require_token)])
    async def api_intelligence_dependencies(
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before inspecting dependencies."
            )
        cached = state.deps_cache.get(state.scan_version)
        if cached is not None:
            return cached

        result = state.latest_result
        repo_root = state.repo_path

        def _compute() -> dict[str, Any]:
            parsers = {
                "go.sum": parse_go_sum,
                "cargo.lock": parse_cargo_lock,
                "composer.lock": parse_composer_lock,
                "gemfile.lock": parse_gemfile_lock,
                "packages.lock.json": parse_packages_lock_json,
                "package.resolved": parse_package_resolved,
                "package-lock.json": parse_package_lock_json,
                "pnpm-lock.yaml": parse_pnpm_lock_yaml,
                "yarn.lock": parse_yarn_lock,
                "poetry.lock": parse_python_toml_lock,
                "uv.lock": parse_python_toml_lock,
                "pdm.lock": parse_python_toml_lock,
            }
            locked_pkgs: list[LockfilePackage] = []
            warnings_out: list[dict[str, Any]] = []
            lockfiles_seen: list[str] = []
            for f in result.files:
                if f.skipped_reason is not None:
                    continue
                name = Path(f.path).name.lower()
                parser = parsers.get(name)
                if parser is None:
                    continue
                try:
                    text = read_bytes_safe(repo_root / f.path, 5 * 1024 * 1024).decode(
                        "utf-8", errors="replace"
                    )
                except OSError:
                    continue
                lockfiles_seen.append(f.path)
                parsed_lock = parser(text, f.path)
                locked_pkgs.extend(parsed_lock.packages)
                for w in parsed_lock.warnings:
                    warnings_out.append(w.model_dump(mode="json"))

            reconciled = reconcile_manifest_and_lockfiles(result.dependencies, locked_pkgs)
            declares_edges = sum(1 for e in result.graph.edges if e.kind.value == "declares")
            locks_edges = sum(1 for e in result.graph.edges if e.kind.value == "locks")
            ecosystems = sorted(
                {d.ecosystem.value for d in result.dependencies}
                | {p.ecosystem.value for p in locked_pkgs}
            )
            status_counts: dict[str, int] = {}
            for rec in reconciled:
                status_counts[rec.status] = status_counts.get(rec.status, 0) + 1

            return {
                "ecosystems": ecosystems,
                "lockfiles_discovered": lockfiles_seen,
                "totals": {
                    "declared": len(result.dependencies),
                    "locked": len(locked_pkgs),
                    "reconciled": len(reconciled),
                    "declares_edges": declares_edges,
                    "locks_edges": locks_edges,
                },
                "status_counts": status_counts,
                "declared": [
                    {
                        "name": d.name,
                        "normalized_name": d.normalized_name,
                        "ecosystem": d.ecosystem.value,
                        "version_spec": d.version_spec,
                        "scope": d.scope.value,
                        "source_path": d.source_path,
                        "line": d.line,
                    }
                    for d in result.dependencies[:limit]
                ],
                "locked": [
                    {
                        "name": p.name,
                        "version": p.version,
                        "ecosystem": p.ecosystem.value,
                        "scope": p.scope.value,
                        "source_path": p.source_path,
                        "line": p.line,
                    }
                    for p in locked_pkgs[:limit]
                ],
                "reconciled": [dataclasses.asdict(r) for r in reconciled[:limit]],
                "truncated": (
                    len(result.dependencies) > limit
                    or len(locked_pkgs) > limit
                    or len(reconciled) > limit
                ),
                "warnings": warnings_out,
                "note": (
                    "Presence in a manifest or lockfile does not prove application code imports "
                    "the package. DECLARES and LOCKS relationships are kept distinct."
                ),
            }

        payload = await asyncio.to_thread(_compute)
        if limit == 500:
            state.deps_cache[state.scan_version] = payload
        return payload

    @app.get("/api/intelligence/diff-impact", dependencies=[Depends(require_token)])
    async def api_intelligence_diff_impact(
        rev_range: str | None = Query(default=None),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(status_code=404, detail="Run a scan before analyzing diff impact.")
        if rev_range and rev_range.startswith("-"):
            raise HTTPException(status_code=400, detail=f"Invalid Git revision range: {rev_range}")

        result = state.latest_result
        repo_root = state.repo_path

        def _compute() -> dict[str, Any]:
            try:
                changed = get_git_changed_files(repo_root, rev_range=rev_range or None)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            reports = []
            for rel in changed[:50]:
                rep = analyze_impact(result, rel)
                reports.append(
                    {
                        "changed_file": rel,
                        **rep.model_dump(mode="json"),
                    }
                )
            return {
                "rev_range": rev_range or None,
                "changed_files": changed,
                "analyzed_count": len(reports),
                "truncated": len(changed) > 50,
                "reports": reports,
                "note": (
                    "Read-only Git diff and static impact estimate only. Statically affected "
                    "components are not proven to fail at runtime."
                ),
            }

        return await asyncio.to_thread(_compute)

    @app.post("/api/intelligence/coverage", dependencies=[Depends(require_token)])
    async def api_intelligence_coverage(req: CoverageImportRequest) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before importing coverage data."
            )
        if not req.coverage_path and req.content is None:
            raise HTTPException(
                status_code=400, detail="Provide either 'coverage_path' or 'content'."
            )
        repo_root = state.repo_path

        def _import() -> dict[str, Any]:
            tmp_path: Path | None = None
            try:
                if req.coverage_path:
                    if not _is_safe_rel_path(req.coverage_path):
                        raise HTTPException(
                            status_code=400,
                            detail="coverage_path must be a safe repository-relative path.",
                        )
                    resolved_repo = repo_root.resolve()
                    target = (repo_root / req.coverage_path.replace("\\", "/")).resolve()
                    if resolved_repo not in target.parents and target != resolved_repo:
                        raise HTTPException(
                            status_code=400,
                            detail="coverage_path resolves outside the repository root.",
                        )
                    if not target.is_file():
                        raise HTTPException(
                            status_code=404,
                            detail=f"Coverage file not found: {req.coverage_path}",
                        )
                    fmt = req.format or (
                        "coverage_py_json" if target.suffix.lower() == ".json" else "lcov"
                    )
                    snap = (
                        import_coverage_py_json(target)
                        if fmt == "coverage_py_json"
                        else import_lcov(target)
                    )
                    source_label = req.coverage_path.replace("\\", "/")
                else:
                    encoded = (req.content or "").encode("utf-8", errors="replace")
                    if len(encoded) > MAX_TRACE_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=(
                                "Coverage content exceeds max size limit "
                                f"({MAX_TRACE_BYTES} bytes)."
                            ),
                        )
                    chosen_fmt = req.format
                    if chosen_fmt not in ("coverage_py_json", "lcov"):
                        stripped = (req.content or "").lstrip()
                        chosen_fmt = "coverage_py_json" if stripped.startswith("{") else "lcov"
                    suffix = ".json" if chosen_fmt == "coverage_py_json" else ".info"
                    with tempfile.NamedTemporaryFile(mode="wb", suffix=suffix, delete=False) as tmp:
                        tmp.write(encoded)
                        tmp_path = Path(tmp.name)
                    snap = (
                        import_coverage_py_json(tmp_path)
                        if chosen_fmt == "coverage_py_json"
                        else import_lcov(tmp_path)
                    )
                    source_label = "<uploaded-coverage>"
            except (ValueError, Exception) as exc:
                if isinstance(exc, HTTPException):
                    raise
                raise HTTPException(
                    status_code=400, detail=f"Invalid coverage report: {exc}"
                ) from exc
            finally:
                if tmp_path is not None and tmp_path.exists():
                    with suppress(OSError):
                        tmp_path.unlink()

            all_files = sorted(set(snap.covered_lines) | set(snap.uncovered_lines))
            files_out = []
            total_cov = 0
            total_uncov = 0
            for fp in all_files[:300]:
                cov = sorted(snap.covered_lines.get(fp, set()))
                uncov = sorted(snap.uncovered_lines.get(fp, set()))
                total_cov += len(cov)
                total_uncov += len(uncov)
                denom = len(cov) + len(uncov)
                files_out.append(
                    {
                        "path": fp,
                        "covered_count": len(cov),
                        "uncovered_count": len(uncov),
                        "coverage_percent": round((len(cov) / denom) * 100, 1) if denom else None,
                        "covered_lines": cov[:200],
                        "uncovered_lines": uncov[:200],
                    }
                )
            overall_denom = total_cov + total_uncov
            return {
                "source_path": source_label,
                "format": snap.format,
                "imported_at": snap.imported_at,
                "files_count": len(all_files),
                "truncated": len(all_files) > 300,
                "covered_total": total_cov,
                "uncovered_total": total_uncov,
                "coverage_percent": (
                    round((total_cov / overall_denom) * 100, 1) if overall_denom else None
                ),
                "files": files_out,
                "note": snap.note,
            }

        return await asyncio.to_thread(_import)

    @app.get("/api/intelligence/api-specs", dependencies=[Depends(require_token)])
    async def api_intelligence_api_specs(
        limit: int = Query(default=500, ge=1, le=2000),
    ) -> dict[str, Any]:
        if state.latest_result is None or state.repo_path is None:
            raise HTTPException(
                status_code=404, detail="Run a scan before inspecting API specifications."
            )
        cached = state.api_specs_cache.get(state.scan_version)
        if cached is not None and limit == 500:
            return cached

        result = state.latest_result
        repo_root = state.repo_path

        def _compute() -> dict[str, Any]:
            ops: list[ApiSpecOperation] = []
            spec_files: list[str] = []
            for f in result.files:
                if f.skipped_reason is not None:
                    continue
                low = f.path.lower()
                if not low.endswith((".json", ".graphql", ".gql", ".proto")):
                    continue
                try:
                    text = read_bytes_safe(repo_root / f.path, 5 * 1024 * 1024).decode(
                        "utf-8", errors="replace"
                    )
                except OSError:
                    continue
                parsed_ops: list[ApiSpecOperation] = []
                if low.endswith(".json"):
                    parsed_ops = parse_openapi_json(text, f.path)
                elif low.endswith((".graphql", ".gql")):
                    parsed_ops = parse_graphql_sdl(text, f.path)
                elif low.endswith(".proto"):
                    parsed_ops = parse_proto_services(text, f.path)
                if parsed_ops:
                    spec_files.append(f.path)
                    ops.extend(parsed_ops)

            routes = [
                (r.id, r.method, r.normalized_path, r.file, r.line) for r in result.api.routes
            ]
            symbols = [
                (sym.name, sym.parent, mod.path, sym.line)
                for mod in result.modules
                for sym in mod.symbols
            ]
            matches = (
                match_openapi_to_routes(ops, routes)
                + match_graphql_to_symbols(ops, symbols)
                + match_proto_to_symbols(ops, symbols)
            )
            format_counts: dict[str, int] = {}
            for op in ops:
                format_counts[op.spec_format] = format_counts.get(op.spec_format, 0) + 1
            status_counts: dict[str, int] = {}
            for m in matches:
                status_counts[m.status] = status_counts.get(m.status, 0) + 1

            return {
                "spec_files": spec_files,
                "totals": {
                    "operations": len(ops),
                    "matches": len(matches),
                },
                "format_counts": format_counts,
                "status_counts": status_counts,
                "operations": [dataclasses.asdict(o) for o in ops[:limit]],
                "matches": [dataclasses.asdict(m) for m in matches[:limit]],
                "truncated": len(ops) > limit or len(matches) > limit,
                "note": (
                    "Structural specification matches only; similar names alone never establish "
                    "a confirmed runtime implementation."
                ),
            }

        payload = await asyncio.to_thread(_compute)
        if limit == 500:
            state.api_specs_cache[state.scan_version] = payload
        return payload

    @app.post("/api/tests/run", dependencies=[Depends(require_token)])
    async def api_tests_run(req: TestRunRequest) -> dict[str, Any]:
        if not req.authorized:
            raise HTTPException(
                status_code=403,
                detail="Explicit user authorization (authorized=true) is required to run tests.",
            )
        if state.repo_path is None:
            raise HTTPException(status_code=400, detail="Select and scan a repository first.")

        await state.broadcast("test_started", {"framework": req.framework.value})
        try:
            run_result = await asyncio.to_thread(
                run_tests,
                state.repo_path,
                authorized=True,
                framework=req.framework,
                target=req.target,
                timeout_seconds=req.timeout_seconds,
            )
        except AuthorizationError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except NeuroverseError as exc:
            from neuroverse.testing.isolation import IsolationUnavailableError

            if isinstance(exc, IsolationUnavailableError):
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        store = state.store()
        baseline = store.get_baseline_test_run(str(state.repo_path)) if store else None
        regressions = compare_test_runs(run_result, baseline)
        if store:
            store.save_test_run(str(state.repo_path), run_result, as_baseline=req.save_as_baseline)

        if state.latest_result is not None:
            test_findings = build_test_findings(run_result, regressions)
            static_findings = [
                f
                for f in state.latest_result.findings
                if f.kind.value not in ("test-failure", "test-regression")
            ]
            combined_findings = static_findings + test_findings
            new_graph = build_graph(
                state.latest_result.repository.name,
                state.latest_result.files,
                state.latest_result.modules,
                state.latest_result.dependencies,
                state.latest_result.frameworks,
                api=state.latest_result.api,
                findings=combined_findings,
            )
            new_health = compute_health(
                combined_findings,
                api_analyzed=bool(state.latest_result.api.routes or state.latest_result.api.calls),
                dependency_analyzed=bool(state.latest_result.modules),
                tests_passed=run_result.passed,
                tests_failed=run_result.failed + run_result.errors,
                tests_total=run_result.total,
            )
            new_tests = TestIntelligence(
                discovered_suites=state.latest_result.tests.discovered_suites,
                latest_run=run_result,
                regressions=regressions,
                baseline_run_id=baseline.run_id if baseline else run_result.run_id,
            )
            state.set_scan_result(
                state.latest_result.model_copy(
                    update={
                        "tests": new_tests,
                        "findings": combined_findings,
                        "graph": new_graph,
                        "health": new_health,
                        "stats": state.latest_result.stats.model_copy(
                            update={
                                "findings": len(combined_findings),
                                "graph_nodes": len(new_graph.nodes),
                                "graph_edges": len(new_graph.edges),
                            }
                        ),
                    }
                )
            )

        await state.broadcast(
            "test_completed",
            {
                "run_id": run_result.run_id,
                "passed": run_result.passed,
                "failed": run_result.failed,
                "total": run_result.total,
                "regressions": len(regressions),
            },
        )
        return {
            "run": run_result.model_dump(mode="json"),
            "regressions": [r.model_dump(mode="json") for r in regressions],
            "result": state.latest_result.model_dump(mode="json") if state.latest_result else None,
        }

    @app.get("/api/history", dependencies=[Depends(require_token)])
    async def api_history() -> dict[str, Any]:
        store = state.store()
        if store is None:
            return {"snapshots": [], "test_runs": []}
        snaps = [
            {
                "id": s.id,
                "repo_path": s.repo_path,
                "repo_name": s.repo_name,
                "commit_sha": s.commit_sha,
                "branch": s.branch,
                "scanned_at": s.scanned_at,
                "health_status": s.health_status,
                "health_score": s.health_score,
                "files_total": s.files_total,
                "findings_count": s.findings_count,
            }
            for s in store.list_snapshots(str(state.repo_path))
        ]
        runs = store.list_test_runs(str(state.repo_path))
        return {"snapshots": snaps, "test_runs": runs}

    @app.get("/api/history/diff", dependencies=[Depends(require_token)])
    async def api_history_diff(
        older_id: str = Query(...), newer_id: str = Query(...)
    ) -> dict[str, Any]:
        store = state.store()
        if store is None:
            raise HTTPException(status_code=404, detail="No history store active.")
        diff = store.diff_snapshots(older_id, newer_id)
        if diff is None:
            raise HTTPException(status_code=404, detail="One or both snapshot IDs were not found.")
        return diff

    @app.get("/api/history/{snapshot_id}", dependencies=[Depends(require_token)])
    async def api_history_get(snapshot_id: str) -> dict[str, Any]:
        store = state.store()
        if store is None:
            raise HTTPException(status_code=404, detail="No history store active.")
        snap = store.get_snapshot(snapshot_id)
        if snap is None:
            raise HTTPException(status_code=404, detail="Snapshot not found.")
        state.set_scan_result(snap, snapshot_id=snapshot_id)
        return {"result": snap.model_dump(mode="json")}

    @app.post("/api/watch/start", dependencies=[Depends(require_token)])
    async def api_watch_start(req: WatchRequest) -> dict[str, Any]:
        target = resolve_root(req.path) if req.path else state.repo_path
        if target is None:
            raise HTTPException(status_code=400, detail="No repository path specified.")
        state.stop_watcher()

        def on_change(paths: list[str]) -> None:
            state.broadcast_threadsafe("files_changed", {"paths": paths})

        state.watcher = RepositoryWatcher(target, on_change)
        state.watcher.start()
        return {"watching": True, "path": str(target)}

    @app.post("/api/watch/stop", dependencies=[Depends(require_token)])
    async def api_watch_stop() -> dict[str, Any]:
        state.stop_watcher()
        return {"watching": False}

    async def _build_report_response(
        *,
        snapshot_id: str | None = None,
        repo_path: str | None = None,
        fmt: str = "markdown",
    ) -> PlainTextResponse | JSONResponse:
        target_result: ScanResult | None = None
        if snapshot_id:
            store = state.store()
            if store is not None:
                target_result = store.get_snapshot(snapshot_id)
        if target_result is None:
            target_result = state.latest_result
        if target_result is None:
            resolved_store: HistoryStore | None = state.store()
            if resolved_store is None and repo_path:
                try:
                    resolved_store = HistoryStore(default_db_path(resolve_root(repo_path)))
                except NeuroverseError:
                    resolved_store = None
            if resolved_store is not None:
                recent = resolved_store.list_snapshots(
                    str(state.repo_path) if state.repo_path else None, limit=1
                )
                if recent:
                    target_result = resolved_store.get_snapshot(recent[0].id)
                    if target_result is not None:
                        state.set_scan_result(target_result, snapshot_id=recent[0].id)
        if target_result is None:
            raise HTTPException(
                status_code=404, detail="No scan result available to report. Run a scan first."
            )
        if fmt.lower() == "json":
            payload = await asyncio.to_thread(generate_json_report, target_result)
            return JSONResponse(payload)
        md = await asyncio.to_thread(generate_markdown_report, target_result)
        return PlainTextResponse(md, media_type="text/markdown")

    @app.post("/api/report", dependencies=[Depends(require_token)], response_model=None)
    async def api_report_post(
        req: Annotated[ReportRequest | None, Body()] = None,
        format: str = Query(default="markdown"),
    ) -> PlainTextResponse | JSONResponse:
        chosen_fmt = req.format if req is not None else format
        return await _build_report_response(
            snapshot_id=req.snapshot_id if req is not None else None,
            repo_path=req.repo_path if req is not None else None,
            fmt=chosen_fmt,
        )

    @app.get("/api/report", dependencies=[Depends(require_token)], response_model=None)
    async def api_report_get(
        snapshot_id: str | None = Query(default=None),
        repo_path: str | None = Query(default=None),
        format: str = Query(default="markdown"),
    ) -> PlainTextResponse | JSONResponse:
        return await _build_report_response(
            snapshot_id=snapshot_id, repo_path=repo_path, fmt=format
        )

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket) -> None:
        if not validate_websocket(websocket, token):
            await websocket.close(code=4401)
            return
        await websocket.accept()
        state.ws_clients.add(websocket)
        await websocket.send_json({"event": "connected", "data": {"version": __version__}})
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            state.ws_clients.discard(websocket)

    if static_dir and static_dir.is_dir() and (static_dir / "index.html").is_file():
        assets = static_dir / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/")
        async def serve_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")
    else:

        @app.get("/")
        async def serve_missing_bundle() -> HTMLResponse:
            html = (
                "<!doctype html><html lang='en'><head><meta charset='UTF-8'/>"
                "<title>NEUROVERSE — Frontend Bundle Missing</title>"
                "<style>body{background:#030712;color:#e2e8f0;font-family:system-ui,sans-serif;"
                "display:flex;align-items:center;justify-content:center;min-height:100vh;"
                "margin:0;padding:24px}"
                ".card{max-width:560px;background:#0f172a;border:1px solid #334155;"
                "border-radius:16px;padding:24px}"
                "code{background:#1e293b;padding:2px 6px;border-radius:6px;color:#67e8f9}"
                "</style></head>"
                "<body><div class='card'><h2>NEUROVERSE Frontend Bundle Missing</h2>"
                "<p>The local API server is running, but the built dashboard assets "
                "(<code>_static/index.html</code> or <code>frontend/dist</code>) were not found."
                "</p>"
                "<p>Install a packaged release with <code>python -m pip install "
                '"neuroverse[viz]"</code> or build the frontend from source with '
                "<code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>.</p>"
                "</div></body></html>"
            )
            return HTMLResponse(html, status_code=503)

    return app


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def find_ephemeral_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def run_server(
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    session_token: str | None = None,
    initial_repo: str | None = None,
    static_dir: Path | None = None,
    print_ready: bool = True,
    allow_network: bool = False,
) -> None:
    """Start the local FastAPI server (loopback-only unless ``allow_network=True``)."""
    if not allow_network and host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing to bind non-loopback host '{host}' without explicit allow_network=True."
        )
    actual_port = port if port > 0 else find_ephemeral_port()
    token = session_token or generate_session_token()
    app = create_app(session_token=token, initial_repo=initial_repo, static_dir=static_dir)
    if print_ready:
        print(f"NEUROVERSE_READY port={actual_port} token={token}", flush=True)
    uvicorn.run(app, host=host, port=actual_port, log_level="warning")
