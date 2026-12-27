"""Interface-aware symbol diffing and optional non-destructive Git change impact.

Ordinary repository scanning never requires Git. Git diff helpers only invoke read-only
``git diff`` commands when explicitly called by the user.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from neuroverse.models.code import SymbolInfo


class SymbolChangeKind(StrEnum):
    ADDED = "symbol_added"
    REMOVED = "symbol_removed"
    REQUIRED_PARAM_ADDED = "required_param_added"
    SIGNATURE_CHANGED = "signature_changed"
    INHERITANCE_CHANGED = "inheritance_changed"
    INTERNAL_IMPLEMENTATION = "internal_implementation"


@dataclass(frozen=True, slots=True)
class SymbolChange:
    name: str
    kind: SymbolChangeKind
    breaking_risk: str  # "high" | "medium" | "low"
    detail: str


def compare_symbols(before: SymbolInfo, after: SymbolInfo) -> SymbolChange:
    """Classify the interface-level difference between two versions of the same symbol."""
    if before.parameters != after.parameters:
        if len(after.parameters) > len(before.parameters):
            added = after.parameters[len(before.parameters) :]
            if all("=" not in p for p in added):
                return SymbolChange(
                    name=after.name,
                    kind=SymbolChangeKind.REQUIRED_PARAM_ADDED,
                    breaking_risk="high",
                    detail=f"Added parameter(s) {added} to {after.name}.",
                )
        return SymbolChange(
            name=after.name,
            kind=SymbolChangeKind.SIGNATURE_CHANGED,
            breaking_risk="medium",
            detail=(
                f"Signature parameters changed for {after.name}: "
                f"{before.parameters} -> {after.parameters}."
            ),
        )
    if before.bases != after.bases:
        return SymbolChange(
            name=after.name,
            kind=SymbolChangeKind.INHERITANCE_CHANGED,
            breaking_risk="medium",
            detail=f"Base types changed for {after.name}: {before.bases} -> {after.bases}.",
        )
    return SymbolChange(
        name=after.name,
        kind=SymbolChangeKind.INTERNAL_IMPLEMENTATION,
        breaking_risk="low",
        detail=f"Signature and bases unchanged for {after.name}; internal change only.",
    )


def diff_symbol_sets(
    before: dict[str, SymbolInfo], after: dict[str, SymbolInfo]
) -> list[SymbolChange]:
    """Compare two symbol dictionaries keyed by qualified symbol name."""
    changes: list[SymbolChange] = []
    for name in sorted(set(before) | set(after)):
        if name not in before:
            changes.append(
                SymbolChange(
                    name=name,
                    kind=SymbolChangeKind.ADDED,
                    breaking_risk="low",
                    detail=f"Added symbol {name}.",
                )
            )
        elif name not in after:
            changes.append(
                SymbolChange(
                    name=name,
                    kind=SymbolChangeKind.REMOVED,
                    breaking_risk="high",
                    detail=f"Removed symbol {name}; existing callers may depend on it.",
                )
            )
        else:
            chg = compare_symbols(before[name], after[name])
            changes.append(
                SymbolChange(
                    name=name,
                    kind=chg.kind,
                    breaking_risk=chg.breaking_risk,
                    detail=chg.detail,
                )
            )
    return changes


def get_git_changed_files(repo_root: Path, rev_range: str | None = None) -> list[str]:
    """Return repository-relative POSIX paths changed in the working tree or ``rev_range``.

    Runs only read-only ``git diff --name-only``. Never modifies the repository.
    """
    cmd = ["git", "diff", "--name-only"]
    if rev_range:
        if rev_range.startswith("-"):
            raise ValueError(f"Invalid Git revision range: {rev_range!r}")
        cmd.append(rev_range)
    cmd.append("--")
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    if proc.returncode != 0:
        return []
    return sorted(
        {line.strip().replace("\\", "/") for line in proc.stdout.splitlines() if line.strip()}
    )
