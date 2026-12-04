"""Feature discovery and module/route/test/finding mapping."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import PurePosixPath

from neuroverse.models.code import ModuleInfo
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.findings import Finding
from neuroverse.models.intelligence import FeatureCluster
from neuroverse.models.routes import ApiIntelligence
from neuroverse.models.testing import DiscoveredTestSuite


def _cluster_key(path: str, role: FileRole) -> tuple[str, str]:
    """Group files into meaningful architectural features/subsystems."""
    parts = PurePosixPath(path).parts
    if role is FileRole.TEST or (parts and parts[0].lower() in ("tests", "test", "e2e")):
        return "testing", "Testing & QA"
    if len(parts) >= 2:
        top = parts[0]
        if top in ("src", "app", "packages", "services") and len(parts) >= 3:
            sub = f"{top}/{parts[1]}"
            return sub, parts[1].replace("_", " ").replace("-", " ").title()
        return top, top.replace("_", " ").replace("-", " ").title()
    return "root", "Core / Root"


def discover_features(
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    api: ApiIntelligence,
    findings: Sequence[Finding],
    test_suites: Sequence[DiscoveredTestSuite] = (),
) -> list[FeatureCluster]:
    """Discover logical features/subsystems and map modules, routes, tests, and findings."""
    mod_paths = {m.path for m in modules}
    test_paths = {t.path for t in test_suites}

    buckets: dict[str, dict[str, object]] = {}

    def ensure(cid: str, name: str, kind: str = "subsystem") -> dict[str, object]:
        if cid not in buckets:
            buckets[cid] = {
                "id": f"feature:{cid}",
                "name": name,
                "kind": kind,
                "modules": set(),
                "files": set(),
                "routes": set(),
                "tests": set(),
                "findings": set(),
            }
        return buckets[cid]

    file_to_cluster: dict[str, str] = {}
    for f in files:
        cid, label = _cluster_key(f.path, f.role)
        kind = "testing" if cid == "testing" else "subsystem"
        lower = cid.lower()
        if any(k in lower for k in ("front", "ui", "web", "client")):
            kind = "frontend_ui"
        elif any(k in lower for k in ("back", "api", "server", "service")):
            kind = "backend_service"
        b = ensure(cid, label, kind)
        b["files"].add(f.path)  # type: ignore[attr-defined]
        file_to_cluster[f.path] = cid
        if f.path in mod_paths:
            b["modules"].add(f.path)  # type: ignore[attr-defined]
        if f.path in test_paths:
            b["tests"].add(f.path)  # type: ignore[attr-defined]

    for route in api.routes:
        cid = file_to_cluster.get(route.file)
        if cid and cid in buckets:
            buckets[cid]["routes"].add(route.id)  # type: ignore[attr-defined]

    node_to_cluster: dict[str, str] = {}
    for path, cid in file_to_cluster.items():
        node_to_cluster[f"file:{path}"] = cid
        node_to_cluster[f"module:{path}"] = cid
    for route in api.routes:
        cid = file_to_cluster.get(route.file)
        if cid:
            node_to_cluster[route.id] = cid

    for finding in findings:
        for nid in finding.node_ids:
            cid = node_to_cluster.get(nid)
            if cid and cid in buckets:
                buckets[cid]["findings"].add(finding.id)  # type: ignore[attr-defined]

    clusters = [
        FeatureCluster(
            id=str(b["id"]),
            name=str(b["name"]),
            kind=str(b["kind"]),
            module_paths=sorted(b["modules"]),  # type: ignore[arg-type]
            file_paths=sorted(b["files"]),  # type: ignore[arg-type]
            route_ids=sorted(b["routes"]),  # type: ignore[arg-type]
            test_paths=sorted(b["tests"]),  # type: ignore[arg-type]
            finding_ids=sorted(b["findings"]),  # type: ignore[arg-type]
        )
        for b in buckets.values()
    ]
    clusters.sort(key=lambda c: (-len(c.file_paths), c.name))
    return clusters
