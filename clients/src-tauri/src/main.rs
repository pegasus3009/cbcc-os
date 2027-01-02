#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use tauri::{Manager, Url, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};

#[tauri::command]
async fn connect(window: WebviewWindow, address: String) -> Result<(), String> {
    if window.label() != "main" {
        return Err("Denied".into());
    }
    let url = Url::parse(&address).map_err(|_| "Invalid address")?;
    let local = matches!(url.host_str(), Some("127.0.0.1" | "localhost" | "[::1]"));
    if !(url.scheme() == "https" || (url.scheme() == "http" && local))
        || url.origin().ascii_serialization() != address
    {
        return Err("Invalid origin".into());
    }
    let origin = url.origin();
    let app = window.app_handle().clone();
    let view = WebviewWindowBuilder::new(&app, "dashboard", WebviewUrl::External(url))
        .title(format!("CBCC OS · {address}"))
        .inner_size(1200., 800.)
        .incognito(cfg!(target_os = "windows"))
        .on_navigation(move |next| next.origin() == origin)
        .build()
        .map_err(|e| e.to_string())?;
    let launcher = app.get_webview_window("main").ok_or("Missing launcher")?;
    view.on_window_event(move |event| {
        if matches!(event, WindowEvent::Destroyed) {
            let _ = launcher.show();
            let _ = launcher.set_focus();
        }
    });
    window.hide().map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![connect])
        .run(tauri::generate_context!())
        .expect("CBCC OS startup failed");
}
