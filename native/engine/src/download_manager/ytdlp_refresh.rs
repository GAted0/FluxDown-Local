//! Controlled one-shot refresh for expired yt-dlp media links.
//!
//! Only tasks created by the native yt-dlp queue carry the internal target
//! marker. A refresh requires an explicit expiry signal, an exact saved format
//! id, and a single attempt per failure round.

use std::collections::HashMap;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tokio_util::sync::CancellationToken;

use super::DownloadManager;
use crate::components::{YtdlpFormatOption, YtdlpResolution, resolve_with_ytdlp};
use crate::model::TaskInfo;

pub(crate) const YTDLP_TASK_META_VERSION: u32 = 1;
pub(crate) const MAX_REFRESH_PER_FAILURE_ROUND: u32 = 1;

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub(crate) struct YtdlpTaskMeta {
    pub(crate) version: u32,
    pub(crate) format_id: String,
    #[serde(default)]
    pub(crate) file_name: Option<String>,
    #[serde(default)]
    pub(crate) total_bytes: Option<i64>,
    #[serde(default)]
    pub(crate) width: i64,
    #[serde(default)]
    pub(crate) height: i64,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RefreshStop {
    FormatMissing,
    IdentityMismatch,
    Policy,
}

pub(crate) fn encode_task_meta(format: &YtdlpFormatOption) -> String {
    serde_json::to_string(&YtdlpTaskMeta {
        version: YTDLP_TASK_META_VERSION,
        format_id: format.format_id.clone(),
        file_name: format.file_name.clone(),
        total_bytes: format.total_bytes,
        width: format.width,
        height: format.height,
    })
    .unwrap_or_default()
}

pub(crate) fn decode_task_meta(raw: &str) -> Option<YtdlpTaskMeta> {
    let meta: YtdlpTaskMeta = serde_json::from_str(raw).ok()?;
    (meta.version == YTDLP_TASK_META_VERSION && !meta.format_id.trim().is_empty()).then_some(meta)
}

pub(crate) fn task_meta(extra_headers_json: &str) -> Option<YtdlpTaskMeta> {
    let headers: HashMap<String, String> = serde_json::from_str(extra_headers_json).ok()?;
    headers
        .get(crate::downloader::YTDLP_TARGET_POLICY_HEADER)
        .and_then(|value| decode_task_meta(value))
}

/// Conservative expiry evidence: only explicit signed/expired URL failures.
/// 401, TLS, policy, network and generic 403/404 failures do not qualify.
pub(crate) fn is_expired_media_error(message: &str) -> bool {
    let lower = message.to_ascii_lowercase();
    if lower.contains("expired one-time link") || lower.contains("link expired") {
        return true;
    }
    let status = lower.contains("http 403")
        || lower.contains("status 403")
        || lower.contains("http 410")
        || lower.contains("status 410");
    status
        && (lower.contains("expired")
            || lower.contains("signature")
            || lower.contains("signed url")
            || lower.contains("token"))
}

pub(crate) fn should_refresh(
    meta: Option<&YtdlpTaskMeta>,
    error_message: &str,
    refreshes_this_round: u32,
) -> bool {
    meta.is_some()
        && refreshes_this_round < MAX_REFRESH_PER_FAILURE_ROUND
        && is_expired_media_error(error_message)
}

pub(crate) fn choose_refresh_format(
    resolution: &YtdlpResolution,
    meta: &YtdlpTaskMeta,
) -> Result<YtdlpFormatOption, RefreshStop> {
    resolution
        .formats
        .iter()
        .find(|format| format.format_id == meta.format_id)
        .cloned()
        .ok_or(RefreshStop::FormatMissing)
}

pub(crate) fn identity_compatible(meta: &YtdlpTaskMeta, next: &YtdlpFormatOption) -> bool {
    if meta.format_id != next.format_id {
        return false;
    }
    let size_matches = match (meta.total_bytes, next.total_bytes) {
        (Some(old), Some(new)) if old != new => return false,
        (Some(_), Some(_)) => true,
        _ => false,
    };
    let name_matches = match (meta.file_name.as_deref(), next.file_name.as_deref()) {
        (Some(old), Some(new)) if old != new => return false,
        (Some(_), Some(_)) => true,
        _ => false,
    };
    let dimension_matches = meta.width > 0
        && meta.height > 0
        && next.width > 0
        && next.height > 0
        && (meta.width != next.width || meta.height != next.height);
    if dimension_matches {
        return false;
    }
    size_matches || name_matches
}

impl DownloadManager {
    /// Try one controlled re-resolve for an expired native yt-dlp task.
    pub(crate) async fn try_refresh_ytdlp_task(&mut self, task: &TaskInfo) -> bool {
        if task.status != 4 {
            return false;
        }
        let Ok(Some((_, referrer, extra_headers))) =
            self.db.load_task_request_context(&task.task_id).await
        else {
            return false;
        };
        let Some(meta) = task_meta(&extra_headers) else {
            return false;
        };
        let previous = self
            .ytdlp_refresh_counts
            .get(&task.task_id)
            .copied()
            .unwrap_or(0);
        if !should_refresh(Some(&meta), &task.error_message, previous) {
            return false;
        }
        let Ok(old_audio) = self.db.load_audio_url(&task.task_id).await else {
            return false;
        };
        let old_audio = old_audio.unwrap_or_default();
        self.ytdlp_refresh_counts
            .insert(task.task_id.clone(), previous + 1);
        let source_url = if referrer.trim().is_empty() {
            task.origin_url.clone()
        } else {
            referrer
        };
        let options = match self.prepare_ytdlp_options(&source_url, Default::default()) {
            Ok(options) => options,
            Err(_) => return false,
        };
        let Ok(resolution) = resolve_with_ytdlp(
            &self.db,
            &self.data_dir,
            &source_url,
            options,
            CancellationToken::new(),
        )
        .await
        else {
            return false;
        };
        let Ok(format) = choose_refresh_format(&resolution, &meta) else {
            return false;
        };
        let has_partial = task.downloaded_bytes > 0;
        if has_partial && !identity_compatible(&meta, &format) {
            return false;
        }
        if self.active_tasks.contains_key(&task.task_id) {
            return false;
        }
        let audio = format.audio_url.clone().unwrap_or_default();
        let Ok(rows) = self
            .db
            .update_task_media_urls_if_refreshable(
                &task.task_id,
                &task.url,
                &old_audio,
                &format.url,
                &audio,
            )
            .await
        else {
            return false;
        };
        if rows != 1 {
            return false;
        }
        let delay = self.auto_retry_delay_secs.max(1);
        let tx = self.retry_tx.clone();
        let id = task.task_id.clone();
        tokio::spawn(async move {
            tokio::time::sleep(Duration::from_secs(delay)).await;
            let _ = tx.send(id).await;
        });
        self.retry_schedule(&task.task_id, task.queue_id.clone());
        true
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn format(id: &str, name: &str, size: i64) -> YtdlpFormatOption {
        YtdlpFormatOption {
            format_id: id.to_owned(),
            label: "1080p".to_owned(),
            ext: "mp4".to_owned(),
            url: "https://cdn.example.test/new".to_owned(),
            audio_url: Some("https://cdn.example.test/audio".to_owned()),
            file_name: Some(name.to_owned()),
            total_bytes: Some(size),
            bandwidth: 1000,
            width: 1920,
            height: 1080,
            has_video: true,
            has_audio: false,
            video_codec: Some("avc1".to_owned()),
            audio_codec: None,
        }
    }

    fn meta(format: &YtdlpFormatOption) -> YtdlpTaskMeta {
        decode_task_meta(&encode_task_meta(format)).expect("meta")
    }

    #[test]
    fn only_explicit_expiry_evidence_triggers_one_refresh() {
        let meta = meta(&format("137", "video.mp4", 100));
        assert!(should_refresh(
            Some(&meta),
            "HTTP 403 ... expired signed url",
            0
        ));
        assert!(!should_refresh(
            Some(&meta),
            "HTTP 403 ... expired signed url",
            1
        ));
        assert!(!should_refresh(Some(&meta), "HTTP 401 unauthorized", 0));
        assert!(!should_refresh(Some(&meta), "TLS certificate error", 0));
        assert!(!should_refresh(Some(&meta), "proxy policy rejected", 0));
        assert!(!should_refresh(None, "expired one-time link", 0));
    }

    #[test]
    fn format_and_identity_must_match_before_resume() {
        let old = meta(&format("137", "video.mp4", 100));
        let next = format("137", "video.mp4", 100);
        assert!(identity_compatible(&old, &next));
        assert!(!identity_compatible(&old, &format("137", "video.mp4", 101)));
        let resolution = YtdlpResolution {
            title: "Demo".to_owned(),
            webpage_url: "https://example.test/watch".to_owned(),
            formats: vec![next],
            selected_index: 0,
        };
        assert_eq!(
            choose_refresh_format(&resolution, &old)
                .expect("format")
                .format_id,
            "137"
        );
        assert_eq!(
            choose_refresh_format(&resolution, &meta(&format("18", "x", 1))),
            Err(RefreshStop::FormatMissing)
        );
    }
}
