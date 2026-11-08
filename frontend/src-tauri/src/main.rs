#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use fs2::FileExt;
use rand::RngCore;
use std::{fs::{self, File, OpenOptions}, io::{Read, Write}, net::{TcpListener, TcpStream}, path::PathBuf, process::{Child, Command, Stdio}, sync::{atomic::{AtomicBool, Ordering}, Mutex}, time::{Duration, Instant}};
use tauri::{Manager, WebviewUrl, WebviewWindowBuilder};
#[cfg(windows)]
use std::os::windows::{io::AsRawHandle, process::CommandExt};

struct Service {
    child: Mutex<Child>,
    // Keep the lock and Windows job alive for the entire application lifetime.
    _lock: File,
    #[cfg(windows)]
    job: windows_sys::Win32::Foundation::HANDLE,
    closing: AtomicBool,
}
// The HANDLE is owned by Service, never accessed from outside its lifetime.
#[cfg(windows)]
unsafe impl Send for Service {}
#[cfg(windows)]
unsafe impl Sync for Service {}
impl Service {
    fn stop(&self) {
        #[cfg(windows)]
        unsafe { windows_sys::Win32::System::JobObjects::TerminateJobObject(self.job, 0); }
        if let Ok(mut child) = self.child.lock() { let _ = child.kill(); let _ = child.wait(); }
    }
}
impl Drop for Service {
    fn drop(&mut self) {
        self.stop();
        #[cfg(windows)]
        unsafe { windows_sys::Win32::Foundation::CloseHandle(self.job); }
    }
}

#[tauri::command]
fn finish_close(window: tauri::WebviewWindow, service: tauri::State<'_, Service>) -> Result<(), String> {
    if window.label() != "main" { return Err("Unknown window".into()); }
    service.closing.store(true, Ordering::SeqCst);
    window.close().map_err(|e| e.to_string())
}

#[cfg(windows)]
fn create_job(child: &Child) -> Result<windows_sys::Win32::Foundation::HANDLE, Box<dyn std::error::Error>> {
    use windows_sys::Win32::{Foundation::CloseHandle, System::JobObjects::*};
    unsafe {
        let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if job.is_null() { return Err(std::io::Error::last_os_error().into()); }
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limits as *const _ as _, std::mem::size_of_val(&limits) as u32) == 0 || AssignProcessToJobObject(job, child.as_raw_handle() as _) == 0 {
            let error = std::io::Error::last_os_error(); CloseHandle(job); return Err(error.into());
        }
        Ok(job)
    }
}

