# Release Engineering & Distribution Guide

NEUROVERSE supports three clearly separated distribution paths. Keep them independent so core CLI users never pull unnecessary web/desktop dependencies. See [DISTRIBUTION.md](file:///D:/Coding/NEUROVERSE/docs/DISTRIBUTION.md) and [DESKTOP_INSTALLATION.md](file:///D:/Coding/NEUROVERSE/docs/DESKTOP_INSTALLATION.md) for details.

## Distribution Paths

| Path | Target Audience | Requirements | Command / Entrypoint |
|---|---|---|---|
| **A. Core Python Library & CLI** (`neuroverse`) | CI pipelines, offline scripts, static analyzers | Python >= 3.11 | `pip install dist/*.whl` -> `neuroverse scan` |
| **B. Self-Contained Web Dashboard** (`neuroverse[server]`) | Local interactive 3D architecture exploration | Python >= 3.11 (Node needed only at build time) | `pip install "dist/*.whl[server]"` -> `neuroverse launch .` |
| **C. Windows Desktop Application** (`desktop/`) | Native desktop window wrapper | Python >= 3.11 + `neuroverse[server]`, WebView2 | Install `NEUROVERSE_0.2.0_x64-setup.exe` |

## Pre-Release Build & Verification Checklist

1. **Ensure Clean Git State**: `git status` shows no unintended artifacts (`dist/`, `build/`, `src/neuroverse/_static/`, `.neuroverse/`, temporary files).
2. **Version Bump**: Verify `src/neuroverse/_version.py`, `frontend/package.json`, `desktop/package.json`, `desktop/src-tauri/Cargo.toml`, and `desktop/src-tauri/tauri.conf.json` match the target release version, and update `CHANGELOG.md`.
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
4. **Sync Frontend Assets & Build Python Distributions (`dist/`)**:
   ```powershell
   python scripts/sync_static.py
   python -m build
   ```
5. **Verify Clean Virtual Environment Install (Outside Workspace)**:
   - Install `dist/neuroverse-<ver>-py3-none-any.whl` in a fresh venv without `[server]` and confirm `neuroverse scan` works without importing `fastapi` or `watchdog`.
   - Install `dist/neuroverse-<ver>-py3-none-any.whl[server]` in a second venv outside the repository and confirm `_resolve_static_dir()` finds `site-packages/neuroverse/_static/index.html` and `neuroverse launch` serves the full 3D dashboard.
6. **Build Windows Desktop Installer** (on Windows host with Rust + MSVC Build Tools + WebView2, or via GitHub Actions `windows-desktop` job):
   ```powershell
   cd desktop
   npm install
   npx tauri build
   ```
   Output: `desktop/src-tauri/target/release/bundle/nsis/NEUROVERSE_<ver>_x64-setup.exe`
7. **Confirm Remote CI**: Verify all GitHub Actions jobs in `.github/workflows/ci.yml` pass (`Python (3.11/3.12/3.13)`, `Frontend Build`, `Python Distribution`, and `Windows Desktop (Tauri)`).
8. **Publish (Manual / Authorized Only)**: Never publish wheels to PyPI or create public GitHub Releases automatically without explicit release authorization.
