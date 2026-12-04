# Troubleshooting Guide

## Installation & CLI Issues

### `error: The 'launch' command requires optional server dependencies`
- **Cause**: Core package installed without `[server]` extras (`fastapi`, `uvicorn`, `watchdog`).
- **Fix**:
  ```powershell
  pip install -e ".[server]"
  ```

### `warning: Frontend web bundle not found; starting API-only server`
- **Cause**: `frontend/dist` has not been built or is missing in a wheel-only install.
- **Fix**: From the repository checkout:
  ```powershell
  cd frontend
  npm install
  npm run build
  cd ..
  neuroverse launch .
  ```

### `Refusing to scan ...: it is your home directory or one of its parents`
- **Cause**: Safety guard prevents accidentally scanning an entire drive or home directory.
- **Fix**: Point `neuroverse scan` to a specific project subdirectory, or pass `--allow-broad-root` explicitly if intentional.

## Server, Report, and UI Issues

### Browser shows `Cannot connect to NEUROVERSE backend at http://127.0.0.1:...` or `"Failed to fetch"`
- **Cause**: The local `neuroverse launch` process exited or restarted on a different ephemeral port while an older browser tab remained open.
- **Fix**: Re-run `neuroverse launch <repo-path>` and open the new URL printed in the terminal. If scanning a previously scanned repo and the server restarted, clicking **Scan** refreshes the session; NEUROVERSE automatically attempts SQLite snapshot fallback for **Report** when `repo_path` matches a stored snapshot.

### `HTTP 401: Invalid or missing NEUROVERSE session token`
- **Cause**: The per-session token rotates on every `neuroverse launch` / `serve` startup. An old tab's `sessionStorage` token is cleared automatically on `401`.
- **Fix**: Open the fresh `#token=...` URL from your latest terminal session (or restart the desktop app).

### `HTTP 403: Access to sensitive file '...' is blocked` or `Symlinks are never followed`
- **Behavior by design**: NEUROVERSE blocks reading `.env`, private keys, credential JSONs, and symlinks through the Source Viewer for security. `.env.example`, `.env.sample`, `.env.template`, and `.env.dist` remain readable.

### Tauri Desktop Companion fails to start backend sidecar
- **Check 1**: Ensure Python 3.11+ with `neuroverse[server]` is on `PATH`, or set `NEUROVERSE_PYTHON` to your `.venv\Scripts\python.exe`.
- **Check 2**: Ensure `frontend/dist` is built (`cd frontend && npm run build`) and Microsoft Edge WebView2 is installed on Windows.
