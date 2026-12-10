#![windows_subsystem = "windows"]

use std::collections::HashMap;
use std::ffi::OsStr;
use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpStream};
use std::os::windows::ffi::OsStrExt;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use windows_sys::Win32::Foundation::{
    GetLastError, ERROR_ALREADY_EXISTS, HWND, LPARAM, LRESULT, POINT, WPARAM,
};
use windows_sys::Win32::Graphics::Gdi::{
    CreateBitmap, CreateDIBSection, DeleteObject, BITMAPINFO, BITMAPINFOHEADER, BI_RGB,
    DIB_RGB_COLORS, HBITMAP,
};
use windows_sys::Win32::System::LibraryLoader::{GetModuleHandleW, GetProcAddress, LoadLibraryW};

extern "system" {
    fn CreateMutexW(attrs: *const std::ffi::c_void, initial_owner: i32, name: *const u16) -> *mut std::ffi::c_void;
    fn ShellExecuteW(
        hwnd: HWND,
        lp_operation: *const u16,
        lp_file: *const u16,
        lp_parameters: *const u16,
        lp_directory: *const u16,
        n_show_cmd: i32,
    ) -> isize;
}
use windows_sys::Win32::UI::Shell::{
    Shell_NotifyIconW, NIF_ICON, NIF_MESSAGE, NIF_TIP, NIM_ADD, NIM_DELETE, NIM_MODIFY,
    NOTIFYICONDATAW,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{
    AppendMenuW, CreateIconIndirect, CreatePopupMenu, CreateWindowExW, DefWindowProcW,
    DestroyIcon, DestroyMenu, DispatchMessageW, GetCursorPos, GetMessageW, PostQuitMessage,
    RegisterClassW, SetForegroundWindow, SetTimer, TrackPopupMenuEx, TranslateMessage, HICON,
    ICONINFO, MF_GRAYED, MF_SEPARATOR, MF_STRING, MSG, TPM_BOTTOMALIGN, TPM_LEFTALIGN,
    TPM_RIGHTBUTTON, WM_COMMAND, WM_DESTROY, WM_LBUTTONDBLCLK, WM_LBUTTONUP, WM_RBUTTONUP,
    WM_TIMER, WM_USER, WNDCLASSW,
};

const CREATE_NO_WINDOW: u32 = 0x0800_0000;
const WM_TRAY: u32 = WM_USER + 1;
const TIMER_POLL: usize = 1;
const TRAY_UID: u32 = 1001;

const ID_STATUS: usize = 2000;
const ID_START_HEADLESS: usize = 2001;
const ID_START_HEADLESS_PANEL: usize = 2002;
const ID_START_VISIBLE_PANEL: usize = 2003;
const ID_STOP: usize = 2004;
const ID_LOGS: usize = 2005;
const ID_QUIT: usize = 2099;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Mode {
    Stopped,
    Headless,
    Visible,
}

struct AppState {
    root: PathBuf,
    host: String,
    port: u16,
    api_key: String,
    mode: Mode,
    child: Option<Child>,
    log_file: PathBuf,
    icon_stopped: HICON,
    icon_headless: HICON,
    icon_visible: HICON,
    hwnd: HWND,
}

unsafe impl Send for AppState {}

static STATE: OnceLock<Arc<Mutex<AppState>>> = OnceLock::new();

fn wide(s: &str) -> Vec<u16> {
    OsStr::new(s).encode_wide().chain(std::iter::once(0)).collect()
}

/// Enable native Windows 10/11 dark mode for Win32 popup menus (follows OS theme).
unsafe fn enable_dark_mode_menus() {
    let lib = LoadLibraryW(wide("uxtheme.dll").as_ptr());
    if !lib.is_null() {
        // Ordinal 135: SetPreferredAppMode (1 = AllowDark)
        if let Some(p) = GetProcAddress(lib, 135usize as *const u8) {
            let set_mode: extern "system" fn(i32) -> i32 = std::mem::transmute(p);
            set_mode(1);
        }
        // Ordinal 136: FlushMenuThemes
        if let Some(p) = GetProcAddress(lib, 136usize as *const u8) {
            let flush: extern "system" fn() = std::mem::transmute(p);
            flush();
        }
    }
}

fn read_env(root: &Path) -> HashMap<String, String> {
    let mut map = HashMap::new();
    let p = root.join(".env");
    if let Ok(content) = fs::read_to_string(p) {
        for raw in content.lines() {
            let line = raw.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            if let Some((k, v)) = line.split_once('=') {
                let val = v.trim().trim_matches('"').trim_matches('\'').to_string();
                map.insert(k.trim().to_string(), val);
            }
        }
    }
    map
}

fn connect_host(host: &str) -> &str {
    match host.trim() {
        "" | "0.0.0.0" | "::" | "localhost" => "127.0.0.1",
        other => other,
    }
}

fn port_open(host: &str, port: u16) -> bool {
    let h = connect_host(host);
    let addr_str = format!("{h}:{port}");
    if let Ok(addr) = addr_str.parse::<SocketAddr>() {
        TcpStream::connect_timeout(&addr, Duration::from_millis(300)).is_ok()
    } else {
        false
    }
}

fn timestamp_hms() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    let utc = secs % 86400;
    let h = utc / 3600;
    let m = (utc % 3600) / 60;
    let s = utc % 60;
    format!("{h:02}:{m:02}:{s:02}Z")
}

