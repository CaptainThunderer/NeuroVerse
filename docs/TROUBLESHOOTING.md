# Troubleshooting Guide

## Windows Installation & CLI Issues

### 1. Application Control blocks `pip.exe`
- **Symptom**: `Program 'pip.exe' failed to run: An Application Control policy has blocked this file.`
- **Fix**: Invoke `pip` through Python instead (do not disable Windows security or Application Control):
  ```powershell
  python -m pip install neuroverse
  python -m pip install "neuroverse[viz]"
  ```

### 2. `neuroverse : The term 'neuroverse' is not recognized`
- **Cause**: Your Python user `Scripts` directory (for example `C:\Users\<user>\AppData\Roaming\Python\Python3xx\Scripts`) is not on Windows `PATH`.
- **Fix**:
  - Run NEUROVERSE immediately via module invocation:
    ```powershell
    python -m neuroverse version
    python -m neuroverse --help
    python -m neuroverse scan .
    python -m neuroverse visualize .
    ```
  - Or inspect your Scripts directory and add it to your user `PATH` safely, then restart PowerShell / VS Code:
    ```powershell
    python -c "import sysconfig; print(sysconfig.get_path('scripts'))"
    ```
  - Note: Use `neuroverse version` (not `neuroverse --version`).

### 3. `error: Browser visualization requires optional visualization dependencies`
- **Cause**: Core package installed without `[viz]` extras (`fastapi`, `uvicorn`, `watchdog`).
- **Fix**:
  ```powershell
  python -m pip install "neuroverse[viz]"
  ```

### 4. `Refusing to scan ...: it is your home directory or one of its parents`
- **Cause**: Safety guard prevents accidentally scanning an entire drive or user home directory (`C:\Users\<user>`).
- **Fix**: Change into an actual project folder first:
  ```powershell
  cd "C:\Users\<user>\Desktop\MyProject"
  neuroverse scan .
  neuroverse visualize .
  ```
  *(Advanced override only if truly intended: pass `--allow-broad-root` or `ScanConfig(allow_broad_root=True)`.)*

## Browser Visualization, Bundle & Token Issues

### 5. Blank dark page or UI fails to render in Chrome / Edge
- **Checklist**:
  1. Ensure the terminal running `neuroverse visualize` is still open and did not exit with an error.
  2. Open Chrome DevTools (`F12` → **Console** & **Network**) and verify `/`, `/assets/index-*.js`, `/assets/index-*.css`, and `/api/health` return `HTTP 200`.
  3. Open the exact `#token=...` URL printed in the terminal in a fresh tab (stale tabs without a valid session token will display an authentication prompt or fail `/api/health`).
  4. If WebGL is disabled by browser flags or GPU drivers, NEUROVERSE's Error Boundary displays a recovery card with a **Reload Dashboard** button; check hardware acceleration settings in `chrome://settings`.

### 6. `NEUROVERSE Frontend Bundle Missing` / `warning: Frontend web bundle not found`
- **Cause**: Running from an editable source checkout without built `frontend/dist`, or `neuroverse/_static` was not populated.
- **Fix**: Install a published wheel (`python -m pip install "neuroverse[viz]"`), or build the frontend from a source checkout:
  ```powershell
  cd frontend
  npm ci
  npm run build
  cd ..
  python -m neuroverse visualize .
  ```

### 7. Browser JavaScript or asset loading errors (MIME type / 404 on `/assets/...`)
- **Cause**: A stale cached `index.html` from an older server process or incomplete static asset sync.
- **Fix**: Hard-refresh (`Ctrl+Shift+R`) on the latest session URL printed by `neuroverse visualize`, or run `python scripts/sync_static.py` after `npm run build` in source checkouts.

### 8. Browser shows `Backend Server Unreachable` or `"Failed to fetch"`
- **Cause**: The local `neuroverse visualize` process stopped or restarted on a different ephemeral port while an older browser tab remained open.
- **Fix**: Re-run `python -m neuroverse visualize .` inside your project folder and open the fresh session URL printed in the terminal.

### 9. `Session Authentication Required` / `HTTP 401` on stale tabs
- **Cause**: The per-session token rotates on each visualization server start. NEUROVERSE passes tokens via `#token=...` (scrubbed from the address bar into `sessionStorage`) and clears invalid tokens on `401`.
- **Fix**: Open the fresh `#token=...` URL from your latest terminal launch.

### 10. `HTTP 403: Access to sensitive file '...' is blocked` or `Symlinks are never followed`
- **Behavior by design**: NEUROVERSE blocks reading `.env`, private keys, credential JSONs, and symlinks through the Source Viewer for security. `.env.example`, `.env.sample`, `.env.template`, and `.env.dist` remain readable.