fn start(app: &mut tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let data = if let Some(value) = std::env::var_os("GHAI_DESKTOP_DATA_OVERRIDE") { PathBuf::from(value) } else { app.path().app_local_data_dir()? };
    if !data.is_absolute() { return Err("Desktop data directory must be absolute".into()); }
    fs::create_dir_all(&data)?;
    let lock = OpenOptions::new().read(true).write(true).create(true).truncate(false).open(data.join("app.lock"))?;
    lock.try_lock_exclusive().map_err(|_| "GuyanaHouse 3D is already running. Close the other window first.")?;
    let port = TcpListener::bind("127.0.0.1:0")?.local_addr()?.port();
    let origin = format!("http://127.0.0.1:{port}");
    let mut random = [0_u8; 32]; rand::thread_rng().fill_bytes(&mut random);
    let token: String = random.iter().map(|b| format!("{b:02x}")).collect();
    let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).parent().unwrap().parent().unwrap().to_path_buf();
    let packaged = app.path().resource_dir()?.join("runtime");
    let runtime = if cfg!(debug_assertions) { repo.clone() } else { packaged };
    let frontend = if cfg!(debug_assertions) { repo.join("frontend") } else { runtime.join("frontend") };
    let python = if cfg!(debug_assertions) { repo.join("backend/.venv/Scripts/python.exe") } else { runtime.join("python/python.exe") };
    let node = if cfg!(debug_assertions) { PathBuf::from("node") } else { runtime.join("node/node.exe") };
    if !python.is_file() { return Err("Python inference runtime is missing. See docs/DESKTOP.md.".into()); }
    let log = OpenOptions::new().create(true).write(true).truncate(true).open(data.join("service.log"))?;
    let mut command = Command::new(node);
    if cfg!(debug_assertions) { command.args(["node_modules/next/dist/bin/next", "dev", "--hostname", "127.0.0.1", "--port", &port.to_string()]); }
    else { command.arg("server.js"); }
    command.current_dir(&frontend).stdin(Stdio::null()).stdout(Stdio::from(log.try_clone()?)).stderr(Stdio::from(log))
        .env("HOSTNAME", "127.0.0.1").env("PORT", port.to_string())
        .env("GHAI_DESKTOP", "1").env("GHAI_DESKTOP_ORIGIN", &origin).env("GHAI_DESKTOP_TOKEN", &token)
        .env("GHAI_DESKTOP_DATA", &data).env("GHAI_AI_ROOT", &runtime).env("GHAI_PYTHON", &python)
        .env("GHAI_REQUIRE_AUTH", "off").env("GHAI_AI_IMPORT", "on").env("NEXT_TELEMETRY_DISABLED", "1")
        .env("PYTHONUTF8", "1").env("OMP_NUM_THREADS", "4").env("MKL_NUM_THREADS", "4");
    #[cfg(windows)]
    command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    let mut child = command.spawn()?;
    #[cfg(windows)]
    let job = match create_job(&child) { Ok(job) => job, Err(e) => { let _ = child.kill(); let _ = child.wait(); return Err(e); } };
    app.manage(Service { child: Mutex::new(child), _lock: lock, #[cfg(windows)] job, closing: AtomicBool::new(false) });
    let deadline = Instant::now() + Duration::from_secs(120);
    loop {
        let service = app.state::<Service>();
        if let Some(status) = service.child.lock().unwrap().try_wait()? { return Err(format!("Local service exited ({status}). See {}", data.join("service.log").display()).into()); }
        if let Ok(mut stream) = TcpStream::connect_timeout(&format!("127.0.0.1:{port}").parse()?, Duration::from_millis(300)) {
            stream.set_read_timeout(Some(Duration::from_secs(2)))?;
            stream.set_write_timeout(Some(Duration::from_secs(2)))?;
            let _ = stream.write_all(format!("GET /api/desktop?kind=status HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\nConnection: close\r\n\r\n").as_bytes());
            let mut response = [0_u8; 512];
            if let Ok(n) = stream.read(&mut response) { if String::from_utf8_lossy(&response[..n]).starts_with("HTTP/1.1 200") { break; } }
        }
        if Instant::now() >= deadline { return Err(format!("Local service did not become ready. See {}", data.join("service.log").display()).into()); }
        std::thread::sleep(Duration::from_millis(200));
    }
    let allowed = origin.clone();
    let bootstrap = format!("if(window.location.origin === '{origin}' && window.location.pathname === '/api/desktop/session') {{ fetch('/api/desktop/session', {{method:'POST', headers:{{Authorization:'Bearer {token}'}}}}).then(r=>{{if(r.ok)window.location.replace('/');else document.body.textContent='Could not authenticate the local service. Restart the app.';}}).catch(()=>{{document.body.textContent='Local service unavailable. Restart the app.';}}); }}");
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::External(format!("{origin}/api/desktop/session").parse()?))
        .initialization_script(bootstrap)
        .visible(std::env::var("GHAI_DESKTOP_SMOKE").as_deref() != Ok("1"))
        .title("GuyanaHouse 3D").inner_size(1440.0, 940.0).min_inner_size(980.0, 680.0)
        .data_directory(data.join("webview"))
        .on_navigation(move |url| url.origin().ascii_serialization() == allowed)
        .build()?;
    let handle = app.handle().clone();
    window.on_window_event(move |event| {
        if let tauri::WindowEvent::CloseRequested { api, .. } = event {
            if !handle.state::<Service>().closing.load(Ordering::SeqCst) {
                api.prevent_close();
                if let Some(window) = handle.get_webview_window("main") { let _ = window.eval("window.dispatchEvent(new Event('gh3d-before-close'))"); }
            }
        }
    });
    Ok(())
}

fn main() {
    let application = tauri::Builder::default().invoke_handler(tauri::generate_handler![finish_close]).setup(start).build(tauri::generate_context!());
    match application {
        Ok(app) => app.run(|app, event| { if let tauri::RunEvent::Exit = event { app.state::<Service>().stop(); } }),
        Err(e) => {
            // Keep startup failures actionable even when launched without a console.
            let message = format!("GuyanaHouse 3D could not start: {e}");
            eprintln!("{message}");
            #[cfg(windows)] {
                use std::os::windows::process::CommandExt;
                let _ = Command::new("powershell.exe").args(["-NoProfile", "-Command", "Add-Type -AssemblyName PresentationFramework; [System.Windows.MessageBox]::Show($env:GHAI_START_ERROR, 'GuyanaHouse 3D') | Out-Null"]).env("GHAI_START_ERROR", message).creation_flags(0x08000000).status();
            }
            std::process::exit(1);
        }
    }
}
