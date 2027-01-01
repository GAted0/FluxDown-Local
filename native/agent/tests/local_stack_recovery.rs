#![cfg(unix)]
#![allow(clippy::unwrap_used, clippy::expect_used)]

use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use futures_util::{SinkExt, StreamExt};
use serde_json::{Value, json};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpListener;
use tokio::net::TcpStream;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::tungstenite::client::IntoClientRequest;
use tokio_tungstenite::tungstenite::http::{HeaderValue, header};
use tokio_tungstenite::{MaybeTlsStream, WebSocketStream};

const TOKEN_WAIT: Duration = Duration::from_secs(30);
const RECOVERY_WAIT: Duration = Duration::from_secs(15);

type Socket = WebSocketStream<MaybeTlsStream<TcpStream>>;

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn client_observes_daemon_stale_recovery_and_agent_restart_state_restoration() {
    let daemon_binary = PathBuf::from(
        std::env::var_os("FLUXDOWN_TEST_DAEMON_BIN").expect("FLUXDOWN_TEST_DAEMON_BIN is required"),
    );
    assert!(
        daemon_binary.is_absolute(),
        "daemon test binary must be absolute"
    );
    assert!(daemon_binary.is_file(), "daemon test binary does not exist");

    let root = std::env::temp_dir().join(format!(
        "fluxdown-local-stack-recovery-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4()
    ));
    std::fs::create_dir_all(&root).expect("create local stack data dir");
    let daemon_pid_file = root.join("daemon.pid");
    let wrapper = create_daemon_wrapper(&root, &daemon_binary, &daemon_pid_file);
    let daemon_address = reserve_address();
    let agent_address = reserve_address();
    let agent_token_file = root.join("agent").join("agent.token");
    let mut stack = StackGuard::new(daemon_pid_file.clone());

    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        daemon_address,
        agent_address,
        &agent_token_file,
    ));
    let token = wait_for_token(&agent_token_file, TOKEN_WAIT).await;
    let mut client = connect_agent(agent_address, &token).await;
    hello(&mut client, 1).await;
    let initial = wait_snapshot(&mut client, 2, RECOVERY_WAIT, |snapshot| {
        daemon_connected(snapshot)
    })
    .await;
    let initial_daemon_pid = wait_for_daemon_pid(&daemon_pid_file, None, RECOVERY_WAIT).await;
    let initial_revision = daemon_revision(&initial);

    send_signal(initial_daemon_pid, "KILL");
    wait_snapshot(&mut client, 10, RECOVERY_WAIT, |snapshot| {
        !daemon_connected(snapshot)
    })
    .await;
    let replacement_pid =
        wait_for_daemon_pid(&daemon_pid_file, Some(initial_daemon_pid), RECOVERY_WAIT).await;
    assert_ne!(replacement_pid, initial_daemon_pid);
    let recovered = wait_snapshot(&mut client, 20, RECOVERY_WAIT, |snapshot| {
        daemon_connected(snapshot)
    })
    .await;
    assert!(daemon_revision(&recovered) >= initial_revision);

    let revision = daemon_revision(&recovered);
    let patched = rpc_call(
        &mut client,
        30,
        fluxdown_protocol::method::DAEMON_CONFIG_PATCH,
        Some(json!({
            "expectedRevision": revision,
            "values": {"max_concurrent_tasks": "9"}
        })),
    )
    .await;
    assert_eq!(patched["result"]["revision"], json!(revision + 1));
    wait_snapshot(&mut client, 31, RECOVERY_WAIT, |snapshot| {
        daemon_config_value(snapshot, "max_concurrent_tasks") == Some("9")
    })
    .await;

    drop(client);
    terminate_child(
        stack.agent.as_mut().expect("agent child"),
        Duration::from_secs(10),
    )
    .await;
    stack.agent = None;
    assert!(
        process_exists(replacement_pid),
        "daemon must outlive the UI gateway"
    );

    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        daemon_address,
        agent_address,
        &agent_token_file,
    ));
    let mut restarted_client = connect_agent(agent_address, &token).await;
    hello(&mut restarted_client, 40).await;
    let restored = wait_snapshot(&mut restarted_client, 41, RECOVERY_WAIT, |snapshot| {
        daemon_connected(snapshot)
            && daemon_config_value(snapshot, "max_concurrent_tasks") == Some("9")
    })
    .await;
    assert!(daemon_revision(&restored) > revision);

    drop(restarted_client);
    terminate_child(
        stack.agent.as_mut().expect("restarted agent"),
        Duration::from_secs(10),
    )
    .await;
    stack.agent = None;
    send_signal(replacement_pid, "TERM");
    wait_for_process_exit(replacement_pid, Duration::from_secs(10)).await;
    stack.daemon_cleaned = true;
    if let Err(error) = std::fs::remove_dir_all(&root) {
        tracing::warn!(path = %root.display(), %error, "local stack test cleanup failed");
    }
    let home = short_home(&root);
    if let Err(error) = std::fs::remove_dir_all(&home) {
        tracing::warn!(path = %home.display(), %error, "isolated agent HOME cleanup failed");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn rss_image_proxy_denial_survives_daemon_and_agent_transports() {
    use fluxdown_protocol::method;

    let daemon_binary = PathBuf::from(
        std::env::var_os("FLUXDOWN_TEST_DAEMON_BIN").expect("FLUXDOWN_TEST_DAEMON_BIN is required"),
    );
    assert!(daemon_binary.is_absolute() && daemon_binary.is_file());
    let root = std::env::temp_dir().join(format!("fluxdown-rss-preview-{}", uuid::Uuid::new_v4()));
    std::fs::create_dir_all(&root).expect("create local stack data dir");
    let pid_file = root.join("daemon.pid");
    let wrapper = create_daemon_wrapper(&root, &daemon_binary, &pid_file);
    let address = reserve_address();
    let token_file = root.join("agent").join("agent.token");
    let mut stack = StackGuard::new(pid_file.clone());

    let feed = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
    let feed_address = feed.local_addr().unwrap();
    let feed_task = tokio::spawn(async move {
        let app = axum::Router::new().route(
            "/feed.xml",
            axum::routing::get(|| async {
                (
                    [(header::CONTENT_TYPE, "application/rss+xml")],
                    r#"<rss version="2.0"><channel><title>Preview test</title>
                    <link>https://preview.invalid/</link><description>Preview test</description>
                    <item><guid isPermaLink="false">cover</guid><title>Cover</title>
                    <description><![CDATA[<img src="https://preview.invalid/cover.png">
                    <img src="http://127.0.0.1/private.png">]]></description>
                    <enclosure url="https://preview.invalid/download" length="1" type="application/octet-stream"/>
                    </item></channel></rss>"#,
                )
            }),
        );
        axum::serve(feed, app)
            .await
            .expect("serve local RSS fixture");
    });

    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        reserve_address(),
        address,
        &token_file,
    ));
    let token = wait_for_token(&token_file, TOKEN_WAIT).await;
    let mut socket = connect_agent(address, &token).await;
    hello(&mut socket, 1).await;
    let snapshot = wait_snapshot(&mut socket, 2, RECOVERY_WAIT, daemon_connected).await;
    let created = rpc_call(
        &mut socket,
        100,
        method::DAEMON_RSS_CREATE_SOURCE,
        Some(json!({"url": format!("http://{feed_address}/feed.xml"), "autoDownload": false})),
    )
    .await;
    let source_id = created["result"]["sourceId"].as_str().expect("source ID");
    let refreshed = rpc_call(
        &mut socket,
        101,
        method::DAEMON_RSS_REFRESH_SOURCE,
        Some(json!({"sourceId": source_id})),
    )
    .await;
    assert_eq!(refreshed["result"]["ok"], true, "{refreshed}");
    let deadline = Instant::now() + RECOVERY_WAIT;
    let guid = loop {
        let items = rpc_call(
            &mut socket,
            102,
            method::DAEMON_RSS_GET_ITEMS,
            Some(json!({"sourceId": source_id})),
        )
        .await;
        let rows = items["result"].as_array().expect("RSS items result");
        if let Some(item) = rows.first() {
            assert_eq!(item["imageCount"], 2, "{item}");
            break item["guid"].as_str().expect("item GUID").to_owned();
        }
        assert!(Instant::now() < deadline, "RSS item was not persisted");
        tokio::time::sleep(Duration::from_millis(50)).await;
    };

    // Enable the proxy after fetching the fixture. Neither preview should reach the network.
    let revision = daemon_revision(&snapshot);
    let patched = rpc_call(
        &mut socket,
        103,
        method::DAEMON_CONFIG_PATCH,
        Some(json!({
            "expectedRevision": revision,
            "values": {"proxy_mode": "manual", "proxy_host": "127.0.0.1",
                       "proxy_port": feed_address.port().to_string(), "proxy_no_list": ""}
        })),
    )
    .await;
    assert_eq!(
        patched["result"]["revision"],
        json!(revision + 1),
        "{patched}"
    );
    let rpc = rpc_call(
        &mut socket,
        104,
        method::DAEMON_RSS_GET_IMAGE,
        Some(json!({"sourceId": source_id, "guid": guid, "index": 0})),
    )
    .await;
    assert_eq!(
        rpc["error"]["data"]["reason"], "rssImageProxyUnverifiable",
        "{rpc}"
    );

    let http = reqwest::Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(10))
        .build()
        .unwrap();
    for (index, status, marker) in [
        ("0", reqwest::StatusCode::FORBIDDEN, Some("1")),
        ("1", reqwest::StatusCode::BAD_GATEWAY, None),
    ] {
        let response = http
            .get(format!("http://{address}/api/web/rss-images"))
            .bearer_auth(&token)
            .query(&[
                ("sourceId", source_id),
                ("guid", guid.as_str()),
                ("index", index),
            ])
            .send()
            .await
            .expect("preview HTTP response");
        assert_eq!(response.status(), status, "image index {index}");
        assert_eq!(
            response
                .headers()
                .get("x-fluxdown-rss-image-proxy-unverifiable")
                .map(|value| value.to_str().unwrap()),
            marker,
            "image index {index}"
        );
    }

    drop(socket);
    terminate_child(stack.agent.as_mut().unwrap(), Duration::from_secs(10)).await;
    stack.agent = None;
    let daemon_pid = wait_for_daemon_pid(&pid_file, None, RECOVERY_WAIT).await;
    send_signal(daemon_pid, "TERM");
    wait_for_process_exit(daemon_pid, Duration::from_secs(10)).await;
    stack.daemon_cleaned = true;
    feed_task.abort();
    std::fs::remove_dir_all(short_home(&root)).expect("remove isolated agent HOME");
    std::fs::remove_dir_all(&root).expect("remove local stack data dir");
}

