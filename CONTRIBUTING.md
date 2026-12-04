# Contributing to NEUROVERSE

Thank you for contributing to NEUROVERSE. Please keep the following core invariants in mind before opening a pull request.

## Architectural Principles

1. **AI-Free & Offline-First**: Never add LLM, Ollama, cloud API, or external telemetry dependencies. All analysis must remain deterministic and local.
2. **Strict Read-Only Scanning**: Repository scans must never import, evaluate, or execute analyzed repository code. Test execution requires explicit user authorization (`--yes` CLI flag or `authorized=True` API parameter).
3. **Lightweight Core**: Keep optional web server dependencies (`fastapi`, `uvicorn`, `watchdog`) behind `[project.optional-dependencies] server`. Importing `neuroverse` must never require server packages.
4. **Evidence-Backed Accuracy**: Every reported relationship, metric, and diagnostic finding must record its evidence and honest confidence/resolution status (`confirmed`, `heuristic`, `likely`, `uncertain`, `unresolved`). Never fabricate unsupported metrics as zero.

## Development Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

cd frontend
npm install
npm run build
cd ..
```

## Verification Checks

Run the full CI suite before submitting changes:

```powershell
ruff check .
ruff format --check src
mypy
pytest -q
cd frontend
npm run build
```

## Pull Request Checklist

- Preserve all existing public CLI commands and API models cleanly.
- Do not expose internal development milestone numbers in product UI labels.
- Add targeted unit/integration tests under `tests/` for bug fixes and analyzer enhancements.
- Update relevant files under `docs/` and `CHANGELOG.md`.
