//! Explicit native yt-dlp resolve to real download-queue handoff.
//!
//! The caller must opt in for a user-submitted URL and choose either a
//! validated format id or the resolver's explicit default. Ordinary downloads
//! never enter this path.

use super::{BatchItemOutcome, DownloadManager, NewTaskSpec};
use crate::components::{
    YtdlpFormatOption, YtdlpQueueItem, YtdlpResolution, YtdlpResolveError, YtdlpResolveOptions,
    resolve_with_ytdlp,
};
use crate::proxy_config::ProxyMode;
use tokio_util::sync::CancellationToken;

/// Input for one explicitly confirmed yt-dlp resolve/enqueue action.
#[derive(Clone)]
pub struct YtdlpQueueRequest {
    /// Idempotency key for one user confirmation. Replaying the same key
    /// returns the already-created task instead of enqueueing a duplicate.
    pub batch_id: String,
    pub source_url: String,
    pub save_dir: String,
    pub queue_id: String,
    /// `None` = resolver default; `Some(id)` must match a parsed format id.
    pub format_id: Option<String>,
    pub options: YtdlpResolveOptions,
    pub cancel: CancellationToken,
    pub start_paused: bool,
}

/// The real task created from a selected yt-dlp format.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct YtdlpQueueResult {
    pub task_id: String,
    pub format_id: String,
    pub label: String,
    pub url: String,
    pub audio_url: Option<String>,
    pub file_name: String,
}

#[derive(Debug, thiserror::Error)]
pub enum YtdlpQueueError {
    #[error(transparent)]
    Resolve(#[from] YtdlpResolveError),
    #[error("invalid yt-dlp format id: {0}")]
    InvalidFormat(String),
    #[error("yt-dlp resolve requires an explicit trusted proxy for this egress policy")]
    ProxyPolicy,
    #[error("task queue rejected the yt-dlp task: {0}")]
    QueueRejected(String),
    #[error("task queue returned no created task")]
    QueueEmpty,
}

fn selected_format<'a>(
    resolution: &'a YtdlpResolution,
    format_id: Option<&str>,
) -> Result<&'a YtdlpFormatOption, YtdlpQueueError> {
    let id = format_id.map(str::trim).filter(|value| !value.is_empty());
    match id {
        Some(id) => resolution
            .formats
            .iter()
            .find(|format| format.format_id == id)
            .ok_or_else(|| {
                YtdlpQueueError::InvalidFormat(crate::components::sanitize_error_text(id))
            }),
        None => resolution
            .selected()
            .ok_or_else(|| YtdlpQueueError::InvalidFormat("default".to_owned())),
    }
}

fn default_file_name(title: &str, ext: &str) -> String {
    let title = title.trim();
    if title.is_empty() {
        return String::new();
    }
    let base = crate::naming::sanitize_filename(title);
    if base.is_empty() {
        String::new()
    } else if ext.is_empty() {
        base
    } else {
        format!("{base}.{ext}")
    }
}

impl DownloadManager {
    pub(super) fn prepare_ytdlp_options(
        &self,
        source_url: &str,
        mut options: YtdlpResolveOptions,
    ) -> Result<YtdlpResolveOptions, YtdlpQueueError> {
        if options.proxy.is_some() {
            return Ok(options);
        }
        if self
            .proxy_config
            .rules
            .as_ref()
            .is_some_and(|rules| rules.first_match(source_url).is_some())
        {
            return Err(YtdlpQueueError::ProxyPolicy);
        }
        match &self.proxy_config.mode {
            ProxyMode::None => {}
            ProxyMode::Manual => {
                options.proxy = Some(
                    self.proxy_config
                        .to_proxy_url()
                        .ok_or(YtdlpQueueError::ProxyPolicy)?,
                );
            }
            ProxyMode::System | ProxyMode::Auto => {
                return Err(YtdlpQueueError::ProxyPolicy);
            }
        }
        Ok(options)
    }

    /// Read-only native preview used by the authenticated resolve RPC. It uses
    /// the same egress policy as the enqueue path and never creates a task.
    pub async fn resolve_ytdlp_preview(
        &self,
        source_url: &str,
        options: YtdlpResolveOptions,
        cancel: CancellationToken,
    ) -> Result<YtdlpResolution, YtdlpQueueError> {
        let options = self.prepare_ytdlp_options(source_url, options)?;
        resolve_with_ytdlp(&self.db, &self.data_dir, source_url, options, cancel)
            .await
            .map_err(YtdlpQueueError::from)
    }

