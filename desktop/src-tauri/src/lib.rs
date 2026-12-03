use serde::{Deserialize, Serialize};
use std::{
    env, fs,
    io::{Read, Write},
    net::TcpStream,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::Mutex,
    thread,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, RunEvent, State, WebviewUrl, WebviewWindowBuilder};
use url::Url;

#[cfg(windows)]
use std::os::windows::{io::AsRawHandle, process::CommandExt};
#[cfg(windows)]
use windows_sys::Win32::{
    Foundation::{CloseHandle, HANDLE},
    System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JobObjectExtendedLimitInformation,
        SetInformationJobObject, JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
    },
    UI::{Shell::ShellExecuteW, WindowsAndMessaging::SW_SHOWNORMAL},
};

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct RuntimeSession {
    pub url: String,
    pub token: String,
    pub pid: u32,
}

#[derive(Clone, Debug)]
struct LaunchPaths {
    data_dir: PathBuf,
    resource_dir: Option<PathBuf>,
}

#[derive(Default)]
struct RuntimeState {
    session: Mutex<Option<RuntimeSession>>,
    child: Mutex<Option<Child>>,
    job: Mutex<Option<RuntimeJob>>,
    launch: Mutex<Option<LaunchPaths>>,
    last_error: Mutex<Option<String>>,
    starting: Mutex<bool>,
}

#[cfg(windows)]
struct RuntimeJob {
    handle: usize,
}

#[cfg(windows)]
unsafe impl Send for RuntimeJob {}

#[cfg(windows)]
impl RuntimeJob {
    fn attach(child: &Child) -> Result<Self, String> {
        unsafe {
            let job = CreateJobObjectW(std::ptr::null(), std::ptr::null());
            if job.is_null() {
                return Err("could not create Windows Job Object".to_string());
            }
            let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            let configured = SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                &limits as *const _ as *const core::ffi::c_void,
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            );
            if configured == 0 {
                CloseHandle(job);
                return Err("could not configure runtime Job Object".to_string());
            }
            let process_handle = child.as_raw_handle() as HANDLE;
            if AssignProcessToJobObject(job, process_handle) == 0 {
                CloseHandle(job);
                return Err("could not attach runtime to Job Object".to_string());
            }
            Ok(Self {
                handle: job as usize,
            })
        }
    }
}

#[cfg(windows)]
impl Drop for RuntimeJob {
    fn drop(&mut self) {
        unsafe {
            if self.handle != 0 {
                CloseHandle(self.handle as HANDLE);
                self.handle = 0;
            }
        }
    }
}

fn project_root() -> PathBuf {
    if let Ok(value) = env::var("STUDYFORGE_PROJECT_ROOT") {
        return PathBuf::from(value);
    }
    let cwd = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    if cwd.join("app").join("main.py").is_file() {
        return cwd;
    }
    if cwd
        .parent()
        .map(|parent| parent.join("app").join("main.py").is_file())
        .unwrap_or(false)
    {
        return cwd.parent().expect("parent exists").to_path_buf();
    }
    cwd
}

fn parse_handshake(path: &Path) -> Result<RuntimeSession, String> {
    let text = fs::read_to_string(path).map_err(|error| error.to_string())?;
    let value: serde_json::Value =
        serde_json::from_str(&text).map_err(|error| error.to_string())?;
    let url_text = value
        .get("url")
        .and_then(|item| item.as_str())
        .ok_or_else(|| "handshake.url is missing".to_string())?;
    let token = value
        .get("token")
        .and_then(|item| item.as_str())
        .ok_or_else(|| "handshake.token is missing".to_string())?;
    let pid = value
        .get("pid")
        .and_then(|item| item.as_u64())
        .ok_or_else(|| "handshake.pid is missing".to_string())?;
    if token.len() < 32 {
        return Err("runtime token is unexpectedly short".to_string());
    }
    let parsed = Url::parse(url_text).map_err(|error| error.to_string())?;
    if parsed.scheme() != "http"
        || parsed.host_str() != Some("127.0.0.1")
        || parsed.port().is_none()
        || parsed.query().is_some()
        || parsed.fragment().is_some()
        || url_text.contains(token)
    {
        return Err("runtime URL must be a loopback HTTP URL without query data".to_string());
    }
    Ok(RuntimeSession {
        url: url_text.to_string(),
        token: token.to_string(),
        pid: u32::try_from(pid).map_err(|_| "invalid handshake pid".to_string())?,
    })
}

