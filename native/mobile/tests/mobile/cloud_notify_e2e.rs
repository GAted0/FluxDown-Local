//! 旧云端推送配置兼容 e2e：真实嵌入式宿主 + 回环下载 + 通知端点观察器。
//!
//! 旧 `agent-state.json` 夹具保留原始 `cloudNotify` 对象，但不能靠恢复已删 Rust 字段读取。
//! 验证旧配置可启动、本机下载成功、旧 `agent.cloudNotify.*` RPC 明确拒绝，且实际生产
//! FluxCloud 出口地址上的通知端点收到零请求。

#![allow(clippy::unwrap_used, clippy::expect_used)]

use std::collections::HashMap;
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use fluxdown_mobile::{
    CreateTaskRequestDto, ErrorCodeDto, FluxCore, FluxError, HostEventDto, HostSession,
    HostSignalDto, LocalHostConfig,
};
use serde_json::json;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::task::JoinHandle;

const STEP: Duration = Duration::from_secs(60);
const FILE_LEN: u64 = 256 * 1024;
/// 与 `native/agent/src/runtime.rs::fluxcloud_base_url()` 的固定出口一致。
const FLUXCLOUD_DEFAULT: &str = "127.0.0.1:8720";
const LEGACY_DEVICE_ID: &str = "legacy-cloud-notify-device";

fn byte_at(offset: u64) -> u8 {
    offset.wrapping_mul(31).wrapping_add(7).to_le_bytes()[0]
}

async fn read_request(stream: &mut TcpStream) -> std::io::Result<(String, Vec<u8>)> {
    let mut buffer = Vec::new();
    let mut chunk = [0_u8; 4096];
    let head_end = loop {
        if let Some(position) = buffer.windows(4).position(|window| window == b"\r\n\r\n") {
            break position + 4;
        }
        if buffer.len() > 64 * 1024 {
            return Err(std::io::Error::other("request head too large"));
        }
        let read = stream.read(&mut chunk).await?;
        if read == 0 {
            return Err(std::io::Error::other("connection closed in request head"));
        }
        buffer.extend_from_slice(&chunk[..read]);
    };
    let head = String::from_utf8_lossy(&buffer[..head_end]).into_owned();
    let length = head
        .lines()
        .find_map(|line| {
            let (name, value) = line.split_once(':')?;
            name.trim()
                .eq_ignore_ascii_case("content-length")
                .then(|| value.trim().parse::<usize>().ok())
                .flatten()
        })
        .unwrap_or(0);
    while buffer.len() < head_end + length {
        let read = stream.read(&mut chunk).await?;
        if read == 0 {
            return Err(std::io::Error::other("connection closed in request body"));
        }
        buffer.extend_from_slice(&chunk[..read]);
    }
    Ok((head, buffer[head_end..head_end + length].to_vec()))
}

fn header(head: &str, wanted: &str) -> Option<String> {
    head.lines().find_map(|line| {
        let (name, value) = line.split_once(':')?;
        name.trim()
            .eq_ignore_ascii_case(wanted)
            .then(|| value.trim().to_owned())
    })
}

struct FileServer {
    addr: SocketAddr,
    task: JoinHandle<()>,
}

impl FileServer {
    async fn start() -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind files");
        let addr = listener.local_addr().expect("files addr");
        let task = tokio::spawn(async move {
            loop {
                let Ok((stream, _)) = listener.accept().await else {
                    return;
                };
                tokio::spawn(async move {
                    if let Err(error) = serve_file(stream).await {
                        eprintln!("test file connection ended: {error}");
                    }
                });
            }
        });
        Self { addr, task }
    }

    fn url(&self, path: &str) -> String {
        format!("http://{}/{path}", self.addr)
    }
}

impl Drop for FileServer {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve_file(mut stream: TcpStream) -> std::io::Result<()> {
    let (head, _) = read_request(&mut stream).await?;
    let mut parts = head.lines().next().unwrap_or_default().split_whitespace();
    let method = parts.next().unwrap_or_default().to_owned();
    let path = parts.next().unwrap_or_default().to_owned();
    if path != "/local.bin" {
        return stream
            .write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            .await;
    }
    let range = header(&head, "range").and_then(|value| {
        let spec = value.strip_prefix("bytes=")?.to_owned();
        let (start, end) = spec.split_once('-')?;
        let start: u64 = start.parse().ok()?;
        let end = match end {
            "" => FILE_LEN - 1,
            end => end.parse::<u64>().ok()?.min(FILE_LEN - 1),
        };
        (start <= end).then_some((start, end))
    });
    let (status, start, end) = match range {
        Some((start, end)) => ("206 Partial Content", start, end),
        None => ("200 OK", 0, FILE_LEN - 1),
    };
    let mut response = format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/octet-stream\r\nAccept-Ranges: bytes\r\nContent-Length: {}\r\nConnection: close\r\n",
        end - start + 1
    );
    if range.is_some() {
        response.push_str(&format!(
            "Content-Range: bytes {start}-{end}/{FILE_LEN}\r\n"
        ));
    }
    response.push_str("\r\n");
    stream.write_all(response.as_bytes()).await?;
    if method.eq_ignore_ascii_case("HEAD") {
        return Ok(());
    }
    let body: Vec<u8> = (start..=end).map(byte_at).collect();
    stream.write_all(&body).await?;
    stream.shutdown().await
}

