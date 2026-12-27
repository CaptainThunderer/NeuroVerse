"""Dependency manifest discovery.

Supported: ``pyproject.toml`` (PEP 621, PEP 735, Poetry), ``requirements*.txt`` and
``package.json``. Other manifest types are recognized and reported as unsupported rather
than silently ignored. Declarations are only *recorded*; nothing is installed or executed.
"""

from __future__ import annotations

import importlib.metadata
import json
import logging
import re
import tomllib
from pathlib import Path, PurePosixPath
from typing import Any, ClassVar

from neuroverse.analyzers.base import Analyzer, AnalyzerContext, AnalyzerResult
from neuroverse.analyzers.manifests_extended import (
    parse_cargo_toml,
    parse_composer_json,
    parse_csproj,
    parse_gemfile,
    parse_go_mod,
    parse_package_swift,
    parse_pom_xml,
)
from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem, DependencyScope
from neuroverse.models.files import FileInfo, FileRole, ScanWarning
from neuroverse.names import normalize_python_name
from neuroverse.redaction import redact_secrets
from neuroverse.scanner.paths import read_bytes_safe

logger = logging.getLogger(__name__)

_REQ = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)\s*"
    r"(?:\[[^\]]*\])?\s*(?P<rest>.*)$"
)
_EGG = re.compile(r"#egg=(?P<name>[A-Za-z0-9._-]+)")
_COMMENT = re.compile(r"(^|\s)#.*$")
_DEV_HINT = re.compile(r"dev|test|lint|doc|ci", re.IGNORECASE)
_UNSUPPORTED = frozenset(
    {"setup.py", "setup.cfg", "pipfile", "build.gradle", "build.gradle.kts"}
)  # fmt: skip


def parse_requirement(text: str) -> tuple[str, str | None] | None:
    """Parse a PEP 508-style requirement into ``(name, redacted_spec)``; ``None`` if invalid."""
    text = text.strip()
    egg = _EGG.search(text)
    if egg:
        return egg.group("name"), redact_secrets("@ " + text.split("#egg=", 1)[0].strip())
    text = text.split(";", 1)[0].strip()
    match = _REQ.match(text)
    if not match:
        return None
    rest = match.group("rest").strip()
    if rest and rest[0] not in "<>=!~@(":
        return None
    if rest.startswith("(") and rest.endswith(")"):
        rest = rest[1:-1].strip()
    return match.group("name"), (redact_secrets(rest) if rest else None)


def _decl(
    name: str,
    spec: str | None,
    ecosystem: DependencyEcosystem,
    scope: DependencyScope,
    source: str,
    *,
    group: str | None = None,
    line: int | None = None,
) -> DependencyDecl:
    normalized = (
        normalize_python_name(name) if ecosystem is DependencyEcosystem.PYTHON else name.lower()
    )
    return DependencyDecl(
        name=name,
        normalized_name=normalized,
        ecosystem=ecosystem,
        version_spec=spec,
        scope=scope,
        group=group,
        source_path=source,
        line=line,
    )


def parse_requirements_txt(
    text: str, source: str, warnings: list[ScanWarning]
) -> list[DependencyDecl]:
    scope = (
        DependencyScope.DEV
        if _DEV_HINT.search(PurePosixPath(source).stem + PurePosixPath(source).parent.name)
        else DependencyScope.RUNTIME
    )
    decls: list[DependencyDecl] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        start = index + 1
        line = lines[index]
        index += 1
        while line.rstrip().endswith("\\") and index < len(lines):
            line = line.rstrip()[:-1] + " " + lines[index]
            index += 1
        line = _COMMENT.sub("", line).strip()
        if not line or line.startswith("-"):
            continue  # blank, comment or pip option (-r, -e, --index-url, ...)
        line = re.split(r"\s+--", line, maxsplit=1)[0]
        line = re.sub(r"\s+", " ", line)
        parsed = parse_requirement(line)
        if parsed is None:
            warnings.append(
                ScanWarning(
                    code="unparsed-requirement",
                    message=f"Line {start} is not a recognizable requirement; skipped.",
                    path=source,
                )
            )
            continue
        name, spec = parsed
        decls.append(_decl(name, spec, DependencyEcosystem.PYTHON, scope, source, line=start))
    return decls


