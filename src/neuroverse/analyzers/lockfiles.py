"""Offline lockfile parsers for Go, Rust, PHP, Ruby, C#, Swift, npm, Poetry, and uv.

Zero network requests and zero package-manager commands are executed. Malformed lockfiles
return partial/empty entries plus structured warnings rather than crashing.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass, field

from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem, DependencyScope
from neuroverse.models.files import ScanWarning


@dataclass(frozen=True, slots=True)
class LockfilePackage:
    name: str
    version: str
    ecosystem: DependencyEcosystem
    source_path: str
    scope: DependencyScope = DependencyScope.RUNTIME
    line: int | None = None


@dataclass(slots=True)
class LockfileResult:
    packages: list[LockfilePackage] = field(default_factory=list)
    warnings: list[ScanWarning] = field(default_factory=list)


def parse_go_sum(text: str, source: str) -> LockfileResult:
    """Parse unique ``(module, version)`` entries from ``go.sum``."""
    res = LockfileResult()
    seen: set[tuple[str, str]] = set()
    for idx, raw in enumerate(text.splitlines(), start=1):
        parts = raw.strip().split()
        if len(parts) < 3:
            continue
        mod, ver = parts[0], parts[1].removesuffix("/go.mod")
        key = (mod, ver)
        if key in seen:
            continue
        seen.add(key)
        res.packages.append(
            LockfilePackage(
                name=mod,
                version=ver,
                ecosystem=DependencyEcosystem.GO,
                source_path=source,
                line=idx,
            )
        )
    return res


def parse_cargo_lock(text: str, source: str) -> LockfileResult:
    """Parse resolved ``[[package]]`` entries from ``Cargo.lock``."""
    res = LockfileResult()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse Cargo.lock: {exc}",
                path=source,
            )
        )
        return res
    pkgs = data.get("package")
    if not isinstance(pkgs, list):
        return res
    for pkg in pkgs:
        if isinstance(pkg, dict) and pkg.get("name") and pkg.get("version"):
            res.packages.append(
                LockfilePackage(
                    name=str(pkg["name"]),
                    version=str(pkg["version"]),
                    ecosystem=DependencyEcosystem.RUST,
                    source_path=source,
                )
            )
    return res


def parse_composer_lock(text: str, source: str) -> LockfileResult:
    """Parse ``packages`` and ``packages-dev`` from ``composer.lock``."""
    res = LockfileResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse composer.lock: {exc}",
                path=source,
            )
        )
        return res
    if not isinstance(data, dict):
        return res
    for section, scope in (
        ("packages", DependencyScope.RUNTIME),
        ("packages-dev", DependencyScope.DEV),
    ):
        items = data.get(section)
        if not isinstance(items, list):
            continue
        for pkg in items:
            if isinstance(pkg, dict) and pkg.get("name") and pkg.get("version"):
                res.packages.append(
                    LockfilePackage(
                        name=str(pkg["name"]),
                        version=str(pkg["version"]),
                        ecosystem=DependencyEcosystem.PHP,
                        source_path=source,
                        scope=scope,
                    )
                )
    return res


_GEM_LOCK_SPEC_RE = re.compile(r"^\s{4}([A-Za-z0-9_.-]+)\s+\(([^)]+)\)")


def parse_gemfile_lock(text: str, source: str) -> LockfileResult:
    """Parse resolved gem specs from ``Gemfile.lock``."""
    res = LockfileResult()
    in_specs = False
    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if stripped == "specs:":
            in_specs = True
            continue
        if in_specs and stripped and not raw.startswith(" "):
            in_specs = False
        if not in_specs:
            continue
        m = _GEM_LOCK_SPEC_RE.match(raw)
        if m:
            res.packages.append(
                LockfilePackage(
                    name=m.group(1),
                    version=m.group(2),
                    ecosystem=DependencyEcosystem.RUBY,
                    source_path=source,
                    line=idx,
                )
            )
    return res


def parse_packages_lock_json(text: str, source: str) -> LockfileResult:
    """Parse resolved NuGet packages from ``packages.lock.json``."""
    res = LockfileResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse packages.lock.json: {exc}",
                path=source,
            )
        )
        return res
    deps = data.get("dependencies") if isinstance(data, dict) else None
    if not isinstance(deps, dict):
        return res
    seen: set[tuple[str, str]] = set()
    for _tfm, pkgs in deps.items():
        if not isinstance(pkgs, dict):
            continue
        for name, info in pkgs.items():
            if not isinstance(info, dict):
                continue
            ver = info.get("resolved")
            if not ver:
                continue
            key = (str(name), str(ver))
            if key in seen:
                continue
            seen.add(key)
            res.packages.append(
                LockfilePackage(
                    name=str(name),
                    version=str(ver),
                    ecosystem=DependencyEcosystem.DOTNET,
                    source_path=source,
                )
            )
    return res


def parse_package_resolved(text: str, source: str) -> LockfileResult:
    """Parse Swift ``Package.resolved`` (v1 and v2 formats)."""
    res = LockfileResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse Package.resolved: {exc}",
                path=source,
            )
        )
        return res
    if not isinstance(data, dict):
        return res
    pins = data.get("pins")
    if pins is None and isinstance(data.get("object"), dict):
        pins = data["object"].get("pins")
    if not isinstance(pins, list):
        return res
    for pin in pins:
        if not isinstance(pin, dict):
            continue
        name = pin.get("identity") or pin.get("package")
        raw_state = pin.get("state")
        state = raw_state if isinstance(raw_state, dict) else {}
        ver = state.get("version") or state.get("revision")
        if name and ver:
            res.packages.append(
                LockfilePackage(
                    name=str(name),
                    version=str(ver),
                    ecosystem=DependencyEcosystem.SWIFT,
                    source_path=source,
                )
            )
    return res


def parse_package_lock_json(text: str, source: str) -> LockfileResult:
    """Parse npm ``package-lock.json`` (lockfileVersion 2/3 ``packages`` or v1 ``dependencies``)."""
    res = LockfileResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse package-lock.json: {exc}",
                path=source,
            )
        )
        return res
    if not isinstance(data, dict):
        return res
    seen: set[tuple[str, str]] = set()
    packages = data.get("packages")
    if isinstance(packages, dict):
        for key, info in packages.items():
            if not key or not isinstance(info, dict):
                continue
            ver = info.get("version")
            if not ver:
                continue
            name = key.split("node_modules/")[-1]
            pair = (name, str(ver))
            if pair in seen:
                continue
            seen.add(pair)
            scope = DependencyScope.DEV if info.get("dev") else DependencyScope.RUNTIME
            res.packages.append(
                LockfilePackage(
                    name=name,
                    version=str(ver),
                    ecosystem=DependencyEcosystem.NPM,
                    source_path=source,
                    scope=scope,
                )
            )
        return res
    deps = data.get("dependencies")
    if isinstance(deps, dict):
        for name, info in deps.items():
            if isinstance(info, dict) and info.get("version"):
                scope = DependencyScope.DEV if info.get("dev") else DependencyScope.RUNTIME
                res.packages.append(
                    LockfilePackage(
                        name=str(name),
                        version=str(info["version"]),
                        ecosystem=DependencyEcosystem.NPM,
                        source_path=source,
                        scope=scope,
                    )
                )
    return res


def parse_python_toml_lock(text: str, source: str) -> LockfileResult:
    """Parse resolved ``[[package]]`` entries from ``poetry.lock``, ``uv.lock``, or ``pdm.lock``."""
    res = LockfileResult()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-lockfile",
                message=f"Could not parse {source}: {exc}",
                path=source,
            )
        )
        return res
    pkgs = data.get("package")
    if not isinstance(pkgs, list):
        return res
    for pkg in pkgs:
        if isinstance(pkg, dict) and pkg.get("name") and pkg.get("version"):
            res.packages.append(
                LockfilePackage(
                    name=str(pkg["name"]),
                    version=str(pkg["version"]),
                    ecosystem=DependencyEcosystem.PYTHON,
                    source_path=source,
                )
            )
    return res


_PNPM_KEY_RE = re.compile(r"^\s{2}['\"]?(?:/)?(@?[^@'\"(]+?)@([^:'\"(\s]+)")


def parse_pnpm_lock_yaml(text: str, source: str) -> LockfileResult:
    """Parse ``packages:`` entries from ``pnpm-lock.yaml`` without external YAML dependencies."""
    res = LockfileResult()
    in_packages = False
    seen: set[tuple[str, str]] = set()
    for idx, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "packages:":
            in_packages = True
            continue
        if in_packages and not raw.startswith((" ", "\t")):
            in_packages = False
        if not in_packages:
            continue
        m = _PNPM_KEY_RE.match(raw)
        if m:
            name, ver = m.group(1), m.group(2)
            key = (name, ver)
            if key not in seen:
                seen.add(key)
                res.packages.append(
                    LockfilePackage(
                        name=name,
                        version=ver,
                        ecosystem=DependencyEcosystem.NPM,
                        source_path=source,
                        line=idx,
                    )
                )
    return res


_YARN_HEADER_RE = re.compile(r"""^["']?(@?[^@:"'\s,]+)@""")
_YARN_VER_RE = re.compile(r"""^\s+version:?\s+["']?([^"'\s]+)["']?""")


def parse_yarn_lock(text: str, source: str) -> LockfileResult:
    """Parse classic (v1) and modern Berry ``yarn.lock`` entries."""
    res = LockfileResult()
    current_name: str | None = None
    current_line: int | None = None
    seen: set[tuple[str, str]] = set()
    for idx, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if not raw.startswith((" ", "\t")):
            m = _YARN_HEADER_RE.match(raw)
            if m and m.group(1) != "__metadata":
                current_name = m.group(1)
                current_line = idx
            else:
                current_name = None
                current_line = None
            continue
        if current_name is not None:
            vm = _YARN_VER_RE.match(raw)
            if vm:
                ver = vm.group(1)
                key = (current_name, ver)
                if key not in seen:
                    seen.add(key)
                    res.packages.append(
                        LockfilePackage(
                            name=current_name,
                            version=ver,
                            ecosystem=DependencyEcosystem.NPM,
                            source_path=source,
                            line=current_line,
                        )
                    )
                current_name = None
    return res


@dataclass(frozen=True, slots=True)
class ReconciledDependency:
    name: str
    ecosystem: str
    relationship: str  # "direct" | "transitive"
    scope: str
    declared_spec: str | None
    locked_version: str | None
    manifest_path: str | None
    lockfile_path: str | None
    status: str  # "locked" | "declared_only" | "transitive" | "conflict"


def reconcile_manifest_and_lockfiles(
    declared: list[DependencyDecl], locked: list[LockfilePackage]
) -> list[ReconciledDependency]:
    """Reconcile declared manifest dependencies with resolved lockfile packages.

    Detects direct vs transitive packages and flags exact-pin conflicts (e.g. ``==1.0``
    vs locked ``2.0``) without inventing versions or hitting any network.
    """
    lock_map: dict[tuple[str, str], list[LockfilePackage]] = {}
    for pkg in locked:
        norm = (
            pkg.name.lower().replace("_", "-")
            if pkg.ecosystem is DependencyEcosystem.PYTHON
            else pkg.name.lower()
        )
        lock_map.setdefault((pkg.ecosystem.value, norm), []).append(pkg)

    out: list[ReconciledDependency] = []
    matched_keys: set[tuple[str, str]] = set()
    for decl in declared:
        key = (decl.ecosystem.value, decl.normalized_name)
        pkgs = lock_map.get(key, [])
        if not pkgs:
            out.append(
                ReconciledDependency(
                    name=decl.name,
                    ecosystem=decl.ecosystem.value,
                    relationship="direct",
                    scope=decl.scope.value,
                    declared_spec=decl.version_spec,
                    locked_version=None,
                    manifest_path=decl.source_path,
                    lockfile_path=None,
                    status="declared_only",
                )
            )
            continue
        matched_keys.add(key)
        first = pkgs[0]
        status = "locked"
        spec = (decl.version_spec or "").strip()
        if spec.startswith("==") and spec[2:].strip() != first.version:
            status = "conflict"
        out.append(
            ReconciledDependency(
                name=decl.name,
                ecosystem=decl.ecosystem.value,
                relationship="direct",
                scope=decl.scope.value,
                declared_spec=decl.version_spec,
                locked_version=first.version,
                manifest_path=decl.source_path,
                lockfile_path=first.source_path,
                status=status,
            )
        )

    for key, pkgs in sorted(lock_map.items()):
        if key in matched_keys:
            continue
        first = pkgs[0]
        out.append(
            ReconciledDependency(
                name=first.name,
                ecosystem=first.ecosystem.value,
                relationship="transitive",
                scope=first.scope.value,
                declared_spec=None,
                locked_version=first.version,
                manifest_path=None,
                lockfile_path=first.source_path,
                status="transitive",
            )
        )
    return out


def to_dependency_decls(packages: list[LockfilePackage]) -> list[DependencyDecl]:
    """Convert resolved lockfile packages into ``DependencyDecl`` records."""
    return [
        DependencyDecl(
            name=p.name,
            normalized_name=p.name.lower().replace("_", "-")
            if p.ecosystem is DependencyEcosystem.PYTHON
            else p.name.lower(),
            ecosystem=p.ecosystem,
            version_spec=f"=={p.version}",
            scope=p.scope,
            source_path=p.source_path,
            line=p.line,
        )
        for p in packages
    ]
