"""Versioned JSON (de)serialization of scan results and graph documents."""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from neuroverse._version import SCHEMA_VERSION, __version__
from neuroverse.errors import SchemaVersionError, SerializationError
from neuroverse.models.graph import GeneratorInfo, GraphDocument
from neuroverse.models.result import ScanResult

_VERSION = re.compile(r"^(\d+)\.(\d+)$")


def check_schema_version(version: str) -> None:
    """Accept the same major version with a minor version no newer than ours."""
    match = _VERSION.match(version)
    if not match:
        raise SchemaVersionError(f"Malformed schema_version: {version!r}")
    major, minor = int(match.group(1)), int(match.group(2))
    ours_major, ours_minor = (int(p) for p in SCHEMA_VERSION.split("."))
    if major != ours_major:
        raise SchemaVersionError(
            f"Unsupported schema major version {major} (this release reads {ours_major}.x)."
        )
    if minor > ours_minor:
        raise SchemaVersionError(
            f"Document schema {version} is newer than supported {SCHEMA_VERSION}; "
            "upgrade NEUROVERSE to read it."
        )


def generator_info() -> GeneratorInfo:
    return GeneratorInfo(name="neuroverse", version=__version__)


def dump_scan_result(result: ScanResult) -> str:
    return result.model_dump_json(indent=2) + "\n"


def build_graph_document(result: ScanResult) -> GraphDocument:
    """Create the standalone graph export from a scan result."""
    return GraphDocument(
        schema_version=result.schema_version,
        generator=result.generator,
        repository_name=result.repository.name,
        scanned_at=result.scanned_at,
        graph=result.graph,
    )


def dump_graph_document(document: GraphDocument) -> str:
    return document.model_dump_json(indent=2) + "\n"


def _parse_json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise SerializationError(f"Invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise SerializationError("JSON document root must be an object.")
    return data


def _check_version_field(data: dict[str, Any]) -> None:
    version = data.get("schema_version")
    if not isinstance(version, str):
        raise SerializationError("Missing or invalid 'schema_version'.")
    check_schema_version(version)


def load_scan_result(text: str) -> ScanResult:
    data = _parse_json(text)
    _check_version_field(data)
    try:
        return ScanResult.model_validate(data)
    except ValidationError as exc:
        raise SerializationError(f"Scan result failed validation: {exc}") from exc


def load_graph_document(text: str) -> GraphDocument:
    data = _parse_json(text)
    _check_version_field(data)
    try:
        return GraphDocument.model_validate(data)
    except ValidationError as exc:
        raise SerializationError(f"Graph document failed validation: {exc}") from exc


def load_document(path: Path) -> ScanResult | GraphDocument:
    """Load a scan result or graph document, detected from its top-level keys."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise SerializationError(f"Cannot read {path}: {exc}") from exc
    data = _parse_json(text)
    return load_scan_result(text) if "files" in data else load_graph_document(text)


def write_text_atomic(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` via an exclusive temporary file and atomic rename."""
    tmp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except OSError as exc:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink(missing_ok=True)
        raise SerializationError(f"Cannot write {path}: {exc}") from exc
