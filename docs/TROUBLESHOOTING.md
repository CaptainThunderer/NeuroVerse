# Troubleshooting Guide

## Installation & CLI Issues

### `error: Browser visualization requires optional visualization dependencies`
- **Cause**: Core package installed without `[viz]` extras (`fastapi`, `uvicorn`, `watchdog`).
- **Fix**:
  ```powershell
  pip install "neuroverse[viz]"
  ```

### `warning: Frontend web bundle not found; starting API-only server`
- **Cause**: Editable source checkout is missing built `frontend/dist`, or static assets were not synced before building locally.
- **Fix**: Install a built release (`pip install "neuroverse[viz]"`), or from a source checkout run:
  ```powershell
  cd frontend
  npm ci
  npm run build
  cd ..
  neuroverse visualize .
  ```

### `Refusing to scan ...: it is your home directory or one of its parents`
- **Cause**: Safety guard prevents accidentally scanning an entire drive or home directory.
- **Fix**: Point `neuroverse scan` / `Project(...)` to a specific project directory, or pass `--allow-broad-root` / `ScanConfig(allow_broad_root=True)` if intentional.

## Browser Visualization, Report, and UI Issues

### Browser shows `Cannot connect to NEUROVERSE backend at http://127.0.0.1:...` or `"Failed to fetch"`
- **Cause**: The local `neuroverse visualize` process stopped or restarted on a different ephemeral port while an older browser tab remained open.
- **Fix**: Re-run `neuroverse visualize <repo-path>` and open the fresh session URL printed in the terminal. For previously scanned repositories, NEUROVERSE automatically falls back to saved SQLite snapshots when generating reports if `repo_path` matches.

### `HTTP 401: Invalid or missing NEUROVERSE session token`
- **Cause**: The per-session token rotates on each visualization server start. An old tab's `sessionStorage` token is cleared automatically on `401`.
- **Fix**: Open the fresh `#token=...` URL from your latest terminal launch.

### `HTTP 403: Access to sensitive file '...' is blocked` or `Symlinks are never followed`
- **Behavior by design**: NEUROVERSE blocks reading `.env`, private keys, credential JSONs, and symlinks through the Source Viewer for security. `.env.example`, `.env.sample`, `.env.template`, and `.env.dist` remain readable.