fn wait_for_handshake(
    path: &Path,
    child: &mut Child,
    timeout: Duration,
) -> Result<RuntimeSession, String> {
    let deadline = Instant::now() + timeout;
    while Instant::now() < deadline {
        if let Some(status) = child.try_wait().map_err(|error| error.to_string())? {
            return Err(format!("local runtime exited before handshake: {status}"));
        }
        if path.is_file() {
            return parse_handshake(path);
        }
        thread::sleep(Duration::from_millis(120));
    }
    Err("timed out waiting for local runtime handshake".to_string())
}

fn runtime_health_ready(session: &RuntimeSession) -> bool {
    let Ok(url) = Url::parse(&session.url) else {
        return false;
    };
    let Some(host) = url.host_str() else {
        return false;
    };
    let Some(port) = url.port() else {
        return false;
    };
    let Ok(mut stream) = TcpStream::connect((host, port)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(700)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(700)));
    let request = format!(
        "GET /api/v1/health HTTP/1.1\r\nHost: {host}:{port}\r\n\
         X-StudyForge-Runtime-Token: {}\r\nConnection: close\r\n\r\n",
        session.token
    );
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut response = [0u8; 512];
    let Ok(length) = stream.read(&mut response) else {
        return false;
    };
    let head = String::from_utf8_lossy(&response[..length]);
    head.starts_with("HTTP/1.1 200") || head.starts_with("HTTP/1.0 200")
}

fn wait_for_health(session: &RuntimeSession, child: &mut Child) -> Result<(), String> {
    let deadline = Instant::now() + Duration::from_secs(15);
    while Instant::now() < deadline {
        if let Some(status) = child.try_wait().map_err(|error| error.to_string())? {
            return Err(format!("local runtime exited before health check: {status}"));
        }
        if runtime_health_ready(session) {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(120));
    }
    Err("local runtime did not become healthy within 15 seconds".to_string())
}

#[tauri::command]
fn desktop_session(state: State<'_, RuntimeState>) -> Result<RuntimeSession, String> {
    state
        .session
        .lock()
        .map_err(|_| "runtime state lock poisoned".to_string())?
        .clone()
        .ok_or_else(|| "local runtime session is not ready".to_string())
}

#[tauri::command]
fn desktop_startup_error(state: State<'_, RuntimeState>) -> Option<String> {
    state.last_error.lock().ok().and_then(|value| value.clone())
}

#[tauri::command]
fn open_external(url: String) -> Result<(), String> {
    let parsed = Url::parse(&url).map_err(|error| error.to_string())?;
    if !matches!(parsed.scheme(), "http" | "https") {
        return Err("only http and https links can be opened".to_string());
    }
    #[cfg(windows)]
    {
        use std::iter::once;
        let operation: Vec<u16> = "open".encode_utf16().chain(once(0)).collect();
        let target: Vec<u16> = url.encode_utf16().chain(once(0)).collect();
        let result = unsafe {
            ShellExecuteW(
                std::ptr::null_mut(),
                operation.as_ptr(),
                target.as_ptr(),
                std::ptr::null(),
                std::ptr::null(),
                SW_SHOWNORMAL,
            )
        };
        if result as isize <= 32 {
            return Err("Windows could not open the external browser".to_string());
        }
        Ok(())
    }
    #[cfg(not(windows))]
    {
        Command::new("xdg-open")
            .arg(url)
            .spawn()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }
}

fn bundled_runtime_root(resource_dir: Option<&Path>) -> Option<PathBuf> {
    let root = resource_dir?;
    let candidates = [
        root.join("runtime"),
        root.join("resources").join("runtime"),
        root.parent()
            .map(|parent| parent.join("resources").join("runtime"))
            .unwrap_or_else(|| root.join("resources").join("runtime")),
    ];
    candidates.into_iter().find(|candidate| {
        candidate.join("pythonw.exe").is_file() || candidate.join("python.exe").is_file()
    })
}