    /// Resolve a user-submitted URL and create a real task through the normal
    /// persisted queue path. This method is the only native yt-dlp enqueue
    /// entry point; it is never called by ordinary URL downloads.
    pub async fn resolve_and_enqueue_ytdlp(
        &mut self,
        request: YtdlpQueueRequest,
    ) -> Result<YtdlpQueueResult, YtdlpQueueError> {
        let options = self.prepare_ytdlp_options(&request.source_url, request.options)?;
        let proxy_url = options.proxy.clone().unwrap_or_default();
        let user_agent = options.user_agent.clone().unwrap_or_default();
        let resolution = resolve_with_ytdlp(
            &self.db,
            &self.data_dir,
            &request.source_url,
            options,
            request.cancel,
        )
        .await?;
        let format = selected_format(&resolution, request.format_id.as_deref())?;
        let file_name = format
            .file_name
            .clone()
            .filter(|name| !name.trim().is_empty())
            .unwrap_or_else(|| default_file_name(&resolution.title, &format.ext));
        let queue_item = YtdlpQueueItem {
            url: format.url.clone(),
            audio_url: format.audio_url.clone(),
            file_name: Some(file_name.clone()).filter(|name| !name.is_empty()),
            total_bytes: format.total_bytes,
        };
        let batch_id = if request.batch_id.trim().is_empty() {
            uuid::Uuid::new_v4().to_string()
        } else {
            request.batch_id
        };
        let spec = NewTaskSpec {
            url: queue_item.url.clone(),
            save_dir: request.save_dir,
            file_name,
            name_hint: String::new(),
            segments: 0,
            cookies: String::new(),
            referrer: request.source_url,
            hint_file_size: queue_item.total_bytes.unwrap_or(0),
            torrent_file_bytes: Vec::new(),
            proxy_url,
            user_agent,
            queue_id: request.queue_id,
            checksum: String::new(),
            ignore_tls_errors: false,
            extra_headers: std::collections::HashMap::from([(
                crate::downloader::YTDLP_TARGET_POLICY_HEADER.to_owned(),
                super::ytdlp_refresh::encode_task_meta(&format),
            )]),
            selected_file_indices: Vec::new(),
            unattended_selection: true,
            method: None,
            body: None,
            audio_url: queue_item.audio_url.clone(),
            start_paused: request.start_paused,
            group_id: String::new(),
            resolver_item: String::new(),
            resolver_plugin_id: String::new(),
            http_user: String::new(),
            http_password: String::new(),
            save_site_auth: false,
            category_route: None,
        };
        let outcomes = self
            .create_tasks_batch(&batch_id, vec![spec])
            .await
            .map_err(|error| {
                YtdlpQueueError::QueueRejected(crate::components::sanitize_error_text(
                    &error.to_string(),
                ))
            })?;
        let outcome = outcomes
            .into_iter()
            .next()
            .ok_or(YtdlpQueueError::QueueEmpty)?;
        match outcome {
            BatchItemOutcome::Created(task_id) => Ok(YtdlpQueueResult {
                task_id,
                format_id: format.format_id.clone(),
                label: format.label.clone(),
                url: queue_item.url,
                audio_url: queue_item.audio_url,
                file_name: queue_item.file_name.unwrap_or_default(),
            }),
            BatchItemOutcome::Rejected(reason) => Err(YtdlpQueueError::QueueRejected(
                crate::components::sanitize_error_text(&reason.to_string()),
            )),
        }
    }
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used)]
mod tests {
    use super::*;
    use std::path::{Path, PathBuf};
    use std::sync::Arc;

    use crate::bt_config::BtConfig;
    use crate::components::CONFIG_YTDLP_PATH;
    use crate::db::Db;
    use crate::download_manager::DownloadManagerConfig;
    use crate::events::EventSink;
    use crate::proxy_config::{ProxyConfig, ProxyMode};
    use crate::{NoopSelection, NoopSink};

    fn temp_root(tag: &str) -> PathBuf {
        let root = std::env::temp_dir().join(format!(
            "fluxdown-ytdlp-queue-{tag}-{}",
            uuid::Uuid::new_v4()
        ));
        std::fs::create_dir_all(root.join("data")).unwrap();
        std::fs::create_dir_all(root.join("save")).unwrap();
        root
    }

    async fn manager(root: &Path) -> (Db, DownloadManager) {
        let db = Db::open(&root.join("data")).await.expect("open db");
        let mgr = DownloadManager::new(
            db.clone(),
            DownloadManagerConfig {
                max_concurrent: 1,
                speed_limit_bps: 0,
                upload_limit_bps: 0,
                default_save_dir: root.join("save").to_string_lossy().into_owned(),
                app_data_dir: root.join("data").to_string_lossy().into_owned(),
                data_dir: root.join("data"),
                bt_config: BtConfig::default(),
                proxy_config: ProxyConfig::default(),
                user_agent: String::new(),
            },
            Arc::new(NoopSink) as Arc<dyn EventSink>,
            Arc::new(NoopSelection),
        )
        .expect("manager");
        (db, mgr)
    }

