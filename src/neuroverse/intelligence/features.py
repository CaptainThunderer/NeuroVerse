"""Feature discovery and module/route/test/finding mapping."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from neuroverse.models.code import ModuleInfo
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.findings import Finding
from neuroverse.models.intelligence import FeatureCluster
from neuroverse.models.routes import ApiIntelligence
from neuroverse.models.testing import DiscoveredTestSuite


@dataclass(slots=True)
class _FeatureBucket:
    id: str
    name: str
    kind: str
    modules: set[str] = field(default_factory=set)
    files: set[str] = field(default_factory=set)
    routes: set[str] = field(default_factory=set)
    tests: set[str] = field(default_factory=set)
    findings: set[str] = field(default_factory=set)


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

    buckets: dict[str, _FeatureBucket] = {}

    def ensure(cid: str, name: str, kind: str = "subsystem") -> _FeatureBucket:
        if cid not in buckets:
            buckets[cid] = _FeatureBucket(id=f"feature:{cid}", name=name, kind=kind)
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
        b.files.add(f.path)
        file_to_cluster[f.path] = cid
        if f.path in mod_paths:
            b.modules.add(f.path)
        if f.path in test_paths:
            b.tests.add(f.path)

    for route in api.routes:
        cid_opt = file_to_cluster.get(route.file)
        if cid_opt and cid_opt in buckets:
            buckets[cid_opt].routes.add(route.id)

    node_to_cluster: dict[str, str] = {}
    for path, cid in file_to_cluster.items():
        node_to_cluster[f"file:{path}"] = cid
        node_to_cluster[f"module:{path}"] = cid
    for route in api.routes:
        cid_opt = file_to_cluster.get(route.file)
        if cid_opt:
            node_to_cluster[route.id] = cid_opt

    for finding in findings:
        for nid in finding.node_ids:
            cid_opt = node_to_cluster.get(nid)
            if cid_opt and cid_opt in buckets:
                buckets[cid_opt].findings.add(finding.id)

    clusters = [
        FeatureCluster(
            id=b.id,
            name=b.name,
            kind=b.kind,
            module_paths=sorted(b.modules),
            file_paths=sorted(b.files),
            route_ids=sorted(b.routes),
            test_paths=sorted(b.tests),
            finding_ids=sorted(b.findings),
        )
        for b in buckets.values()
    ]
    clusters.sort(key=lambda c: (-len(c.file_paths), c.name))
    return clusters