fn start_runtime(
    data_dir: &Path,
    resource_dir: Option<&Path>,
) -> Result<(RuntimeSession, Child, RuntimeJob), String> {
    let handshake = data_dir.join("runtime").join("handshake.json");
    let _ = fs::remove_file(&handshake);
    let bundled = bundled_runtime_root(resource_dir);
    let bundled_python = bundled.as_ref().and_then(|root| {
        let windowed = root.join("pythonw.exe");
        if windowed.is_file() {
            Some(windowed)
        } else {
            let console = root.join("python.exe");
            console.is_file().then_some(console)
        }
    });
    let (python, working_dir) = if let Some(python) = bundled_python {
        (python, bundled.expect("bundled runtime exists"))
    } else {
        (
            PathBuf::from(
                env::var("STUDYFORGE_PYTHON").unwrap_or_else(|_| "python".to_string()),
            ),
            project_root(),
        )
    };
    let mut command = Command::new(python);
    command
        .current_dir(working_dir)
        .env_remove("STUDYFORGE_LOCAL_DEMO_STUDENT_ID")
        .env_remove("STUDYFORGE_LOCAL_DEMO_PASSWORD")
        .env_remove("STUDYFORGE_LOCAL_DEMO_DISPLAY_NAME")
        .arg("-m")
        .arg("app.desktop.runtime")
        .arg("--data-dir")
        .arg(data_dir)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);
    let mut child = command
        .spawn()
        .map_err(|error| format!("could not start local runtime: {error}"))?;
    let job = match RuntimeJob::attach(&child) {
        Ok(job) => job,
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            return Err(error);
        }
    };
    match wait_for_handshake(&handshake, &mut child, Duration::from_secs(20)) {
        Ok(session) => {
            if let Err(error) = wait_for_health(&session, &mut child) {
                let _ = child.kill();
                let _ = child.wait();
                return Err(error);
            }
            Ok((session, child, job))
        }
        Err(error) => {
            let _ = child.kill();
            let _ = child.wait();
            Err(error)
        }
    }
}

fn build_main_window(app: &AppHandle, session: &RuntimeSession, data_dir: &Path) -> Result<(), String> {
    if let Some(existing) = app.get_webview_window("main") {
        let _ = existing.destroy();
    }
    let runtime_url =
        Url::parse(&session.url).map_err(|error| format!("invalid runtime URL: {error}"))?;
    let webview_data_dir = data_dir.join("webview");
    fs::create_dir_all(&webview_data_dir).map_err(|error| error.to_string())?;
    let token_literal =
        serde_json::to_string(&session.token).map_err(|error| error.to_string())?;
    let initialization_script = format!(
        "Object.defineProperty(window, '__STUDYFORGE_RUNTIME_TOKEN__', {{ \
         value: {token_literal}, writable: false, configurable: false }});"
    );
    WebviewWindowBuilder::new(app, "main", WebviewUrl::External(runtime_url))
        .title("NovaFlow")
        .inner_size(1440.0, 920.0)
        .min_inner_size(960.0, 640.0)
        .data_directory(webview_data_dir)
        .initialization_script(&initialization_script)
        .build()
        .map_err(|error| error.to_string())?;
    if let Some(splash) = app.get_webview_window("splash") {
        let _ = splash.close();
    }
    Ok(())
}

fn stop_runtime(state: &RuntimeState) {
    if let Ok(mut job) = state.job.lock() {
        job.take();
    }
    if let Ok(mut child) = state.child.lock() {
        if let Some(mut process) = child.take() {
            let _ = process.kill();
            let _ = process.wait();
        }
    }
    if let Ok(mut session) = state.session.lock() {
        session.take();
    }
}