/// 完全退出（握手前 `system.shutdown`，即版本替换与托盘「退出」共用的路径）：daemon 先
/// 优雅退出，agent 随后以 `service-quit` 关闭 UI 连接并正常退出，且不再拉起 daemon。
#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn full_quit_stops_daemon_then_agent_and_tells_clients_not_to_reconnect() {
    assert_full_quit(false).await;
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn scheduled_quit_stops_daemon_then_agent_and_tells_clients_not_to_reconnect() {
    assert_full_quit(true).await;
}

async fn assert_full_quit(scheduled: bool) {
    let daemon_binary = PathBuf::from(
        std::env::var_os("FLUXDOWN_TEST_DAEMON_BIN").expect("FLUXDOWN_TEST_DAEMON_BIN is required"),
    );
    assert!(daemon_binary.is_file(), "daemon test binary does not exist");
    let root = std::env::temp_dir().join(format!(
        "fluxdown-local-stack-quit-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4()
    ));
    std::fs::create_dir_all(&root).expect("create local stack data dir");
    let daemon_pid_file = root.join("daemon.pid");
    let wrapper = create_daemon_wrapper(&root, &daemon_binary, &daemon_pid_file);
    let daemon_address = reserve_address();
    let agent_address = reserve_address();
    let agent_token_file = root.join("agent").join("agent.token");
    let mut stack = StackGuard::new(daemon_pid_file.clone());
    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        daemon_address,
        agent_address,
        &agent_token_file,
    ));
    let token = wait_for_token(&agent_token_file, TOKEN_WAIT).await;
    let mut client = connect_agent(agent_address, &token).await;
    hello(&mut client, 1).await;
    wait_snapshot(&mut client, 2, RECOVERY_WAIT, daemon_connected).await;
    let daemon_pid = wait_for_daemon_pid(&daemon_pid_file, None, RECOVERY_WAIT).await;

    if scheduled {
        let accepted = rpc_call(
            &mut client,
            3,
            fluxdown_protocol::method::AGENT_POWER_ARM,
            Some(json!({"delaySecs": 1, "action": "quit"})),
        )
        .await;
        assert_eq!(accepted["result"]["armed"], json!(true), "{accepted}");
    } else {
        let mut control = connect_agent(agent_address, &token).await;
        let accepted = rpc_call(
            &mut control,
            1,
            fluxdown_protocol::method::SYSTEM_SHUTDOWN,
            None,
        )
        .await;
        assert_eq!(accepted["result"]["ok"], json!(true), "{accepted}");
    }

    let close_reason = tokio::time::timeout(Duration::from_secs(30), async {
        loop {
            match client.next().await {
                Some(Ok(Message::Close(frame))) => {
                    return frame.map(|frame| frame.reason.to_string());
                }
                Some(Ok(_)) => {}
                Some(Err(_)) | None => return None,
            }
        }
    })
    .await
    .expect("agent closed the UI connection");
    assert_eq!(
        close_reason.as_deref(),
        Some(fluxdown_protocol::CLOSE_REASON_SERVICE_QUIT)
    );
    // The close frame is ordered after release of the daemon lease, not after PID reaping.
    let lease = std::fs::OpenOptions::new()
        .read(true)
        .write(true)
        .open(root.join("daemon.lock"))
        .expect("open the daemon lease file");
    lease
        .try_lock()
        .expect("daemon must release its lease before the agent closes UI connections");
    drop(lease);
    wait_for_process_exit(daemon_pid, Duration::from_secs(10)).await;

    let agent = stack.agent.as_mut().expect("agent child");
    let deadline = Instant::now() + Duration::from_secs(15);
    let status = loop {
        if let Some(status) = agent.try_wait().expect("wait for agent") {
            break status;
        }
        assert!(
            Instant::now() < deadline,
            "agent did not exit after full quit"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    };
    assert!(status.success(), "agent exited unsuccessfully: {status}");
    stack.agent = None;
    stack.daemon_cleaned = true;
    let respawned = std::fs::read_to_string(&daemon_pid_file)
        .ok()
        .and_then(|text| text.trim().parse::<u32>().ok());
    assert_eq!(
        respawned,
        Some(daemon_pid),
        "no daemon may be relaunched while quitting"
    );
    if let Err(error) = std::fs::remove_dir_all(&root) {
        tracing::warn!(path = %root.display(), %error, "local stack test cleanup failed");
    }
    let home = short_home(&root);
    if let Err(error) = std::fs::remove_dir_all(&home) {
        tracing::warn!(path = %home.display(), %error, "isolated agent HOME cleanup failed");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 2)]
