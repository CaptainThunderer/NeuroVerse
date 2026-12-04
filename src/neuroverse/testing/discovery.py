"""Read-only static discovery of test suites and test categories."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import PurePosixPath

from neuroverse.models.code import ModuleInfo, SymbolKind
from neuroverse.models.dependencies import DependencyDecl
from neuroverse.models.files import FileInfo, FileRole
from neuroverse.models.testing import DiscoveredTestSuite, TestCategory, TestFramework

_API_INDICATORS = frozenset({"httpx", "requests", "aiohttp", "fastapi", "starlette", "flask"})
_E2E_INDICATORS = frozenset({"playwright", "selenium", "cypress"})


def _categorize_python_test(path: str, mod: ModuleInfo | None) -> TestCategory:
    lower = path.lower()
    if "e2e" in lower or "playwright" in lower:
        return TestCategory.E2E
    if "integration" in lower:
        return TestCategory.INTEGRATION
    if "api" in lower:
        return TestCategory.API
    if mod is not None:
        imported_tops = {imp.top_level for imp in mod.imports if imp.top_level}
        imported_names = {imp.module for imp in mod.imports}
        if imported_tops & _E2E_INDICATORS:
            return TestCategory.E2E
        if (imported_tops & _API_INDICATORS) or any(
            "testclient" in n.lower() for n in imported_names
        ):
            return TestCategory.API
    return TestCategory.UNIT


def _estimate_python_tests(mod: ModuleInfo | None) -> int:
    if mod is None:
        return 0
    return sum(
        1
        for sym in mod.symbols
        if sym.kind in (SymbolKind.FUNCTION, SymbolKind.METHOD) and sym.name.startswith("test_")
    )


def discover_tests(
    files: Sequence[FileInfo],
    modules: Sequence[ModuleInfo],
    dependencies: Sequence[DependencyDecl] = (),
) -> list[DiscoveredTestSuite]:
    """Discover test suites from scanned files and modules without executing code."""
    mod_by_path = {m.path: m for m in modules}
    dep_names = {d.normalized_name for d in dependencies}
    has_playwright = "playwright" in dep_names or "@playwright/test" in dep_names
    has_vitest = "vitest" in dep_names
    has_jest = "jest" in dep_names

    suites: list[DiscoveredTestSuite] = []
    for f in files:
        name = PurePosixPath(f.path).name.lower()
        lower_path = f.path.lower()

        is_py_test = f.language == "python" and (
            name.startswith("test_")
            or name.endswith("_test.py")
            or (f.role is FileRole.TEST and name != "__init__.py" and name != "conftest.py")
        )
        if is_py_test:
            mod = mod_by_path.get(f.path)
            framework = TestFramework.PYTEST
            if (
                mod is not None
                and any(imp.top_level == "unittest" for imp in mod.imports)
                and not any(imp.top_level == "pytest" for imp in mod.imports)
            ):
                framework = TestFramework.UNITTEST
            suites.append(
                DiscoveredTestSuite(
                    framework=framework,
                    category=_categorize_python_test(f.path, mod),
                    path=f.path,
                    node_id=f"file:{f.path}",
                    test_count_estimate=_estimate_python_tests(mod),
                )
            )
            continue

        is_js_test = f.language in ("javascript", "typescript") and (
            ".test." in name or ".spec." in name or f.role is FileRole.TEST
        )
        if is_js_test and not name.startswith("playwright.config"):
            if ".spec." in name or "e2e" in lower_path or has_playwright:
                fw = (
                    TestFramework.PLAYWRIGHT
                    if has_playwright or ".spec." in name
                    else TestFramework.VITEST
                )
                cat = TestCategory.E2E if fw is TestFramework.PLAYWRIGHT else TestCategory.UNIT
            elif has_vitest:
                fw = TestFramework.VITEST
                cat = TestCategory.UNIT
            elif has_jest:
                fw = TestFramework.JEST
                cat = TestCategory.UNIT
            else:
                fw = TestFramework.UNKNOWN
                cat = TestCategory.UNIT
            suites.append(
                DiscoveredTestSuite(
                    framework=fw,
                    category=cat,
                    path=f.path,
                    node_id=f"file:{f.path}",
                    test_count_estimate=0,
                )
            )

    suites.sort(key=lambda s: s.path)
    return suites