#[derive(Default)]
struct ObservedNotifications {
    hits: AtomicUsize,
    requests: Mutex<Vec<String>>,
    all_hits: AtomicUsize,
    all_requests: Mutex<Vec<String>>,
}

struct NotificationObserver {
    addr: SocketAddr,
    observed: Arc<ObservedNotifications>,
    task: JoinHandle<()>,
}

impl NotificationObserver {
    async fn start() -> Self {
        let listener = TcpListener::bind(FLUXCLOUD_DEFAULT)
            .await
            .expect("bind fixed FluxCloud egress observer");
        let addr = listener.local_addr().expect("notification observer addr");
        let observed = Arc::new(ObservedNotifications::default());
        let shared = observed.clone();
        let task = tokio::spawn(async move {
            loop {
                let Ok((stream, _)) = listener.accept().await else {
                    return;
                };
                let observed = shared.clone();
                tokio::spawn(async move {
                    if let Err(error) = serve_observer(stream, &observed).await {
                        eprintln!("notification observer connection ended: {error}");
                    }
                });
            }
        });
        Self {
            addr,
            observed,
            task,
        }
    }

    fn notification_hits(&self) -> usize {
        self.observed.hits.load(Ordering::SeqCst)
    }

    fn all_hits(&self) -> usize {
        self.observed.all_hits.load(Ordering::SeqCst)
    }

    fn requests(&self) -> Vec<String> {
        self.observed
            .requests
            .lock()
            .expect("observer requests")
            .clone()
    }

    fn all_requests(&self) -> Vec<String> {
        self.observed
            .all_requests
            .lock()
            .expect("observer all requests")
            .clone()
    }

    fn reset(&self) {
        self.observed.hits.store(0, Ordering::SeqCst);
        self.observed
            .requests
            .lock()
            .expect("observer requests")
            .clear();
        self.observed.all_hits.store(0, Ordering::SeqCst);
        self.observed
            .all_requests
            .lock()
            .expect("observer all requests")
            .clear();
    }
}

impl Drop for NotificationObserver {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve_observer(
    mut stream: TcpStream,
    observed: &ObservedNotifications,
) -> std::io::Result<()> {
    let (head, _) = read_request(&mut stream).await?;
    let mut parts = head.lines().next().unwrap_or_default().split_whitespace();
    let method = parts.next().unwrap_or_default().to_owned();
    let path = parts.next().unwrap_or_default().to_owned();
    observed.all_hits.fetch_add(1, Ordering::SeqCst);
    observed
        .all_requests
        .lock()
        .expect("observer all requests")
        .push(format!("{method} {path}"));
    if path.starts_with("/api/v1/notifications/") {
        observed.hits.fetch_add(1, Ordering::SeqCst);
        observed
            .requests
            .lock()
            .expect("observer requests")
            .push(format!("{method} {path}"));
    }
    let (status, payload) = if path == "/api/v1/notifications/events" {
        (
            "200 OK",
            r#"{"results":[],"usage":{"dailyUsed":0,"dailyLimit":0,"monthlyUsed":0,"monthlyLimit":0,"dailyResetAt":"","monthlyResetAt":""}}"#,
        )
    } else if path.starts_with("/api/v1/notifications/") {
        ("200 OK", "{}")
    } else {
        ("404 Not Found", "{}")
    };
    let response = format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{payload}",
        payload.len()
    );
    stream.write_all(response.as_bytes()).await?;
    stream.shutdown().await
}

async fn post_to_observer(addr: SocketAddr, path: &str, body: &str) {
    let mut stream = TcpStream::connect(addr)
        .await
        .expect("connect notification observer");
    let request = format!(
        "POST {path} HTTP/1.1\r\nHost: {addr}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        body.len()
    );
    stream
        .write_all(request.as_bytes())
        .await
        .expect("write observer control");
    let mut response = Vec::new();
    stream
        .read_to_end(&mut response)
        .await
        .expect("read observer control");
    assert!(
        String::from_utf8_lossy(&response).starts_with("HTTP/1.1 200 OK"),
        "observer control failed: {}",
        String::from_utf8_lossy(&response)
    );
}