    #[cfg(unix)]
    fn fake_ytdlp(root: &Path) -> PathBuf {
        use std::os::unix::fs::PermissionsExt;

        let path = root.join("fake-yt-dlp");
        let json = r#"{"title":"Demo Clip","webpage_url":"https://example.test/watch?v=1","formats":[{"format_id":"137","format":"1080p mp4","ext":"mp4","url":"https://cdn.example.test/v1080.mp4","vcodec":"avc1","acodec":"none","height":1080,"tbr":3000,"filesize":1000},{"format_id":"140","format":"audio m4a","ext":"m4a","url":"https://cdn.example.test/a.m4a","vcodec":"none","acodec":"mp4a","tbr":128},{"format_id":"18","format":"360p mp4","ext":"mp4","url":"https://cdn.example.test/v360.mp4","vcodec":"avc1","acodec":"mp4a","height":360,"tbr":700}]}"#;
        let script = format!("#!/bin/sh\nprintf '%s' '{json}'\n");
        std::fs::write(&path, script).unwrap();
        std::fs::set_permissions(&path, std::fs::Permissions::from_mode(0o755)).unwrap();
        path
    }

    fn request(root: &Path, batch_id: &str, format_id: Option<&str>) -> YtdlpQueueRequest {
        YtdlpQueueRequest {
            batch_id: batch_id.to_owned(),
            source_url: "https://example.test/watch?v=1".to_owned(),
            save_dir: root.join("save").to_string_lossy().into_owned(),
            queue_id: crate::model::MAIN_QUEUE_ID.to_owned(),
            format_id: format_id.map(str::to_owned),
            options: YtdlpResolveOptions::default(),
            cancel: CancellationToken::new(),
            start_paused: true,
        }
    }

