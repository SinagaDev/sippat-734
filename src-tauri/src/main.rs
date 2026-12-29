// Prevents additional console window on Windows in release.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use tauri::{Manager, RunEvent};
use url::Url;

const SERVER_ADDR: &str = "127.0.0.1:8000";
const SERVER_URL: &str = "http://127.0.0.1:8000";

struct SidecarState(Mutex<Option<Child>>);

fn health_ok() -> bool {
    let Ok(addr) = SERVER_ADDR.parse::<SocketAddr>() else {
        return false;
    };
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(400)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(1500)));
    let req = format!("GET /api/v1/health HTTP/1.1\r\nHost: {SERVER_ADDR}\r\nConnection: close\r\n\r\n");
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    // Read full response because Windows loopback may deliver headers and body in separate TCP packets.
    let mut text = String::new();
    match stream.read_to_string(&mut text) {
        Ok(n) if n > 0 => text.contains("200") && text.contains("sippat-734-backend"),
        _ => false,
    }
}

fn set_status(app_handle: &tauri::AppHandle, msg: &str) {
    if let Some(win) = app_handle.get_webview_window("main") {
        let escaped = msg
            .replace('\\', "\\\\")
            .replace('\'', "\\'")
            .replace('\r', " ")
            .replace('\n', " ");
        let _ = win.eval(&format!(
            "var el = document.getElementById('status'); if (el) el.textContent = '{escaped}';"
        ));
    }
}

fn find_sidecar_binary(app_handle: &tauri::AppHandle) -> Option<PathBuf> {
    let bin_name = if cfg!(windows) {
        "sippat734-server.exe"
    } else {
        "sippat734-server"
    };
    if let Ok(res_dir) = app_handle.path().resource_dir() {
        let candidate = res_dir.join("sidecar").join(bin_name);
        if candidate.is_file() {
            return Some(candidate);
        }
    }
    let exe_path = std::env::current_exe().ok()?;
    let exe_dir = exe_path.parent()?;
    let candidate = exe_dir.join("sidecar").join(bin_name);
    if candidate.is_file() {
        return Some(candidate);
    }
    None
}

fn spawn_sidecar(app_handle: &tauri::AppHandle) -> Result<Child, String> {
    let bin = find_sidecar_binary(app_handle).ok_or_else(|| {
        "File sidecar\\sippat734-server.exe tidak ditemukan di folder instalasi aplikasi.".to_string()
    })?;
    let mut cmd = Command::new(&bin);
    if let Some(bin_dir) = bin.parent() {
        cmd.current_dir(bin_dir);
    }
    cmd.stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    cmd.spawn()
        .map_err(|e| format!("Gagal menjalankan {}: {e}", bin.display()))
}

fn main() {
    let app = tauri::Builder::default()
        .manage(SidecarState(Mutex::new(None)))
        .setup(|app| {
            let app_handle = app.handle().clone();

            let mut spawn_err: Option<String> = None;
            if !health_ok() {
                match spawn_sidecar(&app_handle) {
                    Ok(child) => {
                        if let Some(state) = app_handle.try_state::<SidecarState>() {
                            if let Ok(mut guard) = state.0.lock() {
                                *guard = Some(child);
                            }
                        }
                    }
                    Err(e) => spawn_err = Some(e),
                }
            }

            thread::spawn(move || {
                if let Some(err) = spawn_err {
                    thread::sleep(Duration::from_millis(500));
                    set_status(&app_handle, &err);
                    return;
                }

                let deadline = Instant::now() + Duration::from_secs(60);
                while Instant::now() < deadline {
                    if health_ok() {
                        if let Some(win) = app_handle.get_webview_window("main") {
                            if let Ok(url) = Url::parse(SERVER_URL) {
                                let _ = win.navigate(url);
                            }
                        }
                        return;
                    }

                    if let Some(state) = app_handle.try_state::<SidecarState>() {
                        if let Ok(mut guard) = state.0.lock() {
                            if let Some(child) = guard.as_mut() {
                                if let Ok(Some(status)) = child.try_wait() {
                                    set_status(
                                        &app_handle,
                                        &format!(
                                            "Server lokal berhenti (kode {status}). Periksa log di %LOCALAPPDATA%\\SIPPAT734\\data\\server.log"
                                        ),
                                    );
                                    return;
                                }
                            }
                        }
                    }

                    thread::sleep(Duration::from_millis(300));
                }

                set_status(
                    &app_handle,
                    "Gagal menyalakan server lokal di port 8000. Periksa log di %LOCALAPPDATA%\\SIPPAT734\\data\\server.log",
                );
            });

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building SIPPAT 734 Tauri application");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::Exit | RunEvent::ExitRequested { .. }) {
            if let Some(state) = app_handle.try_state::<SidecarState>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(mut child) = guard.take() {
                        // --onedir runs in a single process; avoid tree-kill so detached mysqld.exe survives exit.
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        }
    });
}
