"""Framework detection from declared dependencies and Python imports (evidence-based)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from neuroverse.models.code import ImportResolution, ModuleInfo
from neuroverse.models.common import Confidence, Evidence, EvidenceKind
from neuroverse.models.dependencies import DependencyDecl, DependencyEcosystem
from neuroverse.models.result import FrameworkDetection

ANALYZER_NAME = "framework-detector"
MAX_EVIDENCE = 10


@dataclass(frozen=True, slots=True)
class _Rule:
    name: str
    slug: str
    language: str
    category: str
    ecosystem: DependencyEcosystem
    packages: tuple[str, ...]  # normalized declared names
    import_names: tuple[str, ...] = ()  # Python import top-levels


_PY, _NPM = DependencyEcosystem.PYTHON, DependencyEcosystem.NPM

RULES: tuple[_Rule, ...] = (
    _Rule("Flask", "flask", "python", "web-backend", _PY, ("flask",), ("flask",)),
    _Rule("FastAPI", "fastapi", "python", "web-backend", _PY, ("fastapi",), ("fastapi",)),
    _Rule("Django", "django", "python", "web-backend", _PY, ("django",), ("django",)),
    _Rule("SQLAlchemy", "sqlalchemy", "python", "database", _PY, ("sqlalchemy",), ("sqlalchemy",)),
    _Rule("pytest", "pytest", "python", "testing", _PY, ("pytest",), ("pytest",)),
    _Rule("Playwright (Python)", "playwright", "python", "testing", _PY,
          ("playwright",), ("playwright",)),
    _Rule("React", "react", "javascript", "web-frontend", _NPM, ("react",)),
    _Rule("Next.js", "nextjs", "javascript", "web-frontend", _NPM, ("next",)),
    _Rule("Vue", "vue", "javascript", "web-frontend", _NPM, ("vue",)),
    _Rule("Svelte", "svelte", "javascript", "web-frontend", _NPM, ("svelte",)),
    _Rule("Angular", "angular", "javascript", "web-frontend", _NPM, ("@angular/core",)),
    _Rule("Express", "express", "javascript", "web-backend", _NPM, ("express",)),
    _Rule("Vite", "vite", "javascript", "build", _NPM, ("vite",)),
    _Rule("Jest", "jest", "javascript", "testing", _NPM, ("jest",)),
    _Rule("Vitest", "vitest", "javascript", "testing", _NPM, ("vitest",)),
    _Rule("Playwright (JS)", "playwright", "javascript", "testing", _NPM,
          ("@playwright/test", "playwright")),
)  # fmt: skip


def detect_frameworks(
    dependencies: Sequence[DependencyDecl], modules: Sequence[ModuleInfo]
) -> list[FrameworkDetection]:
    """Detect frameworks. A framework is reported only when at least one evidence exists."""
    detections: list[FrameworkDetection] = []
    for rule in RULES:
        evidence: list[Evidence] = []
        for decl in dependencies:
            if decl.ecosystem is rule.ecosystem and decl.normalized_name in rule.packages:
                evidence.append(
                    Evidence(
                        analyzer=ANALYZER_NAME,
                        kind=EvidenceKind.MANIFEST,
                        path=decl.source_path,
                        line=decl.line,
                        detail=f"Declares dependency '{decl.name}' ({decl.scope.value}).",
                        confidence=Confidence.HIGH,
                    )
                )
        if rule.import_names:
            for module in modules:
                for imp in module.imports:
                    if (
                        imp.resolution is ImportResolution.EXTERNAL
                        and imp.top_level in rule.import_names
                    ):
                        evidence.append(
                            Evidence(
                                analyzer=ANALYZER_NAME,
                                kind=EvidenceKind.AST,
                                path=module.path,
                                line=imp.line,
                                detail=f"Imports '{imp.top_level}'.",
                                confidence=Confidence.HIGH,
                            )
                        )
        if not evidence:
            continue
        evidence.sort(key=lambda e: (e.kind.value, e.path or "", e.line or 0))
        detections.append(
            FrameworkDetection(
                name=rule.name,
                slug=rule.slug,
                language=rule.language,
                category=rule.category,
                confidence=Confidence.HIGH,
                evidence=evidence[:MAX_EVIDENCE],
                evidence_count=len(evidence),
            )
        )
    detections.sort(key=lambda d: (d.language, d.slug))
    return detections