def _py_list(
    items: Any, scope: DependencyScope, source: str, group: str | None = None
) -> list[DependencyDecl]:
    decls: list[DependencyDecl] = []
    if not isinstance(items, list):
        return decls
    for item in items:
        if not isinstance(item, str):
            continue  # e.g. {include-group = "..."} in PEP 735
        parsed = parse_requirement(item)
        if parsed:
            decls.append(
                _decl(parsed[0], parsed[1], DependencyEcosystem.PYTHON, scope, source, group=group)
            )
    return decls


def _poetry_table(
    table: Any, scope: DependencyScope, source: str, group: str | None = None
) -> list[DependencyDecl]:
    decls: list[DependencyDecl] = []
    if not isinstance(table, dict):
        return decls
    for name, value in table.items():
        if name.lower() == "python":
            continue
        raw_spec = value.get("version") if isinstance(value, dict) else value
        spec = raw_spec if isinstance(raw_spec, str) else None
        decls.append(
            _decl(name, redact_secrets(spec) if spec else None, DependencyEcosystem.PYTHON,
                  scope, source, group=group)
        )  # fmt: skip
    return decls


def parse_pyproject(text: str, source: str) -> list[DependencyDecl]:
    data = tomllib.loads(text)
    decls: list[DependencyDecl] = []
    project = data.get("project", {})
    if isinstance(project, dict):
        decls += _py_list(project.get("dependencies"), DependencyScope.RUNTIME, source)
        extras = project.get("optional-dependencies", {})
        if isinstance(extras, dict):
            for extra, items in extras.items():
                decls += _py_list(items, DependencyScope.OPTIONAL, source, group=str(extra))
    groups = data.get("dependency-groups", {})
    if isinstance(groups, dict):
        for group, items in groups.items():
            decls += _py_list(items, DependencyScope.DEV, source, group=str(group))
    build = data.get("build-system", {})
    if isinstance(build, dict):
        decls += _py_list(build.get("requires"), DependencyScope.BUILD, source)
    tool = data.get("tool", {})
    poetry = tool.get("poetry", {}) if isinstance(tool, dict) else {}
    if isinstance(poetry, dict):
        decls += _poetry_table(poetry.get("dependencies"), DependencyScope.RUNTIME, source)
        decls += _poetry_table(poetry.get("dev-dependencies"), DependencyScope.DEV, source)
        poetry_groups = poetry.get("group", {})
        if isinstance(poetry_groups, dict):
            for group, body in poetry_groups.items():
                if isinstance(body, dict):
                    decls += _poetry_table(
                        body.get("dependencies"), DependencyScope.DEV, source, group=str(group)
                    )
    return decls


_NPM_SECTIONS = (
    ("dependencies", DependencyScope.RUNTIME),
    ("devDependencies", DependencyScope.DEV),
    ("peerDependencies", DependencyScope.PEER),
    ("optionalDependencies", DependencyScope.OPTIONAL),
)


def parse_package_json(text: str, source: str) -> list[DependencyDecl]:
    data = json.loads(text)
    decls: list[DependencyDecl] = []
    if not isinstance(data, dict):
        raise ValueError("package.json root is not an object")
    for key, scope in _NPM_SECTIONS:
        section = data.get(key)
        if not isinstance(section, dict):
            continue
        for name, spec in section.items():
            if not isinstance(name, str) or not name:
                continue
            spec_text = redact_secrets(spec) if isinstance(spec, str) else None
            decls.append(_decl(name, spec_text, DependencyEcosystem.NPM, scope, source))
    return decls