fn append_log_file(log_path: &Path, line: &str) {
    if let Some(parent) = log_path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(mut f) = OpenOptions::new().create(true).append(true).open(log_path) {
        let _ = writeln!(f, "[{}] {}", timestamp_hms(), line.trim_end());
    }
}

/// Build a crisp 32x32 BGRA rounded-square 'M' icon natively in GDI (zero external image crates).
unsafe fn create_m_icon(bg_r: u8, bg_g: u8, bg_b: u8, fg_r: u8, fg_g: u8, fg_b: u8) -> HICON {
    const W: i32 = 32;
    const H: i32 = 32;
    let bmi = BITMAPINFO {
        bmiHeader: BITMAPINFOHEADER {
            biSize: std::mem::size_of::<BITMAPINFOHEADER>() as u32,
            biWidth: W,
            biHeight: -H, // top-down
            biPlanes: 1,
            biBitCount: 32,
            biCompression: BI_RGB,
            biSizeImage: 0,
            biXPelsPerMeter: 0,
            biYPelsPerMeter: 0,
            biClrUsed: 0,
            biClrImportant: 0,
        },
        bmiColors: [std::mem::zeroed(); 1],
    };

    let mut bits: *mut std::ffi::c_void = std::ptr::null_mut();
    let hbm_color: HBITMAP = CreateDIBSection(
        std::ptr::null_mut(),
        &bmi,
        DIB_RGB_COLORS,
        &mut bits,
        std::ptr::null_mut(),
        0,
    );

    if !bits.is_null() {
        let pixels = std::slice::from_raw_parts_mut(bits as *mut u8, (W * H * 4) as usize);
        let radius = 7.0_f32;
        for y in 0..H {
            for x in 0..W {
                // Rounded rectangle alpha mask (inset by 1px)
                let fx = x as f32 + 0.5;
                let fy = y as f32 + 0.5;
                let (min_x, max_x, min_y, max_y) = (1.5_f32, 30.5_f32, 1.5_f32, 30.5_f32);
                let cx = fx.clamp(min_x + radius, max_x - radius);
                let cy = fy.clamp(min_y + radius, max_y - radius);
                let dx = fx - cx;
                let dy = fy - cy;
                let dist = (dx * dx + dy * dy).sqrt();
                let inside = dist <= radius;

                // Bold geometric 'M' glyph inside [7..25, 8..24]
                let in_left = (7..=10).contains(&x) && (8..=24).contains(&y);
                let in_right = (21..=24).contains(&x) && (8..=24).contains(&y);
                let diag_l = (10..=16).contains(&x) && {
                    let target_y = 8.0 + (x - 10) as f32 * (10.0 / 6.0);
                    (y as f32 - target_y).abs() <= 1.65
                };
                let diag_r = (16..=21).contains(&x) && {
                    let target_y = 18.0 - (x - 16) as f32 * (10.0 / 5.0);
                    (y as f32 - target_y).abs() <= 1.65
                };
                let is_m = in_left || in_right || diag_l || diag_r;

                let idx = ((y * W + x) * 4) as usize;
                if inside {
                    if is_m {
                        pixels[idx] = fg_b;
                        pixels[idx + 1] = fg_g;
                        pixels[idx + 2] = fg_r;
                        pixels[idx + 3] = 255;
                    } else {
                        pixels[idx] = bg_b;
                        pixels[idx + 1] = bg_g;
                        pixels[idx + 2] = bg_r;
                        pixels[idx + 3] = 255;
                    }
                } else {
                    pixels[idx] = 0;
                    pixels[idx + 1] = 0;
                    pixels[idx + 2] = 0;
                    pixels[idx + 3] = 0;
                }
            }
        }
    }

    let mask_bytes = [0u8; (W * H / 8) as usize];
    let hbm_mask: HBITMAP = CreateBitmap(W, H, 1, 1, mask_bytes.as_ptr() as *const _);
    let ii = ICONINFO {
        fIcon: 1,
        xHotspot: 0,
        yHotspot: 0,
        hbmMask: hbm_mask,
        hbmColor: hbm_color,
    };
    let hicon = CreateIconIndirect(&ii);
    DeleteObject(hbm_color as _);
    DeleteObject(hbm_mask as _);
    hicon
}

