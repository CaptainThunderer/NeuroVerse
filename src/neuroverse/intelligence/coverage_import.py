"""Optional offline coverage-report importer (coverage.py JSON & LCOV).

Never executes repository code. Preserves provenance and explicitly treats uncovered lines
as *not executed during that capture*, never as proof of permanent unreachability.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True, slots=True)
class CoverageSnapshot:
    source_path: str
    format: str  # "coverage_py_json" | "lcov"
    imported_at: str
    covered_lines: dict[str, set[int]] = field(default_factory=dict)
    uncovered_lines: dict[str, set[int]] = field(default_factory=dict)
    note: str = (
        "Uncovered lines reflect a single test run only and do not prove permanent unreachability."
    )


def import_coverage_py_json(path: Path) -> CoverageSnapshot:
    """Import a ``coverage.py`` JSON report (``coverage json`` output)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    covered: dict[str, set[int]] = {}
    uncovered: dict[str, set[int]] = {}
    files = data.get("files", {})
    if isinstance(files, dict):
        for rel, entry in files.items():
            if not isinstance(entry, dict):
                continue
            norm = str(rel).replace("\\", "/")
            exec_lines = {int(n) for n in entry.get("executed_lines", []) if isinstance(n, int)}
            miss_lines = {int(n) for n in entry.get("missing_lines", []) if isinstance(n, int)}
            covered[norm] = exec_lines
            uncovered[norm] = miss_lines
    return CoverageSnapshot(
        source_path=str(path).replace("\\", "/"),
        format="coverage_py_json",
        imported_at=datetime.now(UTC).isoformat(),
        covered_lines=covered,
        uncovered_lines=uncovered,
    )


def import_lcov(path: Path) -> CoverageSnapshot:
    """Import an LCOV ``lcov.info`` trace file."""
    covered: dict[str, set[int]] = {}
    uncovered: dict[str, set[int]] = {}
    current_file: str | None = None
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if line.startswith("SF:"):
            current_file = line[3:].replace("\\", "/")
            covered.setdefault(current_file, set())
            uncovered.setdefault(current_file, set())
        elif line.startswith("DA:") and current_file is not None:
            parts = line[3:].split(",")
            if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
                ln, hits = int(parts[0]), int(parts[1])
                if hits > 0:
                    covered[current_file].add(ln)
                else:
                    uncovered[current_file].add(ln)
        elif line == "end_of_record":
            current_file = None
    return CoverageSnapshot(
        source_path=str(path).replace("\\", "/"),
        format="lcov",
        imported_at=datetime.now(UTC).isoformat(),
        covered_lines=covered,
        uncovered_lines=uncovered,
    )
