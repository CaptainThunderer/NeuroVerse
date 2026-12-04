use serde::Serialize;
use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::{Manager, State};
use tauri_plugin_dialog::DialogExt;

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

#[tauri::command]
fn get_backend_connection(state: State<'_, BackendState>) -> BackendConnection {
    state.conn.clone()
}

#[tauri::command]
async fn pick_repository_folder(app: tauri::AppHandle) -> Option<String> {
    app.dialog()
        .file()
        .blocking_pick_folder()
        .map(|p| p.to_string())
}

fn spawn_python_sidecar() -> (BackendConnection, Child) {
    let python_bin = std::env::var("NEUROVERSE_PYTHON").unwrap_or_else(|_| "python".to_string());
    let mut child = Command::new(&python_bin)
        .args(["-m", "neuroverse", "serve", "--ephemeral"])
        .stdout(Stdio::piped())
        .stderr(Stdio::inherit())
        .spawn()
        .unwrap_or_else(|err| {
            panic!(
                "Failed to start NEUROVERSE Python sidecar using '{}': {}. Install Python 3.11+ and `pip install neuroverse[server]` or set NEUROVERSE_PYTHON.",
                python_bin, err
            )
        });

    let stdout = child.stdout.take().expect("Sidecar stdout unavailable");
    let reader = BufReader::new(stdout);

    let mut port: u16 = 0;
    let mut token = String::new();

    for line in reader.lines().map_while(Result::ok) {
        if let Some(rest) = line.strip_prefix("NEUROVERSE_READY ") {
            for part in rest.split_whitespace() {
                if let Some(p) = part.strip_prefix("port=") {
                    port = p.parse().unwrap_or(0);
                } else if let Some(t) = part.strip_prefix("token=") {
                    token = t.to_string();
                }
            }
            if port > 0 && !token.is_empty() {
                break;
            }
        }
    }

    if port == 0 || token.is_empty() {
        let _ = child.kill();
        let _ = child.wait();
        panic!(
            "NEUROVERSE Python sidecar exited before reporting readiness. Ensure `neuroverse[server]` dependencies are installed for '{}'.",
            python_bin
        );
    }

    (BackendConnection { port, token }, child)
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let (conn, child) = spawn_python_sidecar();

    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(BackendState {
            conn,
            child: Mutex::new(Some(child)),
        })
        .invoke_handler(tauri::generate_handler![
            get_backend_connection,
            pick_repository_folder
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                let state = window.state::<BackendState>();
                if let Ok(mut guard) = state.child.lock() {
                    if let Some(mut c) = guard.take() {
                        let _ = c.kill();
                        let _ = c.wait();
                    }
                }
            }
        })
        .run(tauri::generate_context!())
        .expect("error while running NEUROVERSE desktop application");
}