unsafe fn set_tray_icon(hwnd: HWND, icon: HICON, tip: &str, add: bool) {
    let mut nid: NOTIFYICONDATAW = std::mem::zeroed();
    nid.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_UID;
    nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    nid.uCallbackMessage = WM_TRAY;
    nid.hIcon = icon;
    let tip_w = wide(tip);
    let n = tip_w.len().min(nid.szTip.len() - 1);
    nid.szTip[..n].copy_from_slice(&tip_w[..n]);
    Shell_NotifyIconW(if add { NIM_ADD } else { NIM_MODIFY }, &nid);
}

unsafe fn remove_tray_icon(hwnd: HWND) {
    let mut nid: NOTIFYICONDATAW = std::mem::zeroed();
    nid.cbSize = std::mem::size_of::<NOTIFYICONDATAW>() as u32;
    nid.hWnd = hwnd;
    nid.uID = TRAY_UID;
    Shell_NotifyIconW(NIM_DELETE, &nid);
}

fn update_tray_visuals(st: &mut AppState) {
    let alive = match st.child.as_mut() {
        Some(c) => match c.try_wait() {
            Ok(Some(_)) => {
                st.child = None;
                false
            }
            Ok(None) => true,
            Err(_) => false,
        },
        None => false,
    };
    let running = alive || port_open(&st.host, st.port);
    if !running {
        st.mode = Mode::Stopped;
    } else if st.mode == Mode::Stopped {
        st.mode = Mode::Headless;
    }
    let (icon, tip) = match st.mode {
        Mode::Stopped => (st.icon_stopped, "Muse2Grid · Stopped (0 MB Chrome)".to_string()),
        Mode::Headless => (
            st.icon_headless,
            format!("Muse2Grid · Running (Headless · :{})", st.port),
        ),
        Mode::Visible => (
            st.icon_visible,
            format!("Muse2Grid · Running (Visible · :{})", st.port),
        ),
    };
    unsafe {
        set_tray_icon(st.hwnd, icon, &tip, false);
    }
}

fn open_url(url: &str) {
    unsafe {
        let op = wide("open");
        let target = wide(url);
        ShellExecuteW(
            std::ptr::null_mut(),
            op.as_ptr(),
            target.as_ptr(),
            std::ptr::null(),
            std::ptr::null(),
            1, // SW_SHOWNORMAL
        );
    }
}

fn stop_server_sync(state_arc: &Arc<Mutex<AppState>>) {
    let (port, log_file) = {
        let mut st = state_arc.lock().unwrap();
        if let Some(mut child) = st.child.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
        (st.port, st.log_file.clone())
    };
    append_log_file(&log_file, "Stopping Muse2Grid server...");
    let ps = format!(
        "$c = Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue; \
         if ($c) {{ $c | ForEach-Object {{ Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }} }}"
    );
    let _ = Command::new("powershell")
        .args(["-NoProfile", "-Command", &ps])
        .creation_flags(CREATE_NO_WINDOW)
        .output();

    let mut st = state_arc.lock().unwrap();
    st.mode = Mode::Stopped;
    append_log_file(&log_file, "Server stopped (0 MB Chrome RAM).");
    update_tray_visuals(&mut st);
}