async fn cloud_observer_counts_only_matching_product_methods_and_paths() {
    let observer = CloudObserver::start().await;
    for (method, path) in [
        ("POST", "/api/v1/notifications/events?probe=1"),
        ("PATCH", "/api/v1/devices/current?probe=1"),
        ("GET", "/api/v1/sync/events?probe=1"),
        ("PUT", "/api/v1/sync/items?probe=1"),
        ("GET", "/api/v1/plans/catalog?probe=1"),
        ("GET", "/api/v1/devices/current?probe=1"),
        ("POST", "/api/v1/sync/events?probe=1"),
        ("GET", "/api/v1/sync/items?probe=1"),
        ("GET", "/api/v1/tasks/remote?probe=1"),
        ("POST", "/api/v1/tasks/dispatch?probe=1"),
        ("POST", "/api/v1/tasks/commands?probe=1"),
        ("POST", "/api/v1/tasks/t1/command?probe=1"),
        ("POST", "/api/v1/tasks/t1/status?probe=1"),
        ("POST", "/api/v1/tasks/progress?probe=1"),
        ("POST", "/api/v1/tasks/presence?probe=1"),
        ("GET", "/api/v1/tasks/events?probe=1"),
        ("GET", "/api/v1/tasks/ws?probe=1"),
        ("GET", "/api/v1/offline/visibility?probe=1"),
    ] {
        let response = observer.raw_product_request(method, path).await;
        if path.starts_with("/api/v1/notifications/") {
            assert!(
                response.starts_with("HTTP/1.1 200 OK"),
                "unexpected observer response for {method} {path}: {response}"
            );
        } else {
            assert!(
                response.starts_with("HTTP/1.1 404 Not Found"),
                "unexpected observer response for {method} {path}: {response}"
            );
        }
    }
    assert_eq!(observer.control_hits(), 0);
    assert_eq!(observer.product_hits(), 18);
    assert_eq!(observer.notification_hits(), 1);
    assert_eq!(observer.device_patch_hits(), 1);
    assert_eq!(observer.sync_events_hits(), 1);
    assert_eq!(observer.sync_items_hits(), 1);
    assert_eq!(observer.plan_catalog_hits(), 1);
    assert_eq!(observer.remote_rest_hits(), 7);
    assert_eq!(observer.remote_sse_hits(), 1);
    assert_eq!(observer.remote_ws_hits(), 1);
    assert_eq!(observer.offline_hits(), 1);
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart() {
    let daemon_binary = PathBuf::from(
        std::env::var_os("FLUXDOWN_TEST_DAEMON_BIN").expect("FLUXDOWN_TEST_DAEMON_BIN is required"),
    );
    assert!(
        daemon_binary.is_absolute() && daemon_binary.is_file(),
        "daemon test binary must be an absolute existing file"
    );

    let observer = CloudObserver::start().await;
    observer
        .control("POST", "/api/v1/notifications/events?probe=1")
        .await;
    observer
        .control("PATCH", "/api/v1/devices/current?probe=1")
        .await;
    observer.control("GET", "/api/v1/sync/events?probe=1").await;
    observer.control("PUT", "/api/v1/sync/items?probe=1").await;
    assert_eq!(observer.control_hits(), 4);
    assert_eq!(observer.product_hits(), 0);
    assert_eq!(observer.notification_hits(), 0);
    assert_eq!(observer.device_patch_hits(), 0);
    assert_eq!(observer.sync_events_hits(), 0);
    assert_eq!(observer.sync_items_hits(), 0);
    assert_eq!(observer.plan_catalog_hits(), 0);
    assert_eq!(observer.remote_rest_hits(), 0);
    assert_eq!(observer.remote_sse_hits(), 0);
    assert_eq!(observer.remote_ws_hits(), 0);
    assert_eq!(observer.offline_hits(), 0);

    let root = std::env::temp_dir().join(format!(
        "fluxdown-legacy-cloud-notify-stack-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4()
    ));
    std::fs::create_dir_all(&root).expect("create legacy stack root");
    let daemon_pid_file = root.join("daemon.pid");
    let wrapper = create_daemon_wrapper(&root, &daemon_binary, &daemon_pid_file);
    let daemon_address = reserve_address();
    let agent_address = reserve_address();
    let agent_token_file = root.join("agent").join("agent.token");
    let observer_url = observer.base_url();
    seed_legacy_cloud_notify_state(&root, &observer_url);
    let mut stack = StackGuard::new(daemon_pid_file.clone());

    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        daemon_address,
        agent_address,
        &agent_token_file,
    ));
    let token = wait_for_token(&agent_token_file, TOKEN_WAIT).await;
    let mut client = connect_agent(agent_address, &token).await;
    hello(&mut client, 1).await;
    let initial = wait_snapshot(&mut client, 2, RECOVERY_WAIT, |snapshot| {
        daemon_connected(snapshot)
    })
    .await;
    let daemon_pid = wait_for_daemon_pid(&daemon_pid_file, None, RECOVERY_WAIT).await;
    assert!(
        !has_corrupt_state_backup(&root),
        "legacy cloudNotify state must load without corrupt-state quarantine"
    );
    assert_eq!(initial["body"]["snapshot"]["preferences"]["revision"], 5);
    assert_eq!(
        initial["body"]["snapshot"]["preferences"]["values"]["legacy.keep"],
        json!("yes")
    );
    assert!(initial["body"]["snapshot"].get("sync").is_none());
    assert_eq!(
        observer.product_hits(),
        0,
        "startup must not issue product cloud requests"
    );

    // Independent control through the loaded agent CloudClient (not a direct socket/control header):
    // `agent.pluginFavorite.list` uses a read-only public endpoint and must use the persisted loopback override.
    let endpoint = rpc_call(
        &mut client,
        90,
        fluxdown_protocol::method::AGENT_CLOUD_ENDPOINT_GET,
        Some(json!({})),
    )
    .await;
    assert_eq!(
        endpoint["result"]["baseUrl"],
        json!(observer_url),
        "{endpoint}"
    );
    let favorite_control = rpc_call(
        &mut client,
        91,
        fluxdown_protocol::method::AGENT_PLUGIN_FAVORITE_LIST,
        Some(json!({})),
    )
    .await;
    let favorite_deadline = Instant::now() + RECOVERY_WAIT;
    while observer.plugin_favorites_hits() == 0 {
        assert!(
            Instant::now() < favorite_deadline,
            "agent.pluginFavorite.list did not reach the loopback observer: {favorite_control}"
        );
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
    assert_eq!(observer.plugin_favorites_hits(), 1, "{favorite_control}");
    assert_eq!(observer.plan_catalog_hits(), 0, "{favorite_control}");
    assert_eq!(observer.product_hits(), 1, "{favorite_control}");

    let changed_dir = root.join("changed-save-dir");
    std::fs::create_dir_all(&changed_dir).expect("create changed save dir");
    let changed_text = changed_dir.display().to_string();
    let revision = daemon_revision(&initial);
    let patched = rpc_call(
        &mut client,
        100,
        fluxdown_protocol::method::DAEMON_CONFIG_PATCH,
        Some(json!({
            "expectedRevision": revision,
            "values": { "default_save_dir": changed_text.clone() }
        })),
    )
    .await;
    assert_eq!(
        patched["result"]["revision"],
        json!(revision + 1),
        "{patched}"
    );
    wait_snapshot(&mut client, 101, RECOVERY_WAIT, |snapshot| {
        daemon_config_value(snapshot, "default_save_dir") == Some(changed_text.as_str())
    })
    .await;
    observer.assert_only_plugin_favorites_product_hits();

    let files = LoopbackFileServer::start().await;
    let created = rpc_call(
        &mut client,
        102,
        fluxdown_protocol::method::DAEMON_TASK_CREATE,
        Some(json!({
            "request": { "url": files.url("local.bin"), "fileName": "local.bin" }
        })),
    )
    .await;
    let task_id = created["result"]["taskId"]
        .as_str()
        .unwrap_or_else(|| panic!("local task create failed: {created}"))
        .to_owned();
    assert!(!task_id.is_empty());
    let downloaded = wait_for_local_file(&changed_dir.join("local.bin"), TOKEN_WAIT).await;
    assert_local_file(&downloaded);
    let paused = rpc_call(
        &mut client,
        103,
        fluxdown_protocol::method::DAEMON_TASK_CREATE,
        Some(json!({
            "request": {
                "url": files.url("local.bin"),
                "fileName": "paused.bin",
                "startPaused": true
            }
        })),
    )
    .await;
    let paused_id = paused["result"]["taskId"]
        .as_str()
        .unwrap_or_else(|| panic!("paused local task create failed: {paused}"))
        .to_owned();
    rpc_call(
        &mut client,
        104,
        fluxdown_protocol::method::DAEMON_TASK_PAUSE,
        Some(json!({ "taskId": paused_id })),
    )
    .await;
    rpc_call(
        &mut client,
        105,
        fluxdown_protocol::method::DAEMON_TASK_RESUME,
        Some(json!({ "taskId": paused_id })),
    )
    .await;
    let paused_downloaded = wait_for_local_file(&changed_dir.join("paused.bin"), TOKEN_WAIT).await;
    assert_local_file(&paused_downloaded);
    tokio::time::sleep(Duration::from_millis(700)).await;
    observer.assert_only_plugin_favorites_product_hits();

    drop(client);
    terminate_child(
        stack.agent.as_mut().expect("agent child"),
        Duration::from_secs(10),
    )
    .await;
    stack.agent = None;
    assert!(
        process_exists(daemon_pid),
        "daemon must outlive the gateway during restart"
    );

    stack.agent = Some(spawn_agent(
        &root,
        &wrapper,
        daemon_address,
        agent_address,
        &agent_token_file,
    ));
    let mut restarted = connect_agent(agent_address, &token).await;
    hello(&mut restarted, 200).await;
    let restored = wait_snapshot(&mut restarted, 201, RECOVERY_WAIT, |snapshot| {
        daemon_connected(snapshot)
            && daemon_config_value(snapshot, "default_save_dir") == Some(changed_text.as_str())
    })
    .await;
    assert_eq!(
        daemon_config_value(&restored, "default_save_dir"),
        Some(changed_text.as_str())
    );
    assert_eq!(restored["body"]["snapshot"]["preferences"]["revision"], 5);
    assert_eq!(
        restored["body"]["snapshot"]["preferences"]["values"]["legacy.keep"],
        json!("yes")
    );
    assert!(restored["body"]["snapshot"].get("sync").is_none());
    assert_eq!(
        std::fs::read(changed_dir.join("local.bin")).expect("restarted save file"),
        downloaded
    );
    assert_eq!(
        std::fs::read(changed_dir.join("paused.bin")).expect("restarted paused save file"),
        paused_downloaded
    );
    let persisted: Value = serde_json::from_slice(
        &std::fs::read(root.join("agent").join("agent-state.json"))
            .expect("read migrated legacy state"),
    )
    .expect("decode migrated legacy state");
    for key in ["offlineBindings", "accountStash", "accountUid"] {
        assert!(persisted.get(key).is_none(), "{key}");
    }
    observer.assert_only_plugin_favorites_product_hits();

    drop(restarted);
    terminate_child(
        stack.agent.as_mut().expect("restarted agent"),
        Duration::from_secs(10),
    )
    .await;
    stack.agent = None;
    assert!(process_exists(daemon_pid));
    assert_eq!(observer.control_hits(), 4);
    observer.assert_only_plugin_favorites_product_hits();

    send_signal(daemon_pid, "TERM");
    wait_for_process_exit(daemon_pid, Duration::from_secs(10)).await;
    stack.daemon_cleaned = true;
    if let Err(error) = std::fs::remove_dir_all(&root) {
        tracing::warn!(path = %root.display(), %error, "legacy stack cleanup failed");
    }
    let home = short_home(&root);
    if let Err(error) = std::fs::remove_dir_all(&home) {
        tracing::warn!(path = %home.display(), %error, "legacy stack HOME cleanup failed");
    }
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
#[ignore = "requires FLUXDOWN_TEST_DAEMON_BIN=<absolute fluxdownd path>"]
async fn legacy_sync_account_state_preserves_preferences_without_sync_requests() {
    let daemon_binary = PathBuf::from(
        std::env::var_os("FLUXDOWN_TEST_DAEMON_BIN").expect("FLUXDOWN_TEST_DAEMON_BIN is required"),
    );
    assert!(daemon_binary.is_absolute() && daemon_binary.is_file());

    let observer = CloudObserver::start().await;
    let root = std::env::temp_dir().join(format!(
        "fluxdown-legacy-sync-account-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4()
    ));
    std::fs::create_dir_all(&root).expect("create legacy sync account root");
    let daemon_pid_file = root.join("daemon.pid");
    let wrapper = create_daemon_wrapper(&root, &daemon_binary, &daemon_pid_file);
    let daemon_address = reserve_address();
    let agent_address = reserve_address();
    let agent_token_file = root.join("agent").join("agent.token");
    let observer_url = observer.base_url();
    seed_legacy_sync_account_state(&root, &observer_url);
    let mut stack = StackGuard::new(daemon_pid_file.clone());
    let mut expected_revision = 5_u64;
    let mut daemon_pid = None;

    for restart in 0..3 {
        stack.agent = Some(spawn_agent(
            &root,
            &wrapper,
            daemon_address,
            agent_address,
            &agent_token_file,
        ));
        let token = wait_for_token(&agent_token_file, TOKEN_WAIT).await;
        let mut client = connect_agent(agent_address, &token).await;
        let base_id = 1 + i64::from(restart) * 100;
        hello(&mut client, base_id).await;
        let snapshot = wait_snapshot(&mut client, base_id + 1, RECOVERY_WAIT, |snapshot| {
            daemon_connected(snapshot)
                && snapshot["body"]["snapshot"]["preferences"]["revision"]
                    == json!(expected_revision)
        })
        .await;
        assert!(!has_corrupt_state_backup(&root));
        assert_eq!(
            snapshot["body"]["snapshot"]["preferences"]["values"]["legacy.keep"],
            json!("yes")
        );
        assert_eq!(
            snapshot["body"]["snapshot"]["session"]["user"]["id"],
            json!("legacy-account")
        );
        assert!(snapshot["body"]["snapshot"].get("sync").is_none());
        observer.assert_no_legacy_sync_endpoints();
        if restart == 0 {
            let patched = rpc_call(
                &mut client,
                base_id + 2,
                fluxdown_protocol::method::AGENT_PREFERENCES_PATCH,
                Some(json!({
                    "values": { "desktop.app_icon": "builtin:bolt" },
                    "sync": true
                })),
            )
            .await;
            assert_eq!(patched["result"]["revision"], 6, "{patched}");
            wait_snapshot(&mut client, base_id + 3, RECOVERY_WAIT, |snapshot| {
                snapshot["body"]["snapshot"]["preferences"]["revision"] == 6
                    && snapshot["body"]["snapshot"]["preferences"]["values"]["desktop.app_icon"]
                        == json!("builtin:bolt")
            })
            .await;
            expected_revision = 6;
            daemon_pid = Some(wait_for_daemon_pid(&daemon_pid_file, None, RECOVERY_WAIT).await);
        }
        observer.assert_no_legacy_sync_endpoints();
        drop(client);
        terminate_child(
            stack.agent.as_mut().expect("legacy sync account agent"),
            Duration::from_secs(10),
        )
        .await;
        stack.agent = None;
        let persisted: Value = serde_json::from_slice(
            &std::fs::read(root.join("agent").join("agent-state.json"))
                .expect("read persisted legacy sync account state"),
        )
        .expect("decode persisted legacy sync account state");
        assert!(persisted.get("syncEntries").is_none());
        assert!(persisted.get("syncCollections").is_none());
        for key in ["offlineBindings", "accountStash", "accountUid"] {
            assert!(persisted.get(key).is_none(), "{key}");
        }
        assert_eq!(
            persisted["preferences"]["values"]["legacy.keep"],
            json!("yes")
        );
        observer.assert_no_legacy_sync_endpoints();
    }

    let daemon_pid = daemon_pid.expect("daemon pid from initial sync account start");
    send_signal(daemon_pid, "TERM");
    wait_for_process_exit(daemon_pid, Duration::from_secs(10)).await;
    stack.daemon_cleaned = true;
    if let Err(error) = std::fs::remove_dir_all(&root) {
        tracing::warn!(path = %root.display(), %error, "legacy sync account cleanup failed");
    }
    let home = short_home(&root);
    if let Err(error) = std::fs::remove_dir_all(&home) {
        tracing::warn!(path = %home.display(), %error, "legacy sync account HOME cleanup failed");
    }
}

struct StackGuard {
    agent: Option<Child>,
    daemon_pid_file: PathBuf,
    daemon_cleaned: bool,
}

impl StackGuard {
    fn new(daemon_pid_file: PathBuf) -> Self {
        Self {
            agent: None,
            daemon_pid_file,
            daemon_cleaned: false,
        }
    }
}

impl Drop for StackGuard {
    fn drop(&mut self) {
        if let Some(agent) = self.agent.as_mut() {
            match agent.try_wait() {
                Ok(Some(status)) => tracing::debug!(%status, "local stack agent already exited"),
                result => {
                    if let Err(error) = result {
                        tracing::warn!(%error, "could not inspect local stack agent during cleanup");
                    }
                    match agent.kill() {
                        Ok(()) => {
                            if let Err(error) = agent.wait() {
                                tracing::warn!(%error, "could not reap local stack agent during cleanup");
                            }
                        }
                        Err(error) => {
                            tracing::warn!(%error, "could not stop local stack agent during cleanup")
                        }
                    }
                }
            }
        }
        if self.daemon_cleaned {
            return;
        }
        let text = match std::fs::read_to_string(&self.daemon_pid_file) {
            Ok(text) => text,
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => return,
            Err(error) => {
                tracing::warn!(path = %self.daemon_pid_file.display(), %error, "could not read local stack daemon PID during cleanup");
                return;
            }
        };
        let pid = match text.trim().parse::<u32>() {
            Ok(pid) => pid,
            Err(error) => {
                tracing::warn!(%error, "invalid local stack daemon PID during cleanup");
                return;
            }
        };
        if !process_exists(pid) {
            tracing::debug!(pid, "local stack daemon already exited");
            return;
        }
        match Command::new("kill")
            .args(["-KILL", &pid.to_string()])
            .status()
        {
            Ok(status) if status.success() => {
                tracing::debug!(pid, "stopped local stack daemon during cleanup")
            }
            Ok(status) => {
                tracing::warn!(pid, %status, "could not stop local stack daemon during cleanup")
            }
            Err(error) => {
                tracing::warn!(pid, %error, "could not run local stack daemon cleanup command")
            }
        }
    }
}

fn create_daemon_wrapper(root: &Path, daemon: &Path, pid_file: &Path) -> PathBuf {
    let wrapper = root.join("fluxdownd-test-wrapper.sh");
    let script = format!(
        "#!/bin/sh\nprintf '%s\\n' \"$$\" > '{}'\nexec '{}' \"$@\"\n",
        pid_file.display(),
        daemon.display()
    );
    std::fs::write(&wrapper, script).expect("write daemon wrapper");
    let mut permissions = std::fs::metadata(&wrapper)
        .expect("daemon wrapper metadata")
        .permissions();
    permissions.set_mode(0o755);
    std::fs::set_permissions(&wrapper, permissions).expect("make daemon wrapper executable");
    wrapper
}

fn spawn_agent(
    root: &Path,
    daemon_wrapper: &Path,
    daemon_address: std::net::SocketAddr,
    agent_address: std::net::SocketAddr,
    agent_token_file: &Path,
) -> Child {
    // NMH 套接字与自启条目按 HOME 推导：隔离到短路径（Unix 套接字路径上限约 104 字节），
    // 避免与本机正在运行的 agent 冲突。
    let home = short_home(root);
    std::fs::create_dir_all(&home).expect("create isolated agent HOME");
    Command::new(env!("CARGO_BIN_EXE_fluxdown-agent"))
        .env("HOME", home)
        .env("FLUXDOWN_DATA_DIR", root)
        .env("FLUXDOWN_AGENT_DATA_DIR", root.join("agent"))
        .env("FLUXDOWN_AGENT_TOKEN_FILE", agent_token_file)
        .env("FLUXDOWN_DAEMON_TOKEN_FILE", root.join("daemon.token"))
        .env("FLUXDOWN_DAEMON_BIN", daemon_wrapper)
        .env("FLUXDOWN_DAEMON_BIND", daemon_address.to_string())
        .env("FLUXDOWN_DAEMON_URL", format!("ws://{daemon_address}/rpc"))
        .env("FLUXDOWN_AGENT_BIND", agent_address.to_string())
        .env_remove("FLUXDOWN_DATABASE_URL")
        .env_remove("FLUXDOWN_SHUTDOWN_DRY_RUN")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit())
        .spawn()
        .expect("spawn fluxdown-agent")
}