fn launch_runtime_background(app: AppHandle) {
    let state = app.state::<RuntimeState>();
    {
        let Ok(mut starting) = state.starting.lock() else {
            return;
        };
        if *starting {
            return;
        }
        *starting = true;
    }
    let paths = state
        .launch
        .lock()
        .ok()
        .and_then(|value| value.clone());
    let Some(paths) = paths else {
        if let Ok(mut error) = state.last_error.lock() {
            *error = Some("Desktop launch paths are unavailable".to_string());
        }
        if let Ok(mut starting) = state.starting.lock() {
            *starting = false;
        }
        return;
    };
    if let Ok(mut error) = state.last_error.lock() {
        *error = None;
    }

    thread::spawn(move || {
        let result = start_runtime(&paths.data_dir, paths.resource_dir.as_deref());
        match result {
            Ok((session, child, job)) => {
                let state = app.state::<RuntimeState>();
                if let Ok(mut value) = state.session.lock() {
                    *value = Some(session.clone());
                }
                if let Ok(mut value) = state.child.lock() {
                    *value = Some(child);
                }
                if let Ok(mut value) = state.job.lock() {
                    *value = Some(job);
                }
                let ui_app = app.clone();
                let data_dir = paths.data_dir.clone();
                let _ = app.run_on_main_thread(move || {
                    if let Err(error) = build_main_window(&ui_app, &session, &data_dir) {
                        let state = ui_app.state::<RuntimeState>();
                        if let Ok(mut value) = state.last_error.lock() {
                            *value = Some(error);
                        };
                    }
                });
            }
            Err(error) => {
                let state = app.state::<RuntimeState>();
                if let Ok(mut value) = state.last_error.lock() {
                    *value = Some(error);
                };
            }
        }
        let state = app.state::<RuntimeState>();
        if let Ok(mut starting) = state.starting.lock() {
            *starting = false;
        };
    });
}

#[tauri::command]
fn desktop_restart(app: AppHandle, state: State<'_, RuntimeState>) -> Result<(), String> {
    {
        let starting = state
            .starting
            .lock()
            .map_err(|_| "runtime state lock poisoned".to_string())?;
        if *starting {
            return Ok(());
        }
    }
    stop_runtime(&state);
    launch_runtime_background(app);
    Ok(())
}

pub fn run() {
    let app = tauri::Builder::default()
        .manage(RuntimeState::default())
        .invoke_handler(tauri::generate_handler![
            desktop_session,
            desktop_startup_error,
            desktop_restart,
            open_external
        ])
        .setup(|app| {
            let data_dir = env::var_os("STUDYFORGE_DESKTOP_DATA_DIR")
                .map(PathBuf::from)
                .map(Ok)
                .unwrap_or_else(|| {
                    app.path()
                        .app_data_dir()
                        .map(|path| path.join("StudyForge"))
                        .map_err(|error| {
                            format!("could not resolve app data directory: {error}")
                        })
                })?;
            fs::create_dir_all(&data_dir)?;
            let resource_dir = app.path().resource_dir().ok();
            let state = app.state::<RuntimeState>();
            *state
                .launch
                .lock()
                .map_err(|_| "runtime state lock poisoned".to_string())? = Some(LaunchPaths {
                data_dir: data_dir.clone(),
                resource_dir,
            });
            WebviewWindowBuilder::new(app, "splash", WebviewUrl::App("index.html".into()))
                .title("NovaFlow")
                .inner_size(520.0, 360.0)
                .resizable(false)
                .center()
                .build()?;
            launch_runtime_background(app.handle().clone());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building NovaFlow Desktop");

    app.run(|app_handle, event| {
        if matches!(event, RunEvent::ExitRequested { .. } | RunEvent::Exit) {
            let state = app_handle.state::<RuntimeState>();
            stop_runtime(&state);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::parse_handshake;
    use std::fs;

    #[test]
    fn handshake_requires_loopback_and_no_token_in_url() {
        let root = std::env::temp_dir().join(format!(
            "studyforge-handshake-test-{}",
            std::process::id()
        ));
        fs::create_dir_all(&root).unwrap();
        let path = root.join("handshake.json");
        fs::write(
            &path,
            r#"{"url":"http://127.0.0.1:43123","token":"0123456789012345678901234567890123456789","pid":42}"#,
        )
        .unwrap();
        let session = parse_handshake(&path).unwrap();
        assert_eq!(session.url, "http://127.0.0.1:43123");
        assert_eq!(session.pid, 42);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn handshake_rejects_public_hosts() {
        let root = std::env::temp_dir().join(format!(
            "studyforge-handshake-host-test-{}",
            std::process::id()
        ));
        fs::create_dir_all(&root).unwrap();
        let path = root.join("handshake.json");
        fs::write(
            &path,
            r#"{"url":"http://attacker.example:43123","token":"0123456789012345678901234567890123456789","pid":42}"#,
        )
        .unwrap();
        assert!(parse_handshake(&path).is_err());
        fs::remove_dir_all(root).unwrap();
    }
}