fn start_server_async(state_arc: Arc<Mutex<AppState>>, headless: bool, open_panel: bool) {
    thread::spawn(move || {
        let target_mode = if headless { Mode::Headless } else { Mode::Visible };
        let (root, host, port, log_file, need_restart, already_running) = {
            let mut st = state_arc.lock().unwrap();
            let env_map = read_env(&st.root);
            if let Some(k) = env_map.get("MUSE2API_KEY") {
                st.api_key = k.clone();
            }
            let running = port_open(&st.host, st.port);
            let need_r = running && st.mode != target_mode;
            (
                st.root.clone(),
                st.host.clone(),
                st.port,
                st.log_file.clone(),
                need_r,
                running,
            )
        };

        if need_restart {
            append_log_file(&log_file, "Switching mode, restarting server...");
            stop_server_sync(&state_arc);
            thread::sleep(Duration::from_millis(700));
        }

        if need_restart || !already_running {
            let py = root.join(".venv").join("Scripts").join("python.exe");
            let py_cmd = if py.is_file() {
                py.to_string_lossy().to_string()
            } else {
                "python".to_string()
            };
            let env_map = read_env(&root);
            let mut cmd = Command::new(&py_cmd);
            cmd.args([
                "-m",
                "uvicorn",
                "app:app",
                "--host",
                &host,
                "--port",
                &port.to_string(),
            ])
            .current_dir(&root)
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .creation_flags(CREATE_NO_WINDOW);
            for (k, v) in env_map {
                cmd.env(k, v);
            }
            cmd.env("MUSE2API_HEADLESS", if headless { "1" } else { "0" })
                .env("MUSE_VISIBLE_BROWSER", if headless { "0" } else { "1" })
                .env("PYTHONUNBUFFERED", "1");

            append_log_file(
                &log_file,
                if headless {
                    "Starting Muse2Grid (Headless / Low RAM)..."
                } else {
                    "Starting Muse2Grid (Visible Browser)..."
                },
            );

            match cmd.spawn() {
                Ok(mut child) => {
                    if let Some(out) = child.stdout.take() {
                        let lf = log_file.clone();
                        thread::spawn(move || {
                            for line in BufReader::new(out).lines().map_while(Result::ok) {
                                append_log_file(&lf, &line);
                            }
                        });
                    }
                    if let Some(err) = child.stderr.take() {
                        let lf = log_file.clone();
                        thread::spawn(move || {
                            for line in BufReader::new(err).lines().map_while(Result::ok) {
                                append_log_file(&lf, &line);
                            }
                        });
                    }
                    {
                        let mut st = state_arc.lock().unwrap();
                        st.child = Some(child);
                        st.mode = target_mode;
                    }
                    for _ in 0..25 {
                        if port_open(&host, port) {
                            break;
                        }
                        thread::sleep(Duration::from_millis(350));
                    }
                    let mut st = state_arc.lock().unwrap();
                    update_tray_visuals(&mut st);
                }
                Err(e) => {
                    append_log_file(&log_file, &format!("Failed to start server: {e}"));
                    return;
                }
            }
        }

        if open_panel {
            let url = {
                let st = state_arc.lock().unwrap();
                let h = connect_host(&st.host);
                if st.api_key.is_empty() {
                    format!("http://{}:{}/admin", h, st.port)
                } else {
                    format!("http://{}:{}/admin?key={}", h, st.port, st.api_key)
                }
            };
            append_log_file(&log_file, &format!("Opening dashboard: http://{}:{}/admin", connect_host(&host), port));
            open_url(&url);
        }
    });
}

