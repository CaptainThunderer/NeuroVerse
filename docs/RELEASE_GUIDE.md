# Release Engineering & Distribution Guide

NEUROVERSE supports three clearly separated distribution paths. Keep them independent so core CLI users never pull unnecessary web/desktop dependencies.

## Distribution Paths

| Path | Target Audience | Requirements | Command / Entrypoint |
|---|---|---|---|
| **A. Python Library & CLI** (`neuroverse`) | CI pipelines, offline scripts, static analyzers | Python >= 3.11 | `pip install .` -> `neuroverse scan` |
| **B. Local Web Dashboard** (`neuroverse[server]` + `frontend/dist`) | Local architecture exploration UI | Python >= 3.11, Node.js 18+ | `pip install ".[server]"` + `npm run build` -> `neuroverse launch` |
| **C. Optional Windows Desktop Companion** (`desktop/`) | Standalone desktop window wrapper | Path B + Rust toolchain + WebView2 | `cd desktop && npx tauri build` |

## Pre-Release Verification Checklist

1. **Ensure Clean Git State**: `git status` shows no unintended artifacts (`dist/`, `build/`, `.neuroverse/`, temporary files).
2. **Version Bump**: Verify `src/neuroverse/_version.py`, `frontend/package.json`, `desktop/package.json`, `desktop/src-tauri/Cargo.toml`, and `desktop/src-tauri/tauri.conf.json` match the target release version, and update `CHANGELOG.md`.
3. **Run Full Backend & Frontend Verification**:
   ```powershell
   ruff check .
   ruff format --check src
   mypy
   pytest -q
   cd frontend
   npm run build
   cd ..
   ```
4. **Build Distributions (`dist/`)**:
   ```powershell
   python -m build
   ```
5. **Verify Clean Virtual Environment Install**:
   - Install `dist/neuroverse-<ver>-py3-none-any.whl` in a fresh venv without `[server]` and run `neuroverse scan examples/api_fullstack`.
   - Install `dist/neuroverse-<ver>-py3-none-any.whl[server]` in a second venv and verify `neuroverse.server.app.create_app`.
6. **Confirm Remote CI**: Verify GitHub Actions passes on `ubuntu-latest` for Python `3.11`, `3.12`, and `3.13` (`.github/workflows/ci.yml`).
7. **Publish (Manual / Authorized Only)**: Only publish wheels to PyPI (`twine upload dist/*`) or distribute signed Tauri installers after explicit release sign-off.
