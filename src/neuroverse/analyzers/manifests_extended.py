"""Offline, read-only manifest parsers for Go, Rust, Maven, PHP, Ruby, C#, and Swift.

No network access or external package managers are invoked. Malformed manifests return
empty lists plus structured warnings rather than raising unhandled exceptions.
"""

from __future__ import annotations

import json
import re
import tomllib
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem, DependencyScope
from neuroverse.models.files import ScanWarning


@dataclass(slots=True)
class ExtendedManifestResult:
    declarations: list[DependencyDecl] = field(default_factory=list)
    warnings: list[ScanWarning] = field(default_factory=list)
    psr4_mappings: dict[str, str] = field(default_factory=dict)


def parse_go_mod(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``require`` entries from a ``go.mod`` file."""
    res = ExtendedManifestResult()
    in_block = False
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("//", 1)[0].strip()
        if not line:
            continue
        if line.startswith("require ("):
            in_block = True
            continue
        if in_block and line == ")":
            in_block = False
            continue
        if line.startswith("require ") or in_block:
            entry = line.removeprefix("require ").strip()
            parts = entry.split()
            if len(parts) >= 2:
                mod, ver = parts[0], parts[1]
                res.declarations.append(
                    DependencyDecl(
                        name=mod,
                        normalized_name=mod.lower(),
                        ecosystem=DependencyEcosystem.GO,
                        version_spec=ver,
                        scope=DependencyScope.RUNTIME,
                        source_path=source,
                        line=idx,
                    )
                )
    return res


def parse_cargo_toml(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``[dependencies]`` and ``[dev-dependencies]`` from ``Cargo.toml``."""
    res = ExtendedManifestResult()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-manifest",
                message=f"Could not parse Cargo.toml: {exc}",
                path=source,
            )
        )
        return res

    for section, scope in (
        ("dependencies", DependencyScope.RUNTIME),
        ("dev-dependencies", DependencyScope.DEV),
        ("build-dependencies", DependencyScope.BUILD),
    ):
        table = data.get(section)
        if not isinstance(table, dict):
            continue
        for name, spec in table.items():
            ver = (
                spec
                if isinstance(spec, str)
                else spec.get("version")
                if isinstance(spec, dict)
                else None
            )
            res.declarations.append(
                DependencyDecl(
                    name=str(name),
                    normalized_name=str(name).lower(),
                    ecosystem=DependencyEcosystem.RUST,
                    version_spec=str(ver) if ver is not None else None,
                    scope=scope,
                    source_path=source,
                    group=section,
                )
            )
    return res


def parse_pom_xml(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``<dependency>`` elements from a Maven ``pom.xml`` file."""
    res = ExtendedManifestResult()
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-manifest",
                message=f"Could not parse pom.xml: {exc}",
                path=source,
            )
        )
        return res

    for elem in root.iter():
        if not elem.tag.endswith("dependency"):
            continue
        group_id = ""
        artifact_id = ""
        version: str | None = None
        scope_val = ""
        for child in elem:
            tag = child.tag.rsplit("}", 1)[-1]
            val = (child.text or "").strip()
            if tag == "groupId":
                group_id = val
            elif tag == "artifactId":
                artifact_id = val
            elif tag == "version":
                version = val or None
            elif tag == "scope":
                scope_val = val.lower()
        if not artifact_id:
            continue
        coord = f"{group_id}:{artifact_id}" if group_id else artifact_id
        scope = DependencyScope.DEV if scope_val == "test" else DependencyScope.RUNTIME
        res.declarations.append(
            DependencyDecl(
                name=coord,
                normalized_name=coord.lower(),
                ecosystem=DependencyEcosystem.JVM,
                version_spec=version,
                scope=scope,
                source_path=source,
            )
        )
    return res


def parse_composer_json(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``require``, ``require-dev``, and PSR-4 mappings from ``composer.json``."""
    res = ExtendedManifestResult()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-manifest",
                message=f"Could not parse composer.json: {exc}",
                path=source,
            )
        )
        return res
    if not isinstance(data, dict):
        return res

    for section, scope in (
        ("require", DependencyScope.RUNTIME),
        ("require-dev", DependencyScope.DEV),
    ):
        table = data.get(section)
        if not isinstance(table, dict):
            continue
        for name, ver in table.items():
            res.declarations.append(
                DependencyDecl(
                    name=str(name),
                    normalized_name=str(name).lower(),
                    ecosystem=DependencyEcosystem.PHP,
                    version_spec=str(ver) if ver is not None else None,
                    scope=scope,
                    source_path=source,
                    group=section,
                )
            )
    autoload = data.get("autoload")
    if isinstance(autoload, dict) and isinstance(autoload.get("psr-4"), dict):
        for ns, path in autoload["psr-4"].items():
            if isinstance(path, str):
                res.psr4_mappings[str(ns)] = path
    return res


_GEM_RE = re.compile(r"""^\s*gem\s+['"]([^'"]+)['"](?:\s*,\s*['"]([^'"]+)['"])?""")


def parse_gemfile(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``gem`` declarations from a Ruby ``Gemfile``."""
    res = ExtendedManifestResult()
    for idx, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.split("#", 1)[0].strip()
        m = _GEM_RE.match(line)
        if not m:
            continue
        name, ver = m.group(1), m.group(2)
        res.declarations.append(
            DependencyDecl(
                name=name,
                normalized_name=name.lower(),
                ecosystem=DependencyEcosystem.RUBY,
                version_spec=ver,
                scope=DependencyScope.RUNTIME,
                source_path=source,
                line=idx,
            )
        )
    return res


def parse_csproj(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``<PackageReference>`` entries from a C# ``.csproj`` file."""
    res = ExtendedManifestResult()
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        res.warnings.append(
            ScanWarning(
                code="malformed-manifest",
                message=f"Could not parse .csproj: {exc}",
                path=source,
            )
        )
        return res

    for elem in root.iter():
        if not elem.tag.endswith("PackageReference"):
            continue
        name = (elem.attrib.get("Include") or "").strip()
        ver = elem.attrib.get("Version")
        if not name:
            continue
        res.declarations.append(
            DependencyDecl(
                name=name,
                normalized_name=name.lower(),
                ecosystem=DependencyEcosystem.DOTNET,
                version_spec=ver.strip() if ver else None,
                scope=DependencyScope.RUNTIME,
                source_path=source,
            )
        )
    return res


_SWIFT_PKG_RE = re.compile(
    r"""\.package\s*\(\s*(?:name:\s*["'][^"']+["']\s*,\s*)?url:\s*["']([^"']+)["']"""
    r"""(?:\s*,\s*(?:from|exact|branch|revision):\s*["']([^"']+)["'])?"""
)


def parse_package_swift(text: str, source: str) -> ExtendedManifestResult:
    """Parse ``.package(url: ...)`` declarations from ``Package.swift``."""
    res = ExtendedManifestResult()
    for m in _SWIFT_PKG_RE.finditer(text):
        url, ver = m.group(1), m.group(2)
        name = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
        line = text.count("\n", 0, m.start()) + 1
        res.declarations.append(
            DependencyDecl(
                name=name,
                normalized_name=name.lower(),
                ecosystem=DependencyEcosystem.SWIFT,
                version_spec=ver,
                scope=DependencyScope.RUNTIME,
                source_path=source,
                line=line,
            )
        )
    return res