fn short_home(root: &Path) -> PathBuf {
    let name = root
        .file_name()
        .map(|name| name.to_string_lossy().into_owned())
        .unwrap_or_default();
    let suffix = &name[name.len().saturating_sub(12)..];
    PathBuf::from("/tmp").join(format!("fdh-{suffix}"))
}

fn reserve_address() -> std::net::SocketAddr {
    let listener = std::net::TcpListener::bind("127.0.0.1:0").expect("reserve stack port");
    let address = listener.local_addr().expect("reserved stack address");
    drop(listener);
    address
}

async fn wait_for_token(path: &Path, timeout: Duration) -> String {
    let deadline = Instant::now() + timeout;
    loop {
        if let Ok(token) = tokio::fs::read_to_string(path).await
            && !token.trim().is_empty()
        {
            return token.trim().to_owned();
        }
        assert!(Instant::now() < deadline, "agent token was not created");
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
}

async fn wait_for_daemon_pid(path: &Path, previous: Option<u32>, timeout: Duration) -> u32 {
    let deadline = Instant::now() + timeout;
    loop {
        if let Ok(text) = tokio::fs::read_to_string(path).await
            && let Ok(pid) = text.trim().parse::<u32>()
            && previous != Some(pid)
            && process_exists(pid)
        {
            return pid;
        }
        assert!(
            Instant::now() < deadline,
            "daemon PID did not change in time"
        );
        tokio::time::sleep(Duration::from_millis(25)).await;
    }
}

async fn connect_agent(address: std::net::SocketAddr, token: &str) -> Socket {
    let deadline = Instant::now() + TOKEN_WAIT;
    loop {
        let mut request = format!("ws://{address}/rpc")
            .into_client_request()
            .expect("agent WebSocket request");
        request.headers_mut().insert(
            header::AUTHORIZATION,
            HeaderValue::from_str(&format!("Bearer {token}")).expect("agent authorization header"),
        );
        match tokio_tungstenite::connect_async(request).await {
            Ok((socket, _)) => return socket,
            Err(_) if Instant::now() < deadline => {
                tokio::time::sleep(Duration::from_millis(50)).await;
            }
            Err(error) => panic!("agent gateway did not accept WebSocket: {error:#}"),
        }
    }
}

async fn hello(socket: &mut Socket, id: i64) {
    let response = rpc_call(
        socket,
        id,
        fluxdown_protocol::method::SYSTEM_HELLO,
        Some(json!({
            "clientName": "local-stack-recovery-test",
            "clientVersion": "test",
            "minProtocolVersion": fluxdown_protocol::MIN_PROTOCOL_VERSION,
            "maxProtocolVersion": fluxdown_protocol::PROTOCOL_VERSION,
            "requestedRole": "agent",
            "capabilities": [fluxdown_protocol::method::CAPABILITY_CLIENT_SELECTIONS]
        })),
    )
    .await;
    assert_eq!(response["result"]["role"], json!("agent"));
}

async fn wait_snapshot(
    socket: &mut Socket,
    mut id: i64,
    timeout: Duration,
    predicate: impl Fn(&Value) -> bool,
) -> Value {
    let deadline = Instant::now() + timeout;
    loop {
        let response = rpc_call(socket, id, fluxdown_protocol::method::SYSTEM_SNAPSHOT, None).await;
        let snapshot = &response["result"];
        if predicate(snapshot) {
            return snapshot.clone();
        }
        assert!(
            Instant::now() < deadline,
            "snapshot predicate timed out: {snapshot}"
        );
        id = id.saturating_add(1);
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
}

async fn rpc_call(socket: &mut Socket, id: i64, method: &str, params: Option<Value>) -> Value {
    let request = json!({
        "jsonrpc": "2.0",
        "id": id,
        "method": method,
        "params": params
    });
    socket
        .send(Message::Text(request.to_string().into()))
        .await
        .expect("send agent RPC");
    loop {
        let message = tokio::time::timeout(Duration::from_secs(10), socket.next())
            .await
            .expect("agent RPC response timeout")
            .expect("agent WebSocket closed")
            .expect("read agent WebSocket message");
        match message {
            Message::Text(text) => {
                let value: Value = serde_json::from_str(&text).expect("agent JSON frame");
                if value.get("id").and_then(Value::as_i64) == Some(id) {
                    return value;
                }
            }
            Message::Ping(payload) => socket
                .send(Message::Pong(payload))
                .await
                .expect("send agent pong"),
            Message::Close(frame) => panic!("agent WebSocket closed: {frame:?}"),
            _ => {}
        }
    }
}

fn daemon_connected(snapshot: &Value) -> bool {
    snapshot["body"]["snapshot"]["daemonConnected"]
        .as_bool()
        .unwrap_or(false)
}

fn daemon_revision(snapshot: &Value) -> u64 {
    snapshot["body"]["snapshot"]["daemon"]["config"]["revision"]
        .as_u64()
        .expect("daemon config revision")
}

fn daemon_config_value<'a>(snapshot: &'a Value, key: &str) -> Option<&'a str> {
    snapshot["body"]["snapshot"]["daemon"]["config"]["values"][key].as_str()
}