struct Dirs {
    root: PathBuf,
}

impl Dirs {
    fn new() -> Self {
        let root = std::env::temp_dir().join(format!(
            "fluxdown_notify_legacy_e2e_{}_{}",
            std::process::id(),
            uuid::Uuid::new_v4().simple()
        ));
        Self { root }
    }

    fn data(&self) -> PathBuf {
        self.root.join("data")
    }

    fn save(&self) -> PathBuf {
        self.root.join("downloads")
    }

    fn config(&self) -> LocalHostConfig {
        LocalHostConfig {
            data_dir: self.data().display().to_string(),
            external_log_dir: None,
            save_dir: self.save().display().to_string(),
            platform: "android".to_owned(),
            device_name: None,
        }
    }

    fn seed_legacy_cloud_notify_state(&self, with_account: bool) {
        let agent_dir = self.data().join("agent");
        std::fs::create_dir_all(&agent_dir).expect("create legacy agent state dir");
        let mut fixture = json!({
            "deviceId": LEGACY_DEVICE_ID,
            "deviceName": "Legacy Notify Device",
            "platform": "android",
            // Removed Rust struct stays gone; this raw old JSON verifies serde compatibility.
            "cloudNotify": {
                "reporting": true,
                "includeUrl": true,
                "includeSaveDir": true,
            },
        });
        if with_account {
            fixture["credentials"] = json!({
                "accessToken": "legacy-access",
                "refreshToken": "legacy-refresh",
                "expiresAtUnix": i64::MAX,
                "session": {
                    "user": { "id": "legacy-user", "email": "legacy@example.test" },
                    "currentPlan": null,
                    "device": { "id": "d1", "deviceId": LEGACY_DEVICE_ID },
                },
            });
        }
        std::fs::write(
            agent_dir.join("agent-state.json"),
            serde_json::to_vec_pretty(&fixture).expect("encode legacy fixture"),
        )
        .expect("write legacy agent state fixture");
    }

    fn has_corrupt_state_backup(&self) -> bool {
        std::fs::read_dir(self.data().join("agent"))
            .map(|entries| {
                entries.flatten().any(|entry| {
                    entry
                        .file_name()
                        .to_string_lossy()
                        .starts_with("agent-state.corrupt-")
                })
            })
            .unwrap_or(false)
    }
}

impl Drop for Dirs {
    fn drop(&mut self) {
        if let Err(error) = std::fs::remove_dir_all(&self.root) {
            eprintln!("test cleanup failed for {}: {error}", self.root.display());
        }
    }
}

fn create_request(url: String) -> CreateTaskRequestDto {
    CreateTaskRequestDto {
        url,
        file_name: String::new(),
        save_dir: String::new(),
        segments: 0,
        queue_id: String::new(),
        start_paused: false,
        cookies: String::new(),
        referrer: String::new(),
        user_agent: String::new(),
        proxy_url: String::new(),
        checksum: String::new(),
        ignore_tls_errors: false,
        headers: HashMap::new(),
        http_user: String::new(),
        http_password: String::new(),
        save_site_auth: false,
        unattended: false,
        offered_save_dir: None,
    }
}

async fn wait_ready(session: &HostSession) {
    tokio::time::timeout(STEP, async {
        loop {
            match session.next_signal().await.expect("session closed") {
                HostSignalDto::Snapshot { snapshot } if !snapshot.tasks_loading => break,
                HostSignalDto::Snapshot { .. } => {}
                HostSignalDto::Fatal { error } => panic!("session fatal: {error:?}"),
                _ => {}
            }
        }
    })
    .await
    .expect("initial snapshot timeout");
}