    fn ordinary_spec(root: &Path) -> NewTaskSpec {
        NewTaskSpec {
            url: "https://example.test/plain.bin".to_owned(),
            save_dir: root.join("save").to_string_lossy().into_owned(),
            file_name: String::new(),
            name_hint: String::new(),
            segments: 0,
            cookies: String::new(),
            referrer: String::new(),
            hint_file_size: 0,
            torrent_file_bytes: Vec::new(),
            proxy_url: String::new(),
            user_agent: String::new(),
            queue_id: crate::model::MAIN_QUEUE_ID.to_owned(),
            checksum: String::new(),
            ignore_tls_errors: false,
            extra_headers: std::collections::HashMap::new(),
            selected_file_indices: Vec::new(),
            unattended_selection: true,
            method: None,
            body: None,
            audio_url: None,
            start_paused: true,
            group_id: String::new(),
            resolver_item: String::new(),
            resolver_plugin_id: String::new(),
            http_user: String::new(),
            http_password: String::new(),
            save_site_auth: false,
            category_route: None,
        }
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn resolved_default_format_creates_a_real_paused_queue_task() {
        let root = temp_root("default");
        let (db, mut mgr) = manager(&root).await;
        let script = fake_ytdlp(&root);
        db.set_config(CONFIG_YTDLP_PATH, &script.to_string_lossy())
            .await
            .unwrap();
        let result = mgr
            .resolve_and_enqueue_ytdlp(request(&root, "confirm-default", None))
            .await
            .expect("enqueue");
        assert_eq!(result.format_id, "137");
        assert_eq!(result.url, "https://cdn.example.test/v1080.mp4");
        assert_eq!(
            result.audio_url.as_deref(),
            Some("https://cdn.example.test/a.m4a")
        );
        assert_eq!(result.file_name, "Demo Clip.mp4");
        let task = db.load_task_by_id(&result.task_id).await.unwrap().unwrap();
        assert_eq!(task.url, "https://cdn.example.test/v1080.mp4");
        assert_eq!(task.queue_id, crate::model::MAIN_QUEUE_ID);
        assert_eq!(task.referrer, "https://example.test/watch?v=1");
        assert_eq!(
            db.load_audio_url(&result.task_id).await.unwrap().as_deref(),
            Some("https://cdn.example.test/a.m4a")
        );
        assert_eq!(db.load_all_tasks().await.unwrap().len(), 1);
        drop(mgr);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn explicit_format_id_and_invalid_format_are_enforced() {
        let root = temp_root("format");
        let (db, mut mgr) = manager(&root).await;
        let script = fake_ytdlp(&root);
        db.set_config(CONFIG_YTDLP_PATH, &script.to_string_lossy())
            .await
            .unwrap();
        let result = mgr
            .resolve_and_enqueue_ytdlp(request(&root, "confirm-18", Some("18")))
            .await
            .expect("enqueue");
        assert_eq!(result.format_id, "18");
        assert_eq!(result.url, "https://cdn.example.test/v360.mp4");
        assert!(result.audio_url.is_none());

        let error = mgr
            .resolve_and_enqueue_ytdlp(request(&root, "confirm-bad", Some("not-a-format")))
            .await;
        assert!(matches!(error, Err(YtdlpQueueError::InvalidFormat(_))));
        assert_eq!(db.load_all_tasks().await.unwrap().len(), 1);
        drop(mgr);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn duplicate_confirmation_reuses_batch_result_and_cancel_creates_nothing() {
        let root = temp_root("dedupe");
        let (db, mut mgr) = manager(&root).await;
        let script = fake_ytdlp(&root);
        db.set_config(CONFIG_YTDLP_PATH, &script.to_string_lossy())
            .await
            .unwrap();
        let first = mgr
            .resolve_and_enqueue_ytdlp(request(&root, "confirm-once", None))
            .await
            .expect("first");
        let second = mgr
            .resolve_and_enqueue_ytdlp(request(&root, "confirm-once", None))
            .await
            .expect("replay");
        assert_eq!(first.task_id, second.task_id);
        assert_eq!(db.load_all_tasks().await.unwrap().len(), 1);

        let mut cancelled = request(&root, "confirm-cancel", None);
        cancelled.cancel.cancel();
        let outcome = mgr.resolve_and_enqueue_ytdlp(cancelled).await;
        assert!(matches!(outcome, Err(YtdlpQueueError::Resolve(_))));
        assert_eq!(db.load_all_tasks().await.unwrap().len(), 1);
        drop(mgr);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn restricted_target_is_rejected_before_spawn_and_no_task_is_created() {
        let root = temp_root("private");
        let (db, mut mgr) = manager(&root).await;
        let script = fake_ytdlp(&root);
        db.set_config(CONFIG_YTDLP_PATH, &script.to_string_lossy())
            .await
            .unwrap();
        let mut req = request(&root, "confirm-private", None);
        req.source_url = "http://127.0.0.1/watch?v=1".to_owned();
        let error = mgr.resolve_and_enqueue_ytdlp(req).await;
        assert!(matches!(error, Err(YtdlpQueueError::Resolve(_))));
        assert!(db.load_all_tasks().await.unwrap().is_empty());
        drop(mgr);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[cfg(unix)]
    #[tokio::test]
    async fn ordinary_download_does_not_require_or_invoke_ytdlp() {
        use std::os::unix::fs::PermissionsExt;

        let root = temp_root("ordinary");
        let (db, mut mgr) = manager(&root).await;
        let marker = root.join("ytdlp-was-invoked");
        let script = root.join("must-not-run-ytdlp");
        std::fs::write(
            &script,
            format!("#!/bin/sh\ntouch '{}'\nexit 42\n", marker.display()),
        )
        .unwrap();
        std::fs::set_permissions(&script, std::fs::Permissions::from_mode(0o755)).unwrap();
        db.set_config(CONFIG_YTDLP_PATH, &script.to_string_lossy())
            .await
            .unwrap();
        let mut spec = ordinary_spec(&root);
        // A URL that looks like a media page must still use the ordinary
        // download path unless the user explicitly starts yt-dlp resolution.
        spec.url = "https://example.test/watch?v=1".to_owned();
        let task_id = mgr.create_task(spec).await.expect("ordinary task");
        let task = db.load_task_by_id(&task_id).await.unwrap().unwrap();
        assert_eq!(task.url, "https://example.test/watch?v=1");
        assert!(db.load_audio_url(&task_id).await.unwrap().is_none());
        assert_eq!(db.load_all_tasks().await.unwrap().len(), 1);
        assert!(!marker.exists(), "ordinary download must not invoke yt-dlp");
        drop(mgr);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[tokio::test]
    async fn preview_rejects_unresolved_system_proxy_egress() {
        let root = temp_root("proxy-policy");
        let (db, mut mgr) = manager(&root).await;
        mgr.proxy_config.mode = ProxyMode::System;
        let error = mgr
            .resolve_ytdlp_preview(
                "https://example.test/watch?v=1",
                YtdlpResolveOptions::default(),
                CancellationToken::new(),
            )
            .await;
        assert!(matches!(error, Err(YtdlpQueueError::ProxyPolicy)));
        drop(mgr);
        drop(db);
        let _ = std::fs::remove_dir_all(&root);
    }
}
