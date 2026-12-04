# NEUROVERSE — Windows Desktop Installation & Usage

**NEUROVERSE** — *See your code. Understand its connections.*

The NEUROVERSE Windows desktop application wraps the local 3D web interface inside a native **Tauri v2** window (`Microsoft Edge WebView2`) and manages an offline, loopback-only Python backend (`127.0.0.1`) automatically.

---

## 1. Prerequisites

| Requirement | Notes |
|---|---|
| **Windows 10 / 11 (x64)** | Includes Microsoft Edge WebView2 Runtime on modern Windows 10/11 |
| **Python 3.11+** | Installed on `PATH` (or pointed to by `NEUROVERSE_PYTHON`) |
| **`neuroverse[server]`** | Installed in the target Python environment: `pip install "neuroverse[server]"` |

> **Building from source?** Compiling the native `.exe` installer locally additionally requires the Rust toolchain (`rustup` / `cargo`), Visual Studio C++ Build Tools (MSVC + Windows 10/11 SDK), Node.js 22+, and NSIS (or use the automated GitHub Actions `windows-desktop` workflow).

---

## 2. Installing from the Windows Installer (NSIS)

1. Obtain `NEUROVERSE_0.2.0_x64-setup.exe` from the `windows-desktop-installer` GitHub Actions artifact (or a local `npx tauri build`).
2. Run `NEUROVERSE_0.2.0_x64-setup.exe`.
   - Installs per-user under `%LOCALAPPDATA%\NEUROVERSE` (`installMode: "currentUser"`, no administrator prompt required).
   - Creates Start Menu and Desktop shortcuts.
3. Launch **NEUROVERSE** from the Start Menu or Desktop shortcut.

---

## 3. Startup, Authentication & Shutdown Behavior

- **Python Sidecar Discovery:** On startup, the desktop shell probes `NEUROVERSE_PYTHON`, adjacent `.venv\Scripts\python.exe`, `py -3`, `python`, and `python3` with `CREATE_NO_WINDOW` (no flashing console window).
- **Readiness & Timeout:** Spawns `python -m neuroverse serve --ephemeral` on `127.0.0.1:<ephemeral-port>` with a `20`-second non-blocking startup timeout.
- **IPC Authentication:** Receives the ephemeral port and 256-bit session token over Tauri IPC (`get_backend_connection`), never exposing tokens in URLs or command-line arguments.
- **Graceful Errors:** If Python or `neuroverse[server]` is missing, or the backend fails to start, a native Windows error dialog explains the exact installation command (`pip install "neuroverse[server]"`).
- **Clean Shutdown:** Closing the window or exiting the application kills and waits on the Python child process across `WindowEvent::Destroyed`, `RunEvent::ExitRequested`, `RunEvent::Exit`, and `Drop`, preventing orphaned background processes.

---

## 4. Building the Installer Locally

When Rust (`rustc`/`cargo`) and MSVC Build Tools are installed:

```powershell
cd desktop
npm install
npx tauri build
```

Generated NSIS installer path:
`desktop/src-tauri/target/release/bundle/nsis/NEUROVERSE_0.2.0_x64-setup.exe`

---

## 5. Uninstallation

Uninstall cleanly at any time via **Windows Settings -> Apps -> Installed apps -> NEUROVERSE** (or run `uninstall.exe` inside `%LOCALAPPDATA%\NEUROVERSE`). Repository scan history (`.neuroverse/`) inside scanned projects is left intact unless deleted manually.

---

## 6. Troubleshooting

- **"Python 3.11+ could not be found on PATH"**: Install Python 3.11+ with *"Add python.exe to PATH"* checked, or set `NEUROVERSE_PYTHON` to your interpreter path.
- **"NEUROVERSE server dependencies are not installed"**: Run `pip install "neuroverse[server]"` in the Python environment used by the desktop app.
- **WebView2 missing on older Windows 10**: Install the Microsoft Edge WebView2 Evergreen Runtime.