class ManifestAnalyzer(Analyzer):
    """Extracts declared dependencies from supported manifests."""

    name: ClassVar[str] = "manifests"
    description: ClassVar[str] = (
        "Parses dependency manifests (pyproject.toml, requirements, package.json)."
    )
    capabilities: ClassVar[tuple[str, ...]] = ("manifests", "dependencies")
    order: ClassVar[int] = 10

    def analyze(self, context: AnalyzerContext) -> AnalyzerResult:
        result = AnalyzerResult()
        for file in context.files:
            if file.role is not FileRole.MANIFEST or file.skipped_reason is not None:
                continue
            self._analyze_file(context, file, result)
        result.dependencies.sort(
            key=lambda d: (d.source_path, d.ecosystem.value, d.scope.value, d.group or "", d.name)
        )
        return result

    def _analyze_file(
        self, context: AnalyzerContext, file: FileInfo, result: AnalyzerResult
    ) -> None:
        name = PurePosixPath(file.path).name.lower()
        if name in _UNSUPPORTED:
            result.warnings.append(
                ScanWarning(
                    code="unsupported-manifest",
                    message=f"{PurePosixPath(file.path).name} is not supported yet; "
                    "its dependencies were not extracted.",
                    path=file.path,
                )
            )
            return
        try:
            raw = read_bytes_safe(context.root / file.path, context.config.max_file_size_bytes)
            text = raw.decode("utf-8-sig", errors="replace")
            if name == "pyproject.toml":
                result.dependencies.extend(parse_pyproject(text, file.path))
            elif name == "package.json":
                result.dependencies.extend(parse_package_json(text, file.path))
            elif name == "go.mod":
                ext = parse_go_mod(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name == "cargo.toml":
                ext = parse_cargo_toml(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name == "pom.xml":
                ext = parse_pom_xml(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name == "composer.json":
                ext = parse_composer_json(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name == "gemfile":
                ext = parse_gemfile(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name.endswith(".csproj"):
                ext = parse_csproj(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            elif name == "package.swift":
                ext = parse_package_swift(text, file.path)
                result.dependencies.extend(ext.declarations)
                result.warnings.extend(ext.warnings)
            else:
                result.dependencies.extend(parse_requirements_txt(text, file.path, result.warnings))
        except (OSError, ValueError) as exc:  # tomllib/json errors are ValueError subclasses
            logger.debug("manifest parse failure in %s: %s", file.path, exc)
            result.warnings.append(
                ScanWarning(
                    code="manifest-parse-error",
                    message=redact_secrets(f"{type(exc).__name__}: {exc}"),
                    path=file.path,
                )
            )
        else:
            _annotate_installed(result.dependencies, context.root)


def _annotate_installed(deps: list[DependencyDecl], root: Path) -> None:
    """Best-effort read-only check of whether declared dependencies are installed."""
    for i, dep in enumerate(deps):
        if dep.installed is not None:
            continue
        if dep.ecosystem is DependencyEcosystem.PYTHON:
            try:
                ver = importlib.metadata.version(dep.normalized_name)
                deps[i] = dep.model_copy(update={"installed": True, "installed_version": ver})
            except importlib.metadata.PackageNotFoundError:
                deps[i] = dep.model_copy(update={"installed": False})
        elif dep.ecosystem is DependencyEcosystem.NPM:
            manifest_dir = (root / dep.source_path).parent
            nm_dir = manifest_dir / "node_modules"
            if not nm_dir.is_dir() or nm_dir.is_symlink():
                continue
            pkg_json = nm_dir / dep.name / "package.json"
            if pkg_json.is_file() and not pkg_json.is_symlink():
                try:
                    data = json.loads(
                        read_bytes_safe(pkg_json, 65536).decode("utf-8", errors="replace")
                    )
                    ver_raw = data.get("version") if isinstance(data, dict) else None
                    deps[i] = dep.model_copy(
                        update={
                            "installed": True,
                            "installed_version": str(ver_raw) if isinstance(ver_raw, str) else None,
                        }
                    )
                except (OSError, ValueError):
                    pass
            else:
                deps[i] = dep.model_copy(update={"installed": False})
