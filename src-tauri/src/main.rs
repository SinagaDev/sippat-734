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
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(250)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(400)));
    let req = format!("GET /api/v1/health HTTP/1.1\r\nHost: {SERVER_ADDR}\r\nConnection: close\r\n\r\n");
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 256];
    match stream.read(&mut buf) {
        Ok(n) if n > 0 => {
            let text = String::from_utf8_lossy(&buf[..n]);
            text.contains("200") && text.contains("sippat-734-backend")
        }
        _ => false,
    }
}

fn find_sidecar_binary() -> Option<PathBuf> {
    let exe_path = std::env::current_exe().ok()?;
    let exe_dir = exe_path.parent()?;
    let bin_name = if cfg!(windows) {
        "sippat734-server.exe"
    } else {
        "sippat734-server"
    };
    let direct = exe_dir.join(bin_name);
    if direct.is_file() {
        return Some(direct);
    }
    None
}

fn spawn_sidecar() -> Option<Child> {
    let bin = find_sidecar_binary()?;
    let mut cmd = Command::new(bin);
    cmd.stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    cmd.spawn().ok()
}

fn main() {
    let app = tauri::Builder::default()
        .manage(SidecarState(Mutex::new(None)))
        .setup(|app| {
            let app_handle = app.handle().clone();

            if !health_ok() {
                if let Some(child) = spawn_sidecar() {
                    if let Some(state) = app_handle.try_state::<SidecarState>() {
                        if let Ok(mut guard) = state.0.lock() {
                            *guard = Some(child);
                        }
                    }
                }
            }

            thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(45);
                while Instant::now() < deadline {
                    if health_ok() {
                        if let Some(win) = app_handle.get_webview_window("main") {
                            if let Ok(url) = Url::parse(SERVER_URL) {
                                let _ = win.navigate(url);
                            }
                        }
                        return;
                    }
                    thread::sleep(Duration::from_millis(300));
                }

                if let Some(win) = app_handle.get_webview_window("main") {
                    let _ = win.eval(
                        "document.getElementById('status').textContent = 'Gagal menyalakan server lokal di port 8000. Periksa log di %LOCALAPPDATA%\\\\SIPPAT734\\\\data\\\\server.log';",
                    );
                }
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
                        let _ = child.kill();
                        let _ = child.wait();
                    }
                }
            }
        }
    });
}