fn send_signal(pid: u32, signal: &str) {
    let status = Command::new("kill")
        .args([format!("-{signal}"), pid.to_string()])
        .status()
        .expect("send process signal");
    assert!(status.success(), "kill -{signal} {pid} failed: {status}");
}

fn process_exists(pid: u32) -> bool {
    Command::new("kill")
        .args(["-0", &pid.to_string()])
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .is_ok_and(|status| status.success())
}

async fn terminate_child(child: &mut Child, timeout: Duration) {
    send_signal(child.id(), "TERM");
    let deadline = Instant::now() + timeout;
    loop {
        if let Some(status) = child.try_wait().expect("wait for agent") {
            assert!(status.success(), "agent exited unsuccessfully: {status}");
            return;
        }
        assert!(Instant::now() < deadline, "agent did not stop in time");
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

async fn wait_for_process_exit(pid: u32, timeout: Duration) {
    let deadline = Instant::now() + timeout;
    while process_exists(pid) {
        assert!(
            Instant::now() < deadline,
            "process {pid} did not stop in time"
        );
        tokio::time::sleep(Duration::from_millis(20)).await;
    }
}

const FILE_LEN: u64 = 256 * 1024;

fn byte_at(offset: u64) -> u8 {
    offset.wrapping_mul(31).wrapping_add(7).to_le_bytes()[0]
}

fn legacy_agent_state_fixture(observer_url: &str, with_account: bool) -> Value {
    let mut fixture = json!({
        "deviceId": if with_account {
            "legacy-sync-account-device"
        } else {
            "legacy-cloud-notify-device"
        },
        "deviceName": if with_account {
            "Legacy Sync Account Device"
        } else {
            "Legacy Notify Device"
        },
        "platform": "linux",
        "preferences": {
            "revision": 5,
            "values": {
                "appearance.theme_mode": "dark",
                "desktop.app_icon": "builtin:bolt",
                "legacy.keep": "yes"
            }
        },
        "cloudNotify": {
            "reporting": true,
            "includeUrl": true,
            "includeSaveDir": true
        },
        "sync": {
            "enabled": true,
            "revision": 9,
            "dirtyKeys": ["appearance.theme_mode"],
            "lastError": "legacy",
            "lastErrorReason": null,
            "connected": true,
            "halted": false,
            "lastSyncedAtUnixMs": 123,
            "localOnlyKeys": [],
            "outdatedDevices": [],
            "newerAppVersion": null,
            "pendingCount": 1
        },
        "syncEntries": {
            "appearance.theme_mode": {
                "value": "dark",
                "version": 3,
                "dirty": true,
                "deleted": false,
                "editedAtMs": 123,
                "lastDevice": "legacy-other"
            }
        },
        "syncPulled": false,
        "syncResetFrom": 4,
        "accountUid": if with_account { Some("legacy-account") } else { None },
        "remoteTasks": [{ "id": "legacy-remote", "url": "https://example.com/legacy" }],
        "remoteBindings": { "remote-1": "task-1" },
        "offlineBindings": {
            "legacy-local": { "taskId": "cloud-1", "fileIdx": 0 }
        },
        "accountStash": {
            "legacy-other": {
                "remoteBindings": { "remote-2": "task-2" },
                "offlineBindings": {
                    "legacy-other-local": { "taskId": "cloud-2", "fileIdx": 1 }
                }
            }
        },
        "syncStash": {
            "legacy-other": {
                "revision": 3,
                "entries": {},
                "pulled": true,
                "remoteBindings": { "remote-1": "task-1" },
                "offlineBindings": {},
                "collections": {}
            }
        },
        "syncUserDisabled": false,
        "syncChoices": { "appearance.theme_mode": true },
        "syncAckGeneration": 2,
        "syncChoicesMigrated": true,
        "syncDaemonShadow": { "appearance.theme_mode": "dark" },
        "syncDataEpoch": "legacy-epoch",
        "collectionPolicies": {
            "rss.sources": {
                "incoming": "ask",
                "deletes": "keep",
                "rssAutoDownload": false,
                "syncCredentials": true
            }
        },
        "syncUrlSafe": ["rss.sources:legacy-feed"],
        "syncCollections": {
            "members": {
                "rss.sources:legacy-feed": {
                    "shadow": {},
                    "adoptNext": false,
                    "appliedVersion": 2
                }
            },
            "pending": [
                {
                    "id": "pending-legacy",
                    "kind": "credentials",
                    "key": "rss.sources:legacy-feed",
                    "label": "Legacy feed",
                    "missingFields": ["url"],
                    "fields": { "name": "Legacy" },
                    "members": [],
                    "memberKeys": [],
                    "outbound": false,
                    "sourceDevice": "legacy-other",
                    "wire": { "url": "http://127.0.0.1/legacy" }
                }
            ],
            "history": [
                {
                    "id": "history-legacy",
                    "key": "appearance.theme_mode",
                    "label": "Theme",
                    "change": "changed",
                    "deviceName": "legacy-other",
                    "atUnixMs": 123,
                    "revertible": true,
                    "previous": "light"
                }
            ],
            "dataEpoch": "legacy-epoch",
            "keepLocal": []
        },
        "cloudBaseUrlOverride": observer_url
    });
    if with_account {
        fixture["credentials"] = json!({
            "accessToken": "legacy-access-token-not-secret",
            "refreshToken": "legacy-refresh-token-not-secret",
            "expiresAtUnix": 4102444800_u64,
            "issuer": observer_url,
            "session": {
                "user": {
                    "id": "legacy-account",
                    "email": "legacy@example.invalid",
                    "lastLoginAt": null,
                    "originId": null,
                    "membershipOrdinal": null
                },
                "entitlements": {},
                "currentPlan": null,
                "device": {
                    "id": "legacy-row",
                    "deviceId": "legacy-sync-account-device"
                },
                "activeSubscription": null
            }
        });
    }
    fixture
}

fn write_legacy_agent_state(root: &Path, observer_url: &str, with_account: bool) {
    let agent_dir = root.join("agent");
    std::fs::create_dir_all(&agent_dir).expect("create legacy agent state dir");
    let fixture = legacy_agent_state_fixture(observer_url, with_account);
    std::fs::write(
        agent_dir.join("agent-state.json"),
        serde_json::to_vec_pretty(&fixture).expect("encode legacy agent state"),
    )
    .expect("write legacy agent state");
}

fn seed_legacy_cloud_notify_state(root: &Path, observer_url: &str) {
    write_legacy_agent_state(root, observer_url, false);
}

fn seed_legacy_sync_account_state(root: &Path, observer_url: &str) {
    write_legacy_agent_state(root, observer_url, true);
}

fn has_corrupt_state_backup(root: &Path) -> bool {
    std::fs::read_dir(root.join("agent"))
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

async fn wait_for_local_file(path: &Path, timeout: Duration) -> Vec<u8> {
    let deadline = Instant::now() + timeout;
    loop {
        if let Ok(bytes) = tokio::fs::read(path).await
            && bytes.len() == usize::try_from(FILE_LEN).expect("file length")
        {
            return bytes;
        }
        assert!(
            Instant::now() < deadline,
            "local download did not complete at {}",
            path.display()
        );
        tokio::time::sleep(Duration::from_millis(50)).await;
    }
}

fn assert_local_file(bytes: &[u8]) {
    assert_eq!(bytes.len(), usize::try_from(FILE_LEN).expect("file length"));
    assert!(
        bytes
            .iter()
            .enumerate()
            .all(|(offset, byte)| *byte == byte_at(offset as u64)),
        "downloaded bytes differ from loopback source"
    );
}

async fn read_http_head(stream: &mut TcpStream) -> std::io::Result<String> {
    let mut buffer = Vec::new();
    let mut chunk = [0_u8; 4096];
    loop {
        if let Some(position) = buffer.windows(4).position(|window| window == b"\r\n\r\n") {
            buffer.truncate(position + 4);
            return Ok(String::from_utf8_lossy(&buffer).into_owned());
        }
        let read = stream.read(&mut chunk).await?;
        if read == 0 || buffer.len() > 64 * 1024 {
            return Ok(String::from_utf8_lossy(&buffer).into_owned());
        }
        buffer.extend_from_slice(&chunk[..read]);
    }
}

fn http_header(head: &str, wanted: &str) -> Option<String> {
    head.lines().find_map(|line| {
        let (name, value) = line.split_once(':')?;
        name.trim()
            .eq_ignore_ascii_case(wanted)
            .then(|| value.trim().to_owned())
    })
}

struct LoopbackFileServer {
    addr: std::net::SocketAddr,
    task: tokio::task::JoinHandle<()>,
}

impl LoopbackFileServer {
    async fn start() -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").await.expect("bind files");
        let addr = listener.local_addr().expect("files addr");
        let task = tokio::spawn(async move {
            loop {
                let Ok((stream, _)) = listener.accept().await else {
                    return;
                };
                tokio::spawn(async move {
                    if let Err(error) = serve_loopback_file(stream).await {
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

impl Drop for LoopbackFileServer {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve_loopback_file(mut stream: TcpStream) -> std::io::Result<()> {
    let head = read_http_head(&mut stream).await?;
    let mut parts = head.lines().next().unwrap_or_default().split_whitespace();
    let method = parts.next().unwrap_or_default().to_owned();
    let path = parts.next().unwrap_or_default().to_owned();
    if path != "/local.bin" {
        return stream
            .write_all(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            .await;
    }
    let range = http_header(&head, "range").and_then(|value| {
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
struct ObserverCounts {
    control: AtomicUsize,
    product: AtomicUsize,
    notification: AtomicUsize,
    device_patch: AtomicUsize,
    sync_events: AtomicUsize,
    sync_items: AtomicUsize,
    plan_catalog: AtomicUsize,
    plugin_favorites: AtomicUsize,
    remote_rest: AtomicUsize,
    remote_sse: AtomicUsize,
    remote_ws: AtomicUsize,
    offline: AtomicUsize,
}

struct CloudObserver {
    addr: std::net::SocketAddr,
    counts: Arc<ObserverCounts>,
    task: tokio::task::JoinHandle<()>,
}

impl CloudObserver {
    async fn start() -> Self {
        let listener = TcpListener::bind("127.0.0.1:0")
            .await
            .expect("bind cloud observer");
        let addr = listener.local_addr().expect("cloud observer addr");
        let counts = Arc::new(ObserverCounts::default());
        let shared = counts.clone();
        let task = tokio::spawn(async move {
            loop {
                let Ok((stream, _)) = listener.accept().await else {
                    return;
                };
                let counts = shared.clone();
                tokio::spawn(async move {
                    if let Err(error) = serve_cloud_observer(stream, &counts).await {
                        eprintln!("cloud observer connection ended: {error}");
                    }
                });
            }
        });
        Self { addr, counts, task }
    }

    fn base_url(&self) -> String {
        format!("http://{}", self.addr)
    }

    async fn control(&self, method: &str, path: &str) {
        let mut stream = TcpStream::connect(self.addr)
            .await
            .expect("connect cloud observer control");
        let request = format!(
            "{method} {path} HTTP/1.1\r\nHost: {}\r\nX-Fluxdown-Test-Control: 1\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{{}}",
            self.addr
        );
        stream
            .write_all(request.as_bytes())
            .await
            .expect("write cloud observer control");
        let mut response = Vec::new();
        stream
            .read_to_end(&mut response)
            .await
            .expect("read cloud observer control");
        assert!(
            String::from_utf8_lossy(&response).starts_with("HTTP/1.1 200 OK"),
            "cloud observer control failed: {}",
            String::from_utf8_lossy(&response)
        );
    }

    async fn raw_product_request(&self, method: &str, path: &str) -> String {
        let mut stream = TcpStream::connect(self.addr)
            .await
            .expect("connect cloud observer product probe");
        let request = format!(
            "{method} {path} HTTP/1.1\r\nHost: {}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
            self.addr
        );
        stream
            .write_all(request.as_bytes())
            .await
            .expect("write cloud observer product probe");
        let mut response = Vec::new();
        stream
            .read_to_end(&mut response)
            .await
            .expect("read cloud observer product probe");
        String::from_utf8_lossy(&response).into_owned()
    }

    fn control_hits(&self) -> usize {
        self.counts.control.load(Ordering::SeqCst)
    }

    fn product_hits(&self) -> usize {
        self.counts.product.load(Ordering::SeqCst)
    }

    fn notification_hits(&self) -> usize {
        self.counts.notification.load(Ordering::SeqCst)
    }

    fn device_patch_hits(&self) -> usize {
        self.counts.device_patch.load(Ordering::SeqCst)
    }

    fn sync_events_hits(&self) -> usize {
        self.counts.sync_events.load(Ordering::SeqCst)
    }

    fn sync_items_hits(&self) -> usize {
        self.counts.sync_items.load(Ordering::SeqCst)
    }

    fn plan_catalog_hits(&self) -> usize {
        self.counts.plan_catalog.load(Ordering::SeqCst)
    }

    fn plugin_favorites_hits(&self) -> usize {
        self.counts.plugin_favorites.load(Ordering::SeqCst)
    }

    fn remote_rest_hits(&self) -> usize {
        self.counts.remote_rest.load(Ordering::SeqCst)
    }

    fn remote_sse_hits(&self) -> usize {
        self.counts.remote_sse.load(Ordering::SeqCst)
    }

    fn remote_ws_hits(&self) -> usize {
        self.counts.remote_ws.load(Ordering::SeqCst)
    }

    fn offline_hits(&self) -> usize {
        self.counts.offline.load(Ordering::SeqCst)
    }

    fn assert_only_plugin_favorites_product_hits(&self) {
        assert_eq!(
            self.product_hits(),
            self.plugin_favorites_hits(),
            "unexpected product cloud request"
        );
        assert_eq!(self.plan_catalog_hits(), 0, "removed plan catalog request");
        assert_eq!(self.notification_hits(), 0);
        assert_eq!(self.device_patch_hits(), 0);
        assert_eq!(self.sync_events_hits(), 0);
        assert_eq!(self.sync_items_hits(), 0);
        assert_eq!(self.remote_rest_hits(), 0);
        assert_eq!(self.remote_sse_hits(), 0);
        assert_eq!(self.remote_ws_hits(), 0);
        assert_eq!(self.offline_hits(), 0);
    }

    fn assert_no_legacy_sync_endpoints(&self) {
        assert_eq!(self.notification_hits(), 0);
        assert_eq!(self.device_patch_hits(), 0);
        assert_eq!(self.sync_events_hits(), 0);
        assert_eq!(self.sync_items_hits(), 0);
        assert_eq!(self.remote_rest_hits(), 0);
        assert_eq!(self.remote_sse_hits(), 0);
        assert_eq!(self.remote_ws_hits(), 0);
        assert_eq!(self.offline_hits(), 0);
    }
}

impl Drop for CloudObserver {
    fn drop(&mut self) {
        self.task.abort();
    }
}

async fn serve_cloud_observer(
    mut stream: TcpStream,
    counts: &ObserverCounts,
) -> std::io::Result<()> {
    let head = read_http_head(&mut stream).await?;
    let mut parts = head.lines().next().unwrap_or_default().split_whitespace();
    let method = parts.next().unwrap_or_default();
    let raw_path = parts.next().unwrap_or_default();
    let path = raw_path.split('?').next().unwrap_or(raw_path);
    let response = if http_header(&head, "x-fluxdown-test-control").is_some() {
        counts.control.fetch_add(1, Ordering::SeqCst);
        "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
    } else {
        counts.product.fetch_add(1, Ordering::SeqCst);
        if path.starts_with("/api/v1/notifications/") {
            counts.notification.fetch_add(1, Ordering::SeqCst);
        }
        if method.eq_ignore_ascii_case("PATCH") && path == "/api/v1/devices/current" {
            counts.device_patch.fetch_add(1, Ordering::SeqCst);
        }
        if method.eq_ignore_ascii_case("GET") && path == "/api/v1/sync/events" {
            counts.sync_events.fetch_add(1, Ordering::SeqCst);
        }
        if method.eq_ignore_ascii_case("PUT") && path == "/api/v1/sync/items" {
            counts.sync_items.fetch_add(1, Ordering::SeqCst);
        }
        if method.eq_ignore_ascii_case("GET") && path == "/api/v1/plans/catalog" {
            counts.plan_catalog.fetch_add(1, Ordering::SeqCst);
        }
        if method.eq_ignore_ascii_case("GET") && path == "/api/v1/plugins/favorites/counts" {
            counts.plugin_favorites.fetch_add(1, Ordering::SeqCst);
        }
        if path == "/api/v1/tasks/events" {
            counts.remote_sse.fetch_add(1, Ordering::SeqCst);
        } else if path == "/api/v1/tasks/ws" {
            counts.remote_ws.fetch_add(1, Ordering::SeqCst);
        } else if path.starts_with("/api/v1/tasks/") {
            counts.remote_rest.fetch_add(1, Ordering::SeqCst);
        }
        if path.starts_with("/api/v1/offline/") {
            counts.offline.fetch_add(1, Ordering::SeqCst);
        }
        if path == "/api/v1/plugins/favorites/counts" {
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 13\r\nConnection: close\r\n\r\n{\"counts\":{}}"
        } else if path.starts_with("/api/v1/notifications/") {
            "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
        } else {
            "HTTP/1.1 404 Not Found\r\nContent-Type: application/json\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"
        }
    };
    stream.write_all(response.as_bytes()).await?;
    stream.shutdown().await
}
