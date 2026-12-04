use serde::Serialize;
use std::io::{BufRead, BufReader};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::{mpsc, Arc, Mutex};
use std::time::Duration;
use tauri::{AppHandle, Manager, RunEvent, State};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

const STARTUP_TIMEOUT: Duration = Duration::from_secs(20);
const MAX_STDERR_LINES: usize = 25;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone, Serialize)]
pub struct BackendConnection {
    pub port: u16,
    pub token: String,
}

struct BackendState {
    conn: BackendConnection,
    child: Mutex<Option<Child>>,
}

impl Drop for BackendState {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.child.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

#[derive(Clone, Debug)]
struct PythonCandidate {
    bin: String,
    prefix_args: Vec<&'static str>,
}

impl PythonCandidate {
    fn display(&self) -> String {
        if self.prefix_args.is_empty() {
            self.bin.clone()
        } else {
            format!("{} {}", self.bin, self.prefix_args.join(" "))
        }
    }
}

fn apply_platform_flags(cmd: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    #[cfg(not(windows))]
    {
        let _ = cmd;
    }
}

fn discover_python_candidates() -> Vec<PythonCandidate> {
    let mut candidates = Vec::new();

    if let Ok(env_py) = std::env::var("NEUROVERSE_PYTHON") {
        let trimmed = env_py.trim();
        if !trimmed.is_empty() {
            candidates.push(PythonCandidate {
                bin: trimmed.to_string(),
                prefix_args: Vec::new(),
            });
        }
    }

    if let Ok(cwd) = std::env::current_dir() {
        for base in [Some(cwd.as_path()), cwd.parent()] {
            if let Some(dir) = base {
                let venv_py: PathBuf = if cfg!(windows) {
                    dir.join(".venv").join("Scripts").join("python.exe")
                } else {
                    dir.join(".venv").join("bin").join("python")
                };
                if venv_py.is_file() {
                    candidates.push(PythonCandidate {
                        bin: venv_py.to_string_lossy().into_owned(),
                        prefix_args: Vec::new(),
                    });
                }
            }
        }
    }

    if cfg!(windows) {
        candidates.push(PythonCandidate {
            bin: "py".to_string(),
            prefix_args: vec!["-3"],
        });
    }

    candidates.push(PythonCandidate {
        bin: "python".to_string(),
        prefix_args: Vec::new(),
    });
    candidates.push(PythonCandidate {
        bin: "python3".to_string(),
        prefix_args: Vec::new(),
    });

    candidates
}

fn select_python_candidate() -> Result<PythonCandidate, String> {
    let candidates = discover_python_candidates();
    let mut found_python_without_server: Option<String> = None;

    for cand in &candidates {
        let mut cmd = Command::new(&cand.bin);
        cmd.args(&cand.prefix_args)
            .args(["-c", "import neuroverse.server"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        apply_platform_flags(&mut cmd);

        match cmd.status() {
            Ok(status) if status.success() => return Ok(cand.clone()),
            Ok(_) => {
                if found_python_without_server.is_none() {
                    found_python_without_server = Some(cand.display());
                }
            }
            Err(_) => continue,
        }
    }

    if let Some(py) = found_python_without_server {
        return Err(format!(
            "Found Python ('{py}'), but NEUROVERSE server dependencies are not installed.\n\n\
             Install them in your environment with:\n\
               pip install \"neuroverse[server]\"\n\n\
             Or set NEUROVERSE_PYTHON to a virtual environment with neuroverse[server]."
        ));
    }

    Err(
        "Python 3.11+ could not be found on PATH.\n\n\
         Install Python 3.11 or newer, then run:\n\
           pip install \"neuroverse[server]\"\n\n\
         If Python is installed in a custom location, set the NEUROVERSE_PYTHON environment variable."
            .to_string(),
    )
}

#[tauri::command]
fn get_backend_connection(state: State<'_, BackendState>) -> BackendConnection {
    state.conn.clone()
}

#[tauri::command]
async fn pick_repository_folder(app: AppHandle) -> Option<String> {
    app.dialog()
        .file()
        .blocking_pick_folder()
        .map(|p| p.to_string())
}

fn terminate_sidecar(app: &AppHandle) {
    if let Some(state) = app.try_state::<BackendState>() {
        if let Ok(mut guard) = state.child.lock() {
            if let Some(mut child) = guard.take() {
                let _ = child.kill();
                let _ = child.wait();
            }
        }
    }
}

fn spawn_python_sidecar() -> Result<(BackendConnection, Child), String> {
    let candidate = select_python_candidate()?;
    let mut cmd = Command::new(&candidate.bin);
    cmd.args(&candidate.prefix_args)
        .args(["-m", "neuroverse", "serve", "--ephemeral"])
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    apply_platform_flags(&mut cmd);

    let mut child = cmd.spawn().map_err(|err| {
        format!(
            "Failed to launch NEUROVERSE Python backend ('{}'): {err}.\n\n\
             Verify Python 3.11+ and `pip install \"neuroverse[server]\"`.",
            candidate.display()
        )
    })?;

    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| "Sidecar stdout pipe unavailable.".to_string())?;
    let stderr = child
        .stderr
        .take()
        .ok_or_else(|| "Sidecar stderr pipe unavailable.".to_string())?;

    let stderr_tail = Arc::new(Mutex::new(Vec::<String>::new()));
    let stderr_tail_clone = Arc::clone(&stderr_tail);
    std::thread::spawn(move || {
        let reader = BufReader::new(stderr);
        for line in reader.lines().map_while(Result::ok) {
            if let Ok(mut buf) = stderr_tail_clone.lock() {
                if buf.len() >= MAX_STDERR_LINES {
                    buf.remove(0);
                }
                buf.push(line);
            }
        }
    });

    let (tx, rx) = mpsc::channel::<Result<BackendConnection, String>>();
    std::thread::spawn(move || {
        let reader = BufReader::new(stdout);
        let mut signaled = false;
        for line in reader.lines().map_while(Result::ok) {
            if !signaled {
                if let Some(rest) = line.strip_prefix("NEUROVERSE_READY ") {
                    let mut port: u16 = 0;
                    let mut token = String::new();
                    for part in rest.split_whitespace() {
                        if let Some(p) = part.strip_prefix("port=") {
                            port = p.parse().unwrap_or(0);
                        } else if let Some(t) = part.strip_prefix("token=") {
                            token = t.to_string();
                        }
                    }
                    if port > 0 && !token.is_empty() {
                        let _ = tx.send(Ok(BackendConnection { port, token }));
                        signaled = true;
                    }
                }
            }
        }
        if !signaled {
            let _ = tx.send(Err(
                "NEUROVERSE backend exited before signaling readiness.".to_string()
            ));
        }
    });

    match rx.recv_timeout(STARTUP_TIMEOUT) {
        Ok(Ok(conn)) => Ok((conn, child)),
        Ok(Err(reason)) => {
            let _ = child.kill();
            let _ = child.wait();
            let details = stderr_tail
                .lock()
                .map(|lines| lines.join("\n"))
                .unwrap_or_default();
            if details.trim().is_empty() {
                Err(format!(
                    "{reason}\n\nPython used: {}\nEnsure `neuroverse[server]` is installed.",
                    candidate.display()
                ))
            } else {
                Err(format!(
                    "{reason}\n\nPython used: {}\n\nBackend output:\n{details}",
                    candidate.display()
                ))
            }
        }
        Err(mpsc::RecvTimeoutError::Timeout) => {
            let _ = child.kill();
            let _ = child.wait();
            let details = stderr_tail
                .lock()
                .map(|lines| lines.join("\n"))
                .unwrap_or_default();
            let suffix = if details.trim().is_empty() {
                String::new()
            } else {
                format!("\n\nBackend output:\n{details}")
            };
            Err(format!(
                "Timed out after {}s waiting for NEUROVERSE backend ('{}') to start.{suffix}",
                STARTUP_TIMEOUT.as_secs(),
                candidate.display()
            ))
        }
        Err(mpsc::RecvTimeoutError::Disconnected) => {
            let _ = child.kill();
            let _ = child.wait();
            Err("NEUROVERSE backend readiness channel closed unexpectedly.".to_string())
        }
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            match spawn_python_sidecar() {
                Ok((conn, child)) => {
                    app.manage(BackendState {
                        conn,
                        child: Mutex::new(Some(child)),
                    });
                    Ok(())
                }
                Err(err_msg) => {
                    app.dialog()
                        .message(err_msg)
                        .title("NEUROVERSE — Backend Startup Error")
                        .kind(MessageDialogKind::Error)
                        .blocking_show();
                    Err(Box::new(std::io::Error::other(
                        "NEUROVERSE Python sidecar failed to start",
                    )))
                }
            }
        })
        .invoke_handler(tauri::generate_handler![
            get_backend_connection,
            pick_repository_folder
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                terminate_sidecar(window.app_handle());
            }
        })
        .build(tauri::generate_context!())
        .expect("error while building NEUROVERSE desktop application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            terminate_sidecar(app_handle);
        }
    });
}
