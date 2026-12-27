"""The scan pipeline: walk -> classify/hash -> analyze -> detect -> graph -> result."""

from __future__ import annotations

import logging
import os
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from neuroverse._version import SCHEMA_VERSION
from neuroverse.analyzers.api_matching import match_api
from neuroverse.analyzers.base import AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.languages import DEFAULT_LANGUAGE_REGISTRY
from neuroverse.analyzers.registry import AnalyzerRegistry, default_registry
from neuroverse.config import ScanConfig
from neuroverse.diagnostics.api_findings import build_api_findings
from neuroverse.diagnostics.bug_patterns import build_bug_pattern_findings
from neuroverse.diagnostics.security import run_security_analysis
from neuroverse.errors import ScanCancelledError
from neuroverse.graph.builder import build_graph
from neuroverse.graph.serialization import generator_info
from neuroverse.health.summary import compute_health
from neuroverse.intelligence.boundaries import analyze_boundaries
from neuroverse.intelligence.complexity import analyze_complexity
from neuroverse.intelligence.dead_code import detect_dead_code
from neuroverse.intelligence.dependencies import (
    analyze_dependencies,
    detect_strongly_connected_components,
)
from neuroverse.intelligence.features import discover_features
from neuroverse.intelligence.hotspots import compute_hotspots
from neuroverse.models.code import ModuleInfo, ParseStatus
from neuroverse.models.files import FileInfo, LanguageStat, ScanWarning
from neuroverse.models.intelligence import ArchitectureIntelligence, StaticAnalysisReport
from neuroverse.models.result import RepositoryInfo, ScanResult, ScanStats
from neuroverse.models.routes import ApiIntelligence
from neuroverse.models.testing import TestIntelligence
from neuroverse.scanner.classify import (
    LANGUAGE_CATEGORIES,
    classify_role,
    detect_language,
    is_sensitive,
    needs_head,
)
from neuroverse.scanner.frameworks import detect_frameworks
from neuroverse.scanner.gitinfo import read_git_info
from neuroverse.scanner.ignore import IgnoreRules
from neuroverse.scanner.paths import read_head, resolve_root, sha256_file
from neuroverse.scanner.walker import DiscoveredFile, walk_repository
from neuroverse.storage.cache import CachedFileEntry, ScanCache
from neuroverse.testing.discovery import discover_tests

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ScanProgress:
    """Progress notification passed to the optional callback."""

    stage: str
    completed: int = 0
    total: int | None = None


ProgressCallback = Callable[[ScanProgress], None]


