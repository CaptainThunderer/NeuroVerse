# Release Engineering & Distribution Guide

NEUROVERSE provides two cleanly separated installation profiles sharing the same offline-first, AI-free Python engine:

| Profile | Target Audience | Requirements | Install Command |
|---|---|---|---|
| **A. Core Library & CLI** (`neuroverse`) | Python scripts, CI pipelines, offline static analysis | Python >= 3.11 | `pip install neuroverse` -> `neuroverse scan .` |
| **B. Browser Visualization** (`neuroverse[viz]`) | Local interactive 3D architecture UI (`127.0.0.1`) | Python >= 3.11 (prebuilt UI bundled in wheel) | `pip install "neuroverse[viz]"` -> `neuroverse visualize .` |

## Pre-Release Build & Verification Checklist

1. **Ensure Clean Git State**: `git status` shows no unintended artifacts (`dist/`, `build/`, `src/neuroverse/_static/`, `.neuroverse/`, temporary files).
2. **Version Consistency**: Verify `src/neuroverse/_version.py` and `frontend/package.json` match the target release version, and update `CHANGELOG.md`.
3. **Run Full Backend & Frontend Verification**:
   ```powershell
   ruff check .
   ruff format --check src
   mypy
   pytest -q
   cd frontend
   npm ci
   npm run build
   cd ..
   ```
4. **Sync Bundled Dashboard Assets & Build Distributions (`dist/`)**:
   ```powershell
   python scripts/sync_static.py
   python -m build
   ```
5. **Verify Clean Virtual Environment Installs (Outside Workspace)**:
   - Install `dist/neuroverse-<ver>-py3-none-any.whl` in a fresh venv without `[viz]`, verify `from neuroverse import Project; Project(...).scan()` works without importing `fastapi` or `watchdog`.
   - Install `dist/neuroverse-<ver>-py3-none-any.whl[viz]` in a second venv outside the repository, verify `resolve_static_dir()` finds `site-packages/neuroverse/_static/index.html`, and verify `neuroverse visualize` serves the complete 3D UI cleanly.
6. **Confirm Remote CI**: Verify all GitHub Actions jobs in `.github/workflows/ci.yml` pass (`Python 3.11/3.12/3.13`, `Frontend Build`, and `Python Distribution`).
7. **Publish (Manual / Authorized Only)**: Never publish wheels to PyPI (`twine upload dist/*`) or create public releases without explicit authorization.