async fn wait_completed(session: &HostSession, task_id: &str) {
    tokio::time::timeout(STEP, async {
        loop {
            let status = match session.next_signal().await.expect("session closed") {
                HostSignalDto::Snapshot { snapshot } => snapshot
                    .tasks
                    .iter()
                    .find(|task| task.task_id.as_str() == task_id)
                    .map(|task| task.status),
                HostSignalDto::Event {
                    event: HostEventDto::TaskChanged { task },
                } if task.task_id.as_str() == task_id => Some(task.status),
                HostSignalDto::Event {
                    event:
                        HostEventDto::TaskProgress {
                            task_id: id,
                            status,
                            ..
                        },
                } if id.as_str() == task_id => Some(status),
                HostSignalDto::Fatal { error } => panic!("session fatal: {error:?}"),
                _ => None,
            };
            assert_ne!(status, Some(4), "local download failed");
            if status == Some(3) {
                break;
            }
        }
    })
    .await
    .expect("local download completion timeout");
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn legacy_cloud_notify_fixture_keeps_local_download_and_blocks_rpc() {
    assert!(
        include_str!("../../../agent/src/runtime.rs").contains("\"http://127.0.0.1:8720\""),
        "observer must cover the production FluxCloud egress literal"
    );
    let observer = NotificationObserver::start().await;
    post_to_observer(
        observer.addr,
        "/api/v1/notifications/events",
        r#"{"events":[]}"#,
    )
    .await;
    assert_eq!(
        observer.notification_hits(),
        1,
        "positive control must hit notification observer"
    );
    assert_eq!(
        observer.requests(),
        vec!["POST /api/v1/notifications/events".to_owned()]
    );
    observer.reset();
    assert_eq!(observer.notification_hits(), 0);

    let dirs = Dirs::new();
    dirs.seed_legacy_cloud_notify_state(false);
    let files = FileServer::start().await;
    let core = FluxCore::new().expect("core");
    let session = core.open_local(dirs.config()).await.expect("open local");
    wait_ready(&session).await;
    assert!(
        !dirs.has_corrupt_state_backup(),
        "legacy cloudNotify fixture must load without corrupt-state quarantine"
    );
    tokio::time::sleep(Duration::from_millis(150)).await;
    assert_eq!(observer.notification_hits(), 0);

    for method in [
        "agent.cloudNotify.get",
        "agent.cloudNotify.refresh",
        "agent.cloudNotify.setReporting",
        "agent.cloudNotify.setPrivacy",
        "agent.cloudNotify.deliveries",
    ] {
        match session.call(method.to_owned(), None).await {
            Err(FluxError::Rpc {
                code: ErrorCodeDto::Unsupported,
                detail,
                ..
            }) => assert!(!detail.is_empty(), "{method} rejection must have a detail"),
            other => panic!("old RPC {method} must be rejected explicitly, got {other:?}"),
        }
    }

    let task_id = session
        .create_task(create_request(files.url("local.bin")))
        .await
        .expect("create local task");
    wait_completed(&session, &task_id).await;
    let downloaded = dirs.save().join("local.bin");
    let bytes = std::fs::read(&downloaded).expect("read downloaded file");
    assert_eq!(bytes.len(), usize::try_from(FILE_LEN).expect("file length"));
    assert!(
        bytes
            .iter()
            .enumerate()
            .all(|(offset, byte)| *byte == byte_at(offset as u64)),
        "downloaded bytes differ from loopback source"
    );

    // Allow any removed legacy notification batching path to fire if it still existed.
    tokio::time::sleep(Duration::from_millis(1500)).await;
    assert_eq!(
        observer.notification_hits(),
        0,
        "notification endpoints received requests: {:?}",
        observer.requests()
    );
    assert!(observer.requests().is_empty());
    assert_eq!(observer.all_hits(), 0, "no-account host should stay idle");

    session.disconnect();
    tokio::time::timeout(STEP, core.shutdown_local())
        .await
        .expect("shutdown_local timeout");

    // Reopen the real embedded host against the same legacy state and verify restart/exit.
    let reopened = core
        .open_local(dirs.config())
        .await
        .expect("reopen embedded host");
    wait_ready(&reopened).await;
    assert_eq!(observer.notification_hits(), 0);
    assert_eq!(observer.all_hits(), 0);
    reopened.disconnect();
    tokio::time::timeout(STEP, core.shutdown_local())
        .await
        .expect("second shutdown_local timeout");

    // Second startup path with a legacy account: remaining cloud services must make real
    // app traffic visible to the same observer while notification endpoints stay untouched.
    let accounted = Dirs::new();
    accounted.seed_legacy_cloud_notify_state(true);
    let second_core = FluxCore::new().expect("second core");
    let second_session = second_core
        .open_local(accounted.config())
        .await
        .expect("open accounted local");
    wait_ready(&second_session).await;
    tokio::time::timeout(STEP, async {
        loop {
            if observer.all_hits() > 0 {
                break;
            }
            tokio::time::sleep(Duration::from_millis(50)).await;
        }
    })
    .await
    .expect("remaining cloud chain traffic must traverse the observer");
    let other_paths = observer.all_requests();
    assert!(
        other_paths
            .iter()
            .any(|request| !request.contains("/api/v1/notifications/")),
        "expected non-notification app traffic, got {other_paths:?}"
    );
    assert_eq!(observer.notification_hits(), 0);
    assert!(observer.requests().is_empty());

    second_session.disconnect();
    tokio::time::timeout(STEP, second_core.shutdown_local())
        .await
        .expect("second shutdown_local timeout");
}