fn open_logs_viewer(state_arc: &Arc<Mutex<AppState>>) {
    let (root, log_file) = {
        let st = state_arc.lock().unwrap();
        (st.root.clone(), st.log_file.clone())
    };
    let html_path = root.join("data").join("session_logs.html");
    let content = fs::read_to_string(&log_file).unwrap_or_else(|_| "No logs yet.".to_string());
    let escaped = content
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;");
    let html = format!(
        r#"<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Muse2Grid — Session Logs</title>
<style>
  body{{margin:0;background:#09090b;color:#d4d4d8;font-family:"Cascadia Mono",Consolas,monospace;}}
  .top{{position:sticky;top:0;display:flex;align-items:center;justify-content:space-between;padding:12px 18px;background:#111113;border-bottom:1px solid rgba(255,255,255,.08);font-family:"Segoe UI",sans-serif;}}
  .brand{{font-weight:600;color:#fafafa;font-size:14px}}
  .btn{{background:#18181b;color:#e4e4e7;border:1px solid rgba(255,255,255,.12);padding:5px 12px;border-radius:6px;cursor:pointer;font-size:12px}}
  .btn:hover{{background:#27272a}}
  pre{{margin:0;padding:16px 18px;font-size:12px;line-height:1.55;white-space:pre-wrap;word-break:break-word}}
</style></head><body>
<div class="top"><span class="brand">Muse2Grid — Session Logs</span>
<button class="btn" onclick="navigator.clipboard.writeText(document.getElementById('lg').textContent);this.textContent='Copied'">Copy</button></div>
<pre id="lg">{escaped}</pre>
<script>window.scrollTo(0, document.body.scrollHeight);</script>
</body></html>"#
    );
    let _ = fs::write(&html_path, html);
    open_url(&html_path.to_string_lossy());
}

unsafe fn show_context_menu(hwnd: HWND) {
    let Some(state_arc) = STATE.get() else { return };
    let status_txt = {
        let mut st = state_arc.lock().unwrap();
        update_tray_visuals(&mut st);
        match st.mode {
            Mode::Stopped => "Muse2Grid · Stopped (0 MB)".to_string(),
            Mode::Headless => format!("Muse2Grid · Headless (:{})", st.port),
            Mode::Visible => format!("Muse2Grid · Visible (:{})", st.port),
        }
    };

    let hmenu = CreatePopupMenu();
    if hmenu.is_null() {
        return;
    }

    let add = |flags: u32, id: usize, text: &str| {
        let w = wide(text);
        AppendMenuW(hmenu, flags, id, w.as_ptr());
    };

    add(MF_STRING | MF_GRAYED, ID_STATUS, &status_txt);
    AppendMenuW(hmenu, MF_SEPARATOR, 0, std::ptr::null());
    add(MF_STRING, ID_START_HEADLESS, "1) Start in Background (Low RAM)");
    add(MF_STRING, ID_START_HEADLESS_PANEL, "2) Open Panel + Start in Background");
    add(MF_STRING, ID_START_VISIBLE_PANEL, "3) Visible Browser Mode (High RAM)");
    add(MF_STRING, ID_STOP, "4) Stop Panel and Server");
    AppendMenuW(hmenu, MF_SEPARATOR, 0, std::ptr::null());
    add(MF_STRING, ID_LOGS, "5) Session Logs");
    AppendMenuW(hmenu, MF_SEPARATOR, 0, std::ptr::null());
    add(MF_STRING, ID_QUIT, "6) Quit");

    let mut pt: POINT = std::mem::zeroed();
    GetCursorPos(&mut pt);
    SetForegroundWindow(hwnd);
    TrackPopupMenuEx(
        hmenu,
        TPM_RIGHTBUTTON | TPM_LEFTALIGN | TPM_BOTTOMALIGN,
        pt.x,
        pt.y,
        hwnd,
        std::ptr::null(),
    );
    DestroyMenu(hmenu);
}

unsafe extern "system" fn wnd_proc(
    hwnd: HWND,
    msg: u32,
    wparam: WPARAM,
    lparam: LPARAM,
) -> LRESULT {
    match msg {
        WM_TRAY => {
            let ev = (lparam & 0xFFFF) as u32;
            if ev == WM_LBUTTONUP || ev == WM_LBUTTONDBLCLK || ev == WM_RBUTTONUP {
                show_context_menu(hwnd);
            }
            0
        }
        WM_COMMAND => {
            let id = (wparam & 0xFFFF) as usize;
            if let Some(state_arc) = STATE.get() {
                match id {
                    ID_START_HEADLESS => start_server_async(Arc::clone(state_arc), true, false),
                    ID_START_HEADLESS_PANEL => start_server_async(Arc::clone(state_arc), true, true),
                    ID_START_VISIBLE_PANEL => start_server_async(Arc::clone(state_arc), false, true),
                    ID_STOP => {
                        let cloned = Arc::clone(state_arc);
                        thread::spawn(move || stop_server_sync(&cloned));
                    }
                    ID_LOGS => open_logs_viewer(state_arc),
                    ID_QUIT => {
                        stop_server_sync(state_arc);
                        remove_tray_icon(hwnd);
                        PostQuitMessage(0);
                    }
                    _ => {}
                }
            }
            0
        }
        WM_TIMER => {
            if wparam == TIMER_POLL {
                if let Some(state_arc) = STATE.get() {
                    if let Ok(mut st) = state_arc.try_lock() {
                        update_tray_visuals(&mut st);
                    }
                }
            }
            0
        }
        WM_DESTROY => {
            remove_tray_icon(hwnd);
            PostQuitMessage(0);
            0
        }
        _ => DefWindowProcW(hwnd, msg, wparam, lparam),
    }
}

fn main() {
    unsafe {
        let mutex_name = wide("Local\\Muse2GridRustTrayMutex");
        let _mutex = CreateMutexW(std::ptr::null(), 0, mutex_name.as_ptr());
        if GetLastError() == ERROR_ALREADY_EXISTS {
            return;
        }
        enable_dark_mode_menus();

        let exe_dir = std::env::current_exe()
            .ok()
            .and_then(|p| p.parent().map(|d| d.to_path_buf()))
            .unwrap_or_else(|| PathBuf::from("."));
        let root = if exe_dir.join("app.py").is_file() {
            exe_dir
        } else {
            std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
        };

        let env_map = read_env(&root);
        let host = env_map
            .get("MUSE2API_HOST")
            .cloned()
            .unwrap_or_else(|| "127.0.0.1".to_string());
        let port = env_map
            .get("MUSE2API_PORT")
            .and_then(|s| s.parse::<u16>().ok())
            .unwrap_or(18610);
        let api_key = env_map.get("MUSE2API_KEY").cloned().unwrap_or_default();

        let log_file = root.join("data").join("session_logs.log");
        let _ = fs::create_dir_all(root.join("data"));
        let _ = fs::write(&log_file, "");
        append_log_file(&log_file, "Muse2Grid Native Rust Tray ready.");

        let hinst = GetModuleHandleW(std::ptr::null());
        let cls_name = wide("Muse2GridTrayWindowClass");
        let wc = WNDCLASSW {
            lpfnWndProc: Some(wnd_proc),
            hInstance: hinst,
            lpszClassName: cls_name.as_ptr(),
            ..std::mem::zeroed()
        };
        RegisterClassW(&wc);

        let hwnd = CreateWindowExW(
            0,
            cls_name.as_ptr(),
            wide("Muse2GridTray").as_ptr(),
            0,
            0,
            0,
            0,
            0,
            std::ptr::null_mut(),
            std::ptr::null_mut(),
            hinst,
            std::ptr::null(),
        );

        let icon_stopped = create_m_icon(39, 39, 42, 180, 180, 190); // Carbon gray
        let icon_headless = create_m_icon(22, 163, 74, 255, 255, 255); // Emerald green
        let icon_visible = create_m_icon(37, 99, 235, 255, 255, 255); // Crisp blue

        let st = Arc::new(Mutex::new(AppState {
            root,
            host,
            port,
            api_key,
            mode: Mode::Stopped,
            child: None,
            log_file,
            icon_stopped,
            icon_headless,
            icon_visible,
            hwnd,
        }));
        let _ = STATE.set(Arc::clone(&st));

        set_tray_icon(hwnd, icon_stopped, "Muse2Grid · Stopped", true);
        {
            let mut guard = st.lock().unwrap();
            update_tray_visuals(&mut guard);
        }
        SetTimer(hwnd, TIMER_POLL, 3000, None);

        let mut msg: MSG = std::mem::zeroed();
        while GetMessageW(&mut msg, std::ptr::null_mut(), 0, 0) > 0 {
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }

        if let Ok(guard) = st.lock() {
            DestroyIcon(guard.icon_stopped);
            DestroyIcon(guard.icon_headless);
            DestroyIcon(guard.icon_visible);
        };
    }
}