class CancellationToken:
    """Thread-safe cooperative cancellation signal for long-running scans."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        """Request cancellation of the active scan."""
        self._event.set()

    @property
    def is_cancelled(self) -> bool:
        """True once ``cancel()`` has been called."""
        return self._event.is_set()

    def check(self, stage: str = "") -> None:
        """Raise :class:`ScanCancelledError` if cancellation was requested."""
        if self._event.is_set():
            detail = f" during stage '{stage}'" if stage else ""
            raise ScanCancelledError(f"Repository scan cancelled{detail}.")


def _describe_file(
    found: DiscoveredFile,
    config: ScanConfig,
    warnings: list[ScanWarning],
    cached_entry: CachedFileEntry | None = None,
) -> FileInfo:
    sensitive = is_sensitive(found.rel_path)
    head: bytes | None = None
    if not sensitive and needs_head(found.rel_path) and found.size_bytes > 0:
        try:
            head = read_head(found.abs_path)
        except OSError:
            head = None
    language, basis = detect_language(found.rel_path, head)
    role = classify_role(found.rel_path, language)

    sha: str | None = None
    skipped: str | None = None
    if sensitive:
        skipped = "sensitive-file"
    elif found.size_bytes > config.max_file_size_bytes:
        skipped = "file-too-large"
        warnings.append(
            ScanWarning(
                code="file-too-large",
                message=f"{found.size_bytes} bytes exceeds limit of "
                f"{config.max_file_size_bytes}; listed but not hashed or parsed.",
                path=found.rel_path,
            )
        )
    elif (
        cached_entry is not None
        and cached_entry.size_bytes == found.size_bytes
        and cached_entry.mtime_ns == found.mtime_ns
    ):
        sha = cached_entry.sha256
    else:
        try:
            sha = sha256_file(found.abs_path)
        except OSError as exc:
            skipped = "unreadable"
            warnings.append(
                ScanWarning(
                    code="unreadable-file",
                    message=f"Cannot read file: {exc.strerror or exc}",
                    path=found.rel_path,
                )
            )
    return FileInfo(
        path=found.rel_path,
        language=language,
        language_basis=basis,
        role=role,
        size_bytes=found.size_bytes,
        sha256=sha,
        sensitive=sensitive,
        skipped_reason=skipped,
    )


_CAPABILITIES: dict[str, str] = DEFAULT_LANGUAGE_REGISTRY.capability_map()


def _language_stats(files: list[FileInfo]) -> list[LanguageStat]:
    counts: Counter[str] = Counter()
    sizes: Counter[str] = Counter()
    for file in files:
        if file.language:
            counts[file.language] += 1
            sizes[file.language] += file.size_bytes
    stats = [
        LanguageStat(
            language=lang,
            category=LANGUAGE_CATEGORIES[lang],
            file_count=counts[lang],
            size_bytes=sizes[lang],
            analysis_capability=_CAPABILITIES.get(lang, "file_only"),
        )
        for lang in counts
    ]
    stats.sort(key=lambda s: (-s.file_count, s.language))
    return stats


def scan_repository(
    root: str | os.PathLike[str],
    config: ScanConfig | None = None,
    *,
    registry: AnalyzerRegistry | None = None,
    progress: ProgressCallback | None = None,
    cancel_token: CancellationToken | None = None,
) -> ScanResult:
    """Scan ``root`` and return a :class:`ScanResult`.

    Read-only: never modifies, imports or executes anything in the repository.
    Raises :class:`~neuroverse.errors.InvalidRepositoryPathError` for unsafe/invalid roots
    and :class:`~neuroverse.errors.ConfigurationError` for invalid configuration. Problems
    with individual files are recorded as warnings, never raised.
    """
    started = time.perf_counter()
    config = config or ScanConfig()
    registry = registry or default_registry()
    analyzers = registry.enabled(config.disabled_analyzers)  # validates names early
    repo_root = resolve_root(root, allow_broad_root=config.allow_broad_root)

    def notify(stage: str, completed: int = 0, total: int | None = None) -> None:
        if progress is not None:
            progress(ScanProgress(stage, completed, total))

    def check_cancelled(stage: str) -> None:
        if cancel_token is not None:
            cancel_token.check(stage)

    check_cancelled("walk")
    notify("walk")
    rules = IgnoreRules(config.extra_excludes, respect_gitignore=config.respect_gitignore)
    walked = walk_repository(repo_root, config, rules)
    warnings: list[ScanWarning] = list(walked.warnings)

    scan_cache: ScanCache | None = None
    cached_entries: dict[str, CachedFileEntry] = {}
    cached_modules: dict[str, tuple[str, ModuleInfo]] = {}
    if config.incremental_cache:
        cache_db = (
            Path(config.cache_dir) / "scan_cache.db"
            if config.cache_dir
            else repo_root / ".neuroverse" / "scan_cache.db"
        )
        scan_cache = ScanCache(cache_db)
        from neuroverse.storage.cache import compute_config_fingerprint

        cfg_fp = compute_config_fingerprint(config.model_dump(mode="json"))
        scan_cache.ensure_repo_config(str(repo_root), cfg_fp)
        cached_entries = scan_cache.load_fingerprints(str(repo_root))
        cached_modules = scan_cache.load_modules(str(repo_root))

    files: list[FileInfo] = []
    total = len(walked.files)
    if total >= config.large_repo_warning_threshold:
        warnings.append(
            ScanWarning(
                code="large-repository",
                message=(
                    f"Repository has {total} files (>= {config.large_repo_warning_threshold}). "
                    "Consider configuring extra_excludes or incremental_cache for faster scans."
                ),
            )
        )
    if total >= 32:

        def _worker(found: DiscoveredFile) -> tuple[FileInfo, list[ScanWarning]]:
            local_warnings: list[ScanWarning] = []
            info = _describe_file(found, config, local_warnings, cached_entries.get(found.rel_path))
            return info, local_warnings

        workers = min(8, max(2, os.cpu_count() or 4))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for index, (info, local_warnings) in enumerate(
                pool.map(_worker, walked.files, chunksize=16), start=1
            ):
                files.append(info)
                warnings.extend(local_warnings)
                if index % 200 == 0:
                    check_cancelled("hash")
                    notify("hash", index, total)
    else:
        for index, found in enumerate(walked.files, start=1):
            files.append(
                _describe_file(found, config, warnings, cached_entries.get(found.rel_path))
            )
            if index % 200 == 0:
                check_cancelled("hash")
                notify("hash", index, total)
    check_cancelled("hash")
    notify("hash", total, total)

    from neuroverse.storage.snapshot import capture_snapshot, verify_snapshot

    _sha_map = {f.path: f.sha256 for f in files if f.sha256 is not None}
    pre_snapshot = capture_snapshot(
        repo_root,
        [f.path for f in files if f.skipped_reason is None],
        sha256_by_path=_sha_map,
    )

    merged = AnalyzerResult()
    for analyzer in analyzers:
        check_cancelled(f"analyze:{analyzer.name}")
        notify(f"analyze:{analyzer.name}")
        context = AnalyzerContext(
            root=repo_root,
            files=tuple(files),
            config=config,
            prior=merged,
            cached_modules=cached_modules or None,
        )
        t0 = time.perf_counter()
        try:
            merged.extend(analyzer.analyze(context))
            logger.debug("Analyzer %s completed in %.4fs", analyzer.name, time.perf_counter() - t0)
        except Exception as exc:  # one failing analyzer must not abort the whole scan
            logger.exception("Analyzer %s failed", analyzer.name)
            warnings.append(
                ScanWarning(
                    code="analyzer-failed",
                    message=f"Analyzer '{analyzer.name}' failed: {type(exc).__name__}",
                )
            )
    warnings.extend(merged.warnings)

    skipped_paths = {f.path for f in files if f.skipped_reason is not None}
    post_walked = walk_repository(repo_root, config, rules)
    post_paths = {f.rel_path for f in post_walked.files if f.rel_path not in skipped_paths}
    snap_check = verify_snapshot(
        repo_root,
        pre_snapshot,
        verify_content=True,
        max_file_size_bytes=config.max_file_size_bytes,
        current_paths=post_paths,
    )
    if not snap_check.consistent:
        warnings.append(
            ScanWarning(
                code="snapshot-inconsistent",
                message=(
                    f"Repository changed during scan (mode={snap_check.verification_mode}, "
                    f"modified={list(snap_check.modified_paths)}, "
                    f"deleted={list(snap_check.deleted_paths)}, "
                    f"added={list(snap_check.added_paths)}); "
                    "cache publication skipped to avoid mixing versions."
                ),
            )
        )
    elif scan_cache is not None:
        new_entries = [
            CachedFileEntry(
                path=found.rel_path,
                size_bytes=found.size_bytes,
                mtime_ns=found.mtime_ns,
                sha256=info.sha256,
            )
            for found, info in zip(walked.files, files, strict=True)
            if info.sha256 is not None
        ]
        scan_cache.save_fingerprints(str(repo_root), new_entries)
        sha_by_path = {f.path: f.sha256 for f in files if f.sha256 is not None}
        to_cache = [
            (m.path, sha_by_path[m.path], m) for m in merged.modules if m.path in sha_by_path
        ]
        scan_cache.save_modules(str(repo_root), to_cache)

    frameworks = detect_frameworks(merged.dependencies, merged.modules)
    api = ApiIntelligence(
        routes=sorted(merged.routes, key=lambda r: r.id),
        calls=sorted(merged.api_calls, key=lambda c: c.id),
        matches=match_api(merged.routes, merged.api_calls),
        base_urls=merged.api_bases,
    )
    check_cancelled("intelligence")
    notify("intelligence")
    cycles, undeclared_imports, unresolved_imports, dep_findings = analyze_dependencies(
        merged.modules, merged.dependencies
    )
    bug_findings = (
        sorted(
            merged.findings,
            key=lambda f: (f.rule_id or "", f.evidence[0].path or "", f.evidence[0].line or 0),
        )
        if any(a.name == "python-imports" for a in analyzers)
        else build_bug_pattern_findings(repo_root, files, merged.modules, config)
    )
    findings = build_api_findings(api) + dep_findings + bug_findings
    if config.enable_security_scan:
        findings.extend(run_security_analysis(repo_root, files, merged.modules, config))
    test_suites = discover_tests(files, merged.modules, merged.dependencies)
    features = discover_features(files, merged.modules, api, findings, test_suites)
    architecture = ArchitectureIntelligence(
        circular_dependencies=cycles,
        undeclared_imports=undeclared_imports,
        unresolved_imports=unresolved_imports,
        features=features,
    )
    tests_info = TestIntelligence(discovered_suites=test_suites)
    check_cancelled("graph")
    notify("graph")
    locked_for_graph: list[tuple[str, str, str, str, str, int | None]] = []
    from neuroverse.analyzers.lockfiles import (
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
    )
    from neuroverse.scanner.paths import read_bytes_safe as _read_lock_bytes

    _lock_parsers = {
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
    for _lf in files:
        if _lf.skipped_reason is not None:
            continue
        _lp = _lock_parsers.get(Path(_lf.path).name.lower())
        if _lp is None:
            continue
        try:
            _lt = _read_lock_bytes(repo_root / _lf.path, config.max_file_size_bytes).decode(
                "utf-8", errors="replace"
            )
            _lres = _lp(_lt, _lf.path)
            warnings.extend(_lres.warnings)
            for _pkg in _lres.packages:
                locked_for_graph.append(
                    (
                        _pkg.ecosystem.value,
                        _pkg.name,
                        _pkg.version,
                        _pkg.source_path,
                        _pkg.scope.value,
                        _pkg.line,
                    )
                )
        except OSError:
            continue

    graph = build_graph(
        repo_root.name,
        files,
        merged.modules,
        merged.dependencies,
        frameworks,
        api=api,
        findings=findings,
        locked_packages=locked_for_graph,
    )
    check_cancelled("static-analysis")
    notify("static-analysis")
    sccs = detect_strongly_connected_components(merged.modules)
    dead_code = detect_dead_code(merged.modules, files, api.routes, graph, test_suites)
    complexity_metrics = analyze_complexity(merged.modules, config)
    hotspots = compute_hotspots(merged.modules, graph, complexity_metrics, sccs)
    boundary_violations = analyze_boundaries(files, merged.modules, graph, features, config)
    entry_paths = {m.path for m in merged.modules if m.is_entry_point}
    entry_callers = [
        n.id
        for n in graph.nodes
        if n.kind.value in ("route", "function", "method")
        and (n.kind.value == "route" or n.path in entry_paths)
    ][:60]
    static_analysis = StaticAnalysisReport(
        sccs=sccs,
        dead_code=dead_code,
        complexity_metrics=complexity_metrics,
        hotspots=hotspots,
        boundary_violations=boundary_violations,
        entry_point_callers=entry_callers,
        summary_counts={
            "cycles": len(cycles),
            "sccs": len(sccs),
            "dead_code": len(dead_code),
            "complexity_warnings": sum(1 for c in complexity_metrics if c.exceeded_thresholds),
            "hotspots": len(hotspots),
            "boundary_violations": len(boundary_violations),
        },
    )

    warnings.sort(key=lambda w: (w.path or "", w.code, w.message))
    stats = ScanStats(
        files_total=len(files),
        files_hashed=sum(1 for f in files if f.sha256 is not None),
        files_by_role=dict(sorted(Counter(f.role.value for f in files).items())),
        python_modules=len(merged.modules),
        python_parse_failures=sum(
            1 for m in merged.modules if m.parse_status is ParseStatus.FAILED
        ),
        imports_total=sum(len(m.imports) for m in merged.modules),
        routes=len(api.routes),
        api_calls=len(api.calls),
        api_matches=len(api.matches),
        findings=len(findings),
        dependencies_total=len(merged.dependencies),
        ignored_entries=walked.ignored_entries,
        truncated=walked.truncated,
        graph_nodes=len(graph.nodes),
        graph_edges=len(graph.edges),
        duration_seconds=round(time.perf_counter() - started, 4),
    )
    return ScanResult(
        schema_version=SCHEMA_VERSION,
        generator=generator_info(),
        scanned_at=datetime.now(UTC),
        repository=RepositoryInfo(
            name=repo_root.name, root_path=str(repo_root), git=read_git_info(repo_root)
        ),
        config=config,
        files=files,
        languages=_language_stats(files),
        frameworks=frameworks,
        modules=merged.modules,
        dependencies=merged.dependencies,
        api=api,
        architecture=architecture,
        static_analysis=static_analysis,
        tests=tests_info,
        findings=findings,
        graph=graph,
        health=compute_health(
            findings,
            api_analyzed=bool(api.routes or api.calls),
            dependency_analyzed=bool(merged.modules),
        ),
        warnings=warnings,
        stats=stats,
    )
