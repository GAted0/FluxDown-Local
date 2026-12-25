//! Native yt-dlp URL resolver entry point.
//!
//! This is deliberately a small, controlled adapter: the tool is resolved
//! through `components::resolve_ytdlp`, arguments are passed as a vector (never
//! through a shell), yt-dlp runs in a private temporary directory with
//! `--ignore-config`, and only a bounded single-video JSON result is accepted.
//! It does not discover plugins, read user config files, auto-update, or turn
//! ordinary downloads into yt-dlp jobs; callers must explicitly invoke it for
//! a URL the user asked to resolve.

use std::net::IpAddr;
use std::path::Path;
use std::process::Stdio;
use std::sync::LazyLock;
use std::time::Duration;

use serde::Deserialize;
use tokio::io::{AsyncRead, AsyncReadExt};
use tokio_util::sync::CancellationToken;

use super::resolve_ytdlp;
use super::ytdlp_proxy::{TargetFilterProxy, TargetPolicy, UpstreamProxy};
use crate::db::Db;

/// Resolver limits and explicitly supplied request context.
#[derive(Clone)]
pub struct YtdlpResolveOptions {
    pub timeout: Duration,
    pub max_output_bytes: usize,
    /// Explicit proxy URL; empty/None forces direct (`--proxy ""`) so yt-dlp
    /// does not silently inherit unrelated proxy environment/config.
    pub proxy: Option<String>,
    pub user_agent: Option<String>,
    /// Cookie material is intentionally not passed on the command line yet.
    /// Callers must get an explicit unsupported error instead of leaking it.
    pub cookies: Option<String>,
    /// Playlist selection is not part of this single-video resolver yet.
    pub playlist_item: Option<String>,
}

impl std::fmt::Debug for YtdlpResolveOptions {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        formatter
            .debug_struct("YtdlpResolveOptions")
            .field("timeout", &self.timeout)
            .field("max_output_bytes", &self.max_output_bytes)
            .field("proxy", &self.proxy.as_ref().map(|_| "<redacted>"))
            .field("user_agent", &self.user_agent)
            .field("cookies", &self.cookies.as_ref().map(|_| "<redacted>"))
            .field("playlist_item", &self.playlist_item)
            .finish()
    }
}

impl Default for YtdlpResolveOptions {
    fn default() -> Self {
        Self {
            timeout: Duration::from_secs(30),
            max_output_bytes: 4 * 1024 * 1024,
            proxy: None,
            user_agent: None,
            cookies: None,
            playlist_item: None,
        }
    }
}

/// One downloadable format option normalized for the download queue.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct YtdlpFormatOption {
    pub format_id: String,
    pub label: String,
    pub ext: String,
    pub url: String,
    pub audio_url: Option<String>,
    pub file_name: Option<String>,
    pub total_bytes: Option<i64>,
    pub bandwidth: i64,
    pub width: i64,
    pub height: i64,
    pub has_video: bool,
    pub has_audio: bool,
    pub video_codec: Option<String>,
    pub audio_codec: Option<String>,
}

/// Structured result of a user-initiated yt-dlp resolve.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct YtdlpResolution {
    pub title: String,
    pub webpage_url: String,
    pub formats: Vec<YtdlpFormatOption>,
    pub selected_index: usize,
}

impl YtdlpResolution {
    /// The format the command-line caller should hand to the queue unless the
    /// user explicitly picks another entry from `formats`.
    pub fn selected(&self) -> Option<&YtdlpFormatOption> {
        self.formats.get(self.selected_index)
    }

    /// Minimal handoff shape for an explicit queue request. It contains only
    /// the selected direct media URL(s), never the original webpage URL.
    pub fn selected_queue_item(&self) -> Option<YtdlpQueueItem> {
        let format = self.selected()?;
        Some(YtdlpQueueItem {
            url: format.url.clone(),
            audio_url: format.audio_url.clone(),
            file_name: format.file_name.clone(),
            total_bytes: format.total_bytes,
        })
    }
}

/// Queue-ready result of one explicitly resolved yt-dlp format.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct YtdlpQueueItem {
    pub url: String,
    pub audio_url: Option<String>,
    pub file_name: Option<String>,
    pub total_bytes: Option<i64>,
}

#[derive(Debug, thiserror::Error)]
pub enum YtdlpResolveError {
    #[error("yt-dlp is not installed or not configured")]
    MissingTool,
    #[error("yt-dlp path is not an absolute trusted file")]
    UntrustedTool,
    #[error("invalid URL: {0}")]
    InvalidUrl(String),
    #[error("unsupported resolver option: {0}")]
    Unsupported(String),
    #[error("failed to start yt-dlp: {0}")]
    Spawn(String),
    #[error("yt-dlp exited with {code}: {stderr}")]
    Exit { code: String, stderr: String },
    #[error("yt-dlp timed out after {0:?}")]
    Timeout(Duration),
    #[error("yt-dlp resolve cancelled")]
    Cancelled,
    #[error("yt-dlp output exceeded {0} bytes")]
    OutputTooLarge(usize),
    #[error("invalid yt-dlp JSON: {0}")]
    InvalidJson(String),
    #[error("yt-dlp returned no downloadable formats")]
    EmptyResult,
    #[error("yt-dlp resolver internal error: {0}")]
    Internal(String),
}

static URL_REDACT: LazyLock<regex::Regex> = LazyLock::new(|| {
    regex::Regex::new(r#"(?i)\b(?:https?|ftp)://[^\s\]\[{}<>"']+"#)
        .expect("valid yt-dlp URL redaction regex")
});

/// Sanitize a bounded external error before it reaches logs or RPC clients.
pub(crate) fn sanitize_error_text(raw: &str) -> String {
    let redacted = crate::logger::sanitize_log_str(raw);
    let redacted = URL_REDACT.replace_all(&redacted, "[URL]");
    redacted
        .replace(['\r', '\n'], " ")
        .chars()
        .take(512)
        .collect()
}

fn io_error_code(error: &std::io::Error) -> String {
    format!("{:?}", error.kind())
}

#[derive(Debug, Deserialize)]
struct RawInfo {
    #[serde(default)]
    title: String,
    #[serde(default)]
    webpage_url: String,
    #[serde(default)]
    formats: Vec<RawFormat>,
    #[serde(default)]
    url: Option<String>,
    #[serde(default)]
    ext: Option<String>,
    #[serde(default)]
    format_id: Option<String>,
    #[serde(default)]
    vcodec: Option<String>,
    #[serde(default)]
    acodec: Option<String>,
    #[serde(default)]
    width: Option<i64>,
    #[serde(default)]
    height: Option<i64>,
    #[serde(default)]
    tbr: Option<f64>,
    #[serde(default)]
    filesize: Option<i64>,
    #[serde(default)]
    filesize_approx: Option<i64>,
}

#[derive(Debug, Deserialize, Clone)]
struct RawFormat {
    #[serde(default)]
    format_id: String,
    #[serde(default)]
    format: String,
    #[serde(default)]
    ext: String,
    #[serde(default)]
    url: Option<String>,
    #[serde(default)]
    vcodec: Option<String>,
    #[serde(default)]
    acodec: Option<String>,
    #[serde(default)]
    width: Option<i64>,
    #[serde(default)]
    height: Option<i64>,
    #[serde(default)]
    tbr: Option<f64>,
    #[serde(default)]
    filesize: Option<i64>,
    #[serde(default)]
    filesize_approx: Option<i64>,
}

impl RawFormat {
    fn is_audio_only(&self) -> bool {
        self.vcodec.as_deref() == Some("none")
    }

    fn is_video_only(&self) -> bool {
        self.vcodec.as_deref() != Some("none") && self.acodec.as_deref() == Some("none")
    }
}

fn target_host_allowed(host: &str) -> bool {
    let host = host.trim_end_matches('.');
    let host = host
        .strip_prefix('[')
        .and_then(|host| host.strip_suffix(']'))
        .unwrap_or(host)
        .to_ascii_lowercase();
    if host == "localhost" || host.ends_with(".localhost") {
        return false;
    }
    if host == "::1" || host == "0:0:0:0:0:0:0:1" {
        return false;
    }
    match host.parse::<IpAddr>() {
        Ok(IpAddr::V4(ip)) => {
            !(ip.is_private()
                || ip.is_loopback()
                || ip.is_link_local()
                || ip.is_unspecified()
                || ip.is_broadcast())
        }
        Ok(IpAddr::V6(ip)) => {
            !(ip.is_loopback()
                || ip.is_unspecified()
                || ip.is_unicast_link_local()
                || (ip.segments()[0] & 0xfe00) == 0xfc00)
        }
        Err(_) => true,
    }
}

fn http_url(raw: &str) -> Option<String> {
    is_public_target_url(raw).then(|| raw.to_owned())
}

/// Target policy shared by yt-dlp output validation and downloader redirects.
pub(crate) fn is_public_target_url(raw: &str) -> bool {
    let Ok(parsed) = url::Url::parse(raw) else {
        return false;
    };
    matches!(parsed.scheme(), "http" | "https")
        && parsed.host_str().is_some()
        && parsed.username().is_empty()
        && parsed.password().is_none()
        && parsed.host_str().is_some_and(target_host_allowed)
}

pub(crate) fn is_public_target_host(host: &str) -> bool {
    target_host_allowed(host)
}

fn build_ytdlp_args(
    url: &str,
    options: &YtdlpResolveOptions,
) -> Result<Vec<String>, YtdlpResolveError> {
    build_ytdlp_args_with_proxy(url, options, options.proxy.as_deref())
}

fn build_ytdlp_args_with_proxy(
    url: &str,
    options: &YtdlpResolveOptions,
    proxy: Option<&str>,
) -> Result<Vec<String>, YtdlpResolveError> {
    let parsed = url::Url::parse(url)
        .map_err(|error| YtdlpResolveError::InvalidUrl(sanitize_error_text(&error.to_string())))?;
    if !matches!(parsed.scheme(), "http" | "https")
        || parsed.host_str().is_none()
        || !parsed.username().is_empty()
        || parsed.password().is_some()
        || !parsed.host_str().is_some_and(target_host_allowed)
    {
        return Err(YtdlpResolveError::InvalidUrl(
            "only credential-free http/https URLs are accepted".to_owned(),
        ));
    }
    if options
        .cookies
        .as_deref()
        .is_some_and(|value| !value.trim().is_empty())
    {
        return Err(YtdlpResolveError::Unsupported(
            "cookie material is not passed to yt-dlp yet".to_owned(),
        ));
    }
    if options
        .playlist_item
        .as_deref()
        .is_some_and(|value| !value.trim().is_empty())
    {
        return Err(YtdlpResolveError::Unsupported(
            "playlist selection is not supported by the native resolver yet".to_owned(),
        ));
    }
    // External plugin discovery is disabled both by the documented environment
    // switch and by ignoring all plugin directories. JS runtimes (and therefore
    // remote JS challenge components) are disabled by `--no-js-runtimes`; no
    // version-specific remote-component switch is assumed before P08 C pins
    // the supported yt-dlp release. An older binary that rejects
    // `--no-plugin-dirs` fails with the normal explicit Exit error.
    let mut args = vec![
        "--ignore-config".to_owned(),
        "--no-warnings".to_owned(),
        "--no-progress".to_owned(),
        "--no-cache-dir".to_owned(),
        "--no-playlist".to_owned(),
        "--no-plugin-dirs".to_owned(),
        "--no-js-runtimes".to_owned(),
        "--skip-download".to_owned(),
        "--dump-single-json".to_owned(),
    ];
    if let Some(configured) = options.proxy.as_deref() {
        let parsed = url::Url::parse(configured).map_err(|error| {
            YtdlpResolveError::InvalidUrl(sanitize_error_text(&format!(
                "invalid proxy URL: {error}"
            )))
        })?;
        if !matches!(
            parsed.scheme(),
            "http" | "https" | "socks4" | "socks5" | "socks5h"
        ) {
            return Err(YtdlpResolveError::InvalidUrl(
                "proxy URL must use http/https/socks4/socks5".to_owned(),
            ));
        }
    }
    args.push("--proxy".to_owned());
    args.push(proxy.unwrap_or_default().to_owned());
    if let Some(user_agent) = options
        .user_agent
        .as_deref()
        .map(str::trim)
        .filter(|value| !value.is_empty())
    {
        if user_agent.chars().any(char::is_control) {
            return Err(YtdlpResolveError::Unsupported(
                "user-agent contains control characters".to_owned(),
            ));
        }
        args.push("--user-agent".to_owned());
        args.push(user_agent.to_owned());
    }
    args.push("--".to_owned());
    args.push(url.to_owned());
    Ok(args)
}

fn parse_resolution(bytes: &[u8]) -> Result<YtdlpResolution, YtdlpResolveError> {
    let raw: RawInfo = serde_json::from_slice(bytes)
        .map_err(|error| YtdlpResolveError::InvalidJson(sanitize_error_text(&error.to_string())))?;
    let mut formats: Vec<RawFormat> = raw.formats;
    if formats.is_empty()
        && let Some(url) = raw.url
    {
        formats.push(RawFormat {
            format_id: raw.format_id.unwrap_or_default(),
            format: String::new(),
            ext: raw.ext.unwrap_or_default(),
            url: Some(url),
            vcodec: raw.vcodec,
            acodec: raw.acodec,
            width: raw.width,
            height: raw.height,
            tbr: raw.tbr,
            filesize: raw.filesize,
            filesize_approx: raw.filesize_approx,
        });
    }
    let audio_url = formats
        .iter()
        .filter(|format| {
            format.is_audio_only() && format.url.as_deref().and_then(http_url).is_some()
        })
        .max_by_key(|format| format.tbr.unwrap_or(0.0) as i64)
        .and_then(|format| format.url.as_deref())
        .and_then(http_url);
    let mut options = Vec::new();
    for format in formats {
        let Some(url) = format.url.as_deref().and_then(http_url) else {
            continue;
        };
        if format.is_audio_only() {
            continue;
        }
        let audio_url = if format.is_video_only() {
            audio_url.clone()
        } else {
            None
        };
        let has_video = format.vcodec.as_deref() != Some("none");
        let has_audio = format.acodec.as_deref() != Some("none");
        let ext = if format.ext.is_empty() {
            "bin".to_owned()
        } else {
            format.ext
        };
        let label = if !format.format.is_empty() {
            format.format.clone()
        } else if !format.format_id.is_empty() {
            format.format_id.clone()
        } else {
            format!("{ext} media")
        };
        let total_bytes = format
            .filesize
            .or(format.filesize_approx)
            .filter(|value| *value > 0);
        let bandwidth = format.tbr.unwrap_or(0.0).max(0.0) as i64 * 1000;
        options.push(YtdlpFormatOption {
            format_id: format.format_id,
            label,
            ext,
            url,
            audio_url,
            file_name: None,
            total_bytes,
            bandwidth,
            width: format.width.unwrap_or(0).max(0),
            height: format.height.unwrap_or(0).max(0),
            has_video,
            has_audio,
            video_codec: format.vcodec,
            audio_codec: format.acodec,
        });
    }
    if options.is_empty() {
        return Err(YtdlpResolveError::EmptyResult);
    }
    let selected_index = options
        .iter()
        .enumerate()
        .max_by_key(|(_, option)| (option.height, option.bandwidth))
        .map(|(index, _)| index)
        .unwrap_or(0);
    Ok(YtdlpResolution {
        title: raw.title,
        webpage_url: raw.webpage_url,
        formats: options,
        selected_index,
    })
}

async fn read_limited<R: AsyncRead + Unpin>(
    reader: Option<R>,
    limit: usize,
) -> std::io::Result<(Vec<u8>, bool)> {
    let Some(reader) = reader else {
        return Ok((Vec::new(), false));
    };
    let mut limited = reader.take(limit.saturating_add(1) as u64);
    let mut data = Vec::new();
    limited.read_to_end(&mut data).await?;
    let truncated = data.len() > limit;
    if truncated {
        data.truncate(limit);
    }
    Ok((data, truncated))
}

async fn cleanup_dir(path: &Path) {
    if let Err(error) = tokio::fs::remove_dir_all(path).await
        && error.kind() != std::io::ErrorKind::NotFound
    {
        crate::logger::report_warning("components", "remove_ytdlp_resolve_temp", &error);
    }
}

/// Resolve an explicitly user-submitted URL through the configured yt-dlp.
///
/// The returned formats are structured inputs for the normal queue path; this
/// function itself never creates a task or silently redirects ordinary HTTP
/// downloads.
pub async fn resolve_with_ytdlp(
    db: &Db,
    data_dir: &Path,
    url: &str,
    options: YtdlpResolveOptions,
    cancel: CancellationToken,
) -> Result<YtdlpResolution, YtdlpResolveError> {
    let binary = resolve_ytdlp(db, data_dir).await;
    resolve_with_ytdlp_binary(binary.as_deref(), url, options, cancel).await
}

pub(crate) async fn resolve_with_ytdlp_binary(
    binary: Option<&Path>,
    url: &str,
    options: YtdlpResolveOptions,
    cancel: CancellationToken,
) -> Result<YtdlpResolution, YtdlpResolveError> {
    let Some(binary) = binary else {
        return Err(YtdlpResolveError::MissingTool);
    };
    if !binary.is_absolute() || !binary.is_file() {
        return Err(YtdlpResolveError::UntrustedTool);
    }
    let upstream = options
        .proxy
        .as_deref()
        .map(UpstreamProxy::parse)
        .transpose()
        .map_err(YtdlpResolveError::Unsupported)?;
    let proxy = TargetFilterProxy::start(upstream, TargetPolicy::public())
        .await
        .map_err(|error| YtdlpResolveError::Spawn(io_error_code(&error)))?;
    let args = build_ytdlp_args_with_proxy(url, &options, Some(&proxy.url()))?;
    let workdir = std::env::temp_dir().join(format!(
        "fluxdown-ytdlp-resolve-{}-{}",
        std::process::id(),
        uuid::Uuid::new_v4()
    ));
    tokio::fs::create_dir_all(&workdir)
        .await
        .map_err(|error| YtdlpResolveError::Spawn(io_error_code(&error)))?;
    let mut command = tokio::process::Command::new(binary);
    crate::proc::no_console_window(&mut command);
    command
        .current_dir(&workdir)
        .env("YTDLP_NO_PLUGINS", "1")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .kill_on_drop(true)
        .args(&args);
    let mut child = match command.spawn() {
        Ok(child) => child,
        Err(error) => {
            cleanup_dir(&workdir).await;
            return Err(YtdlpResolveError::Spawn(io_error_code(&error)));
        }
    };
    let max_output = options.max_output_bytes.max(1024);
    let stdout_task = tokio::spawn(read_limited(child.stdout.take(), max_output));
    let stderr_task = tokio::spawn(read_limited(child.stderr.take(), 16 * 1024));
    let mut wait_task = tokio::spawn(async move { child.wait().await });
    let status = tokio::select! {
        result = &mut wait_task => result,
        _ = cancel.cancelled() => {
            wait_task.abort();
            let _ = wait_task.await;
            stdout_task.abort();
            stderr_task.abort();
            cleanup_dir(&workdir).await;
            return Err(YtdlpResolveError::Cancelled);
        }
        _ = tokio::time::sleep(options.timeout) => {
            wait_task.abort();
            let _ = wait_task.await;
            stdout_task.abort();
            stderr_task.abort();
            cleanup_dir(&workdir).await;
            return Err(YtdlpResolveError::Timeout(options.timeout));
        }
    };
    let status =
        match status.map_err(|_| YtdlpResolveError::Internal("process task failed".to_owned()))? {
            Ok(status) => status,
            Err(error) => {
                stdout_task.abort();
                stderr_task.abort();
                cleanup_dir(&workdir).await;
                return Err(YtdlpResolveError::Spawn(io_error_code(&error)));
            }
        };
    let stdout = stdout_task
        .await
        .map_err(|_| YtdlpResolveError::Internal("process task failed".to_owned()))?;
    let stderr = stderr_task
        .await
        .map_err(|_| YtdlpResolveError::Internal("process task failed".to_owned()))?;
    cleanup_dir(&workdir).await;
    let (stdout, truncated) =
        stdout.map_err(|error| YtdlpResolveError::Spawn(io_error_code(&error)))?;
    let (stderr, _) = stderr.map_err(|error| YtdlpResolveError::Spawn(io_error_code(&error)))?;
    if truncated {
        return Err(YtdlpResolveError::OutputTooLarge(max_output));
    }
    if !status.success() {
        let stderr = sanitize_error_text(&String::from_utf8_lossy(&stderr));
        return Err(YtdlpResolveError::Exit {
            code: status
                .code()
                .map_or_else(|| "signal".to_owned(), |code| code.to_string()),
            stderr,
        });
    }
    parse_resolution(&stdout)
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used)]
mod tests {
    use super::*;

    #[test]
    fn args_are_individual_and_never_shell_joined() {
        let args = build_ytdlp_args(
            "https://example.test/watch?v=1",
            &YtdlpResolveOptions::default(),
        )
        .expect("args");
        assert_eq!(args[0], "--ignore-config");
        assert!(args.contains(&"--no-cache-dir".to_owned()));
        assert!(args.contains(&"--no-js-runtimes".to_owned()));
        assert_eq!(args.iter().filter(|arg| *arg == "--proxy").count(), 1);
        assert!(args.contains(&"--no-plugin-dirs".to_owned()));
        assert!(!args.iter().any(|arg| arg == "--plugin-dirs"));
        assert_eq!(
            args.iter()
                .position(|arg| arg == "--")
                .and_then(|index| args.get(index + 1))
                .map(String::as_str),
            Some("https://example.test/watch?v=1")
        );
        assert_eq!(args[args.len() - 2], "--");
        assert_eq!(args[args.len() - 1], "https://example.test/watch?v=1");
        assert!(args.iter().all(|arg| !arg.contains(' ')));
    }

    #[test]
    fn unsafe_options_are_rejected_before_spawn() {
        let options = YtdlpResolveOptions {
            cookies: Some("SID=secret".to_owned()),
            ..YtdlpResolveOptions::default()
        };
        assert!(matches!(
            build_ytdlp_args("https://example.test/v", &options),
            Err(YtdlpResolveError::Unsupported(_))
        ));
        let options = YtdlpResolveOptions {
            playlist_item: Some("1".to_owned()),
            ..YtdlpResolveOptions::default()
        };
        assert!(matches!(
            build_ytdlp_args("https://example.test/v", &options),
            Err(YtdlpResolveError::Unsupported(_))
        ));
        for url in [
            "file:///etc/passwd",
            "ftp://example.test/v",
            "https://user@example.test/v",
            "not a url",
        ] {
            assert!(build_ytdlp_args(url, &YtdlpResolveOptions::default()).is_err());
        }
    }

    #[test]
    fn parses_formats_and_selects_best_video_with_audio_pair() {
        let fixture = br#"{
            "title": "Demo",
            "webpage_url": "https://example.test/watch?v=1",
            "formats": [
                {"format_id": "137", "format": "1080p mp4", "ext": "mp4", "url": "https://cdn.example.test/v1080", "vcodec": "avc1", "acodec": "none", "height": 1080, "tbr": 3000, "filesize": 1000},
                {"format_id": "140", "format": "audio m4a", "ext": "m4a", "url": "https://cdn.example.test/a", "vcodec": "none", "acodec": "mp4a", "tbr": 128},
                {"format_id": "18", "format": "360p mp4", "ext": "mp4", "url": "https://cdn.example.test/v360", "vcodec": "avc1", "acodec": "mp4a", "height": 360, "tbr": 700}
            ]
        }"#;
        let result = parse_resolution(fixture).expect("parsed");
        assert_eq!(result.title, "Demo");
        assert_eq!(result.formats.len(), 2);
        assert_eq!(result.selected_index, 0);
        let selected = result.selected().expect("selected");
        assert_eq!(selected.height, 1080);
        assert_eq!(
            selected.audio_url.as_deref(),
            Some("https://cdn.example.test/a")
        );
        assert_eq!(selected.url, "https://cdn.example.test/v1080");
    }

    #[test]
    fn empty_or_non_http_formats_are_rejected() {
        assert!(matches!(
            parse_resolution(br#"{"title":"x","formats":[]}"#),
            Err(YtdlpResolveError::EmptyResult)
        ));
        assert!(matches!(
            parse_resolution(br#"{"formats":[{"url":"file:///tmp/a","ext":"mp4"}]}"#),
            Err(YtdlpResolveError::EmptyResult)
        ));
        assert!(matches!(
            parse_resolution(b"not json"),
            Err(YtdlpResolveError::InvalidJson(_))
        ));
    }

    #[test]
    fn target_policy_rejects_private_and_loopback_urls() {
        for url in [
            "http://127.0.0.1/video",
            "http://localhost/video",
            "http://[::1]/video",
            "http://10.0.0.5/video",
            "http://192.168.1.8/video",
        ] {
            assert!(!is_public_target_url(url), "{url}");
        }
        assert!(is_public_target_url("https://example.test/video"));
    }

    #[test]
    fn default_labels_prefer_format_then_id_then_ext() {
        let fixture = br#"{
            "formats": [
                {"format_id": "id1", "format": "Nice label", "ext": "mp4", "url": "https://cdn.example.test/1", "vcodec": "avc1", "acodec": "mp4a"},
                {"format_id": "id2", "format": "", "ext": "webm", "url": "https://cdn.example.test/2", "vcodec": "avc1", "acodec": "mp4a"},
                {"format_id": "", "format": "", "ext": "mkv", "url": "https://cdn.example.test/3", "vcodec": "avc1", "acodec": "mp4a"},
                {"format_id": "", "format": "", "ext": "", "url": "https://cdn.example.test/4", "vcodec": "avc1", "acodec": "mp4a"}
            ]
        }"#;
        let result = parse_resolution(fixture).expect("parsed");
        let labels: Vec<&str> = result
            .formats
            .iter()
            .map(|item| item.label.as_str())
            .collect();
        assert_eq!(labels, ["Nice label", "id2", "mkv media", "bin media"]);
    }

    #[tokio::test]
    async fn missing_binary_is_reported_without_spawning() {
        let error = resolve_with_ytdlp_binary(
            None,
            "https://example.test/v",
            YtdlpResolveOptions::default(),
            CancellationToken::new(),
        )
        .await;
        assert!(matches!(error, Err(YtdlpResolveError::MissingTool)));
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn fake_tool_result_timeout_and_cancel_are_bounded() {
        use std::os::unix::fs::PermissionsExt;

        let dir =
            std::env::temp_dir().join(format!("fluxdown-ytdlp-fake-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir_all(&dir).unwrap();
        let fake = dir.join("fake-yt-dlp");
        let script = "#!/bin/sh\nprintf '%s' '{\"title\":\"Demo\",\"webpage_url\":\"https://example.test/v\",\"formats\":[{\"format_id\":\"18\",\"format\":\"360p\",\"ext\":\"mp4\",\"url\":\"https://cdn.example.test/v\",\"vcodec\":\"avc1\",\"acodec\":\"mp4a\",\"height\":360}]}'\n";
        std::fs::write(&fake, script).unwrap();
        std::fs::set_permissions(&fake, std::fs::Permissions::from_mode(0o755)).unwrap();
        let result = resolve_with_ytdlp_binary(
            Some(&fake),
            "https://example.test/watch?v=1",
            YtdlpResolveOptions::default(),
            CancellationToken::new(),
        )
        .await
        .expect("fake resolve");
        assert_eq!(result.title, "Demo");
        assert_eq!(result.selected().expect("selected").height, 360);

        let slow = dir.join("slow-yt-dlp");
        std::fs::write(&slow, "#!/bin/sh\nsleep 5\n").unwrap();
        std::fs::set_permissions(&slow, std::fs::Permissions::from_mode(0o755)).unwrap();
        let timeout = resolve_with_ytdlp_binary(
            Some(&slow),
            "https://example.test/watch?v=1",
            YtdlpResolveOptions {
                timeout: Duration::from_millis(50),
                ..YtdlpResolveOptions::default()
            },
            CancellationToken::new(),
        )
        .await;
        assert!(matches!(timeout, Err(YtdlpResolveError::Timeout(_))));

        let cancel = CancellationToken::new();
        let child = cancel.clone();
        let task = tokio::spawn(async move {
            resolve_with_ytdlp_binary(
                Some(&slow),
                "https://example.test/watch?v=1",
                YtdlpResolveOptions::default(),
                child,
            )
            .await
        });
        tokio::time::sleep(Duration::from_millis(30)).await;
        cancel.cancel();
        assert!(matches!(
            task.await.expect("join"),
            Err(YtdlpResolveError::Cancelled)
        ));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[tokio::test]
    async fn subprocess_receives_plugin_isolation_env_and_args() {
        use std::os::unix::fs::PermissionsExt;

        let dir = std::env::temp_dir().join(format!("fluxdown-ytdlp-env-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir_all(&dir).unwrap();
        let capture = dir.join("capture.txt");
        let fake = dir.join("fake-yt-dlp");
        let script = format!(
            "#!/bin/sh\nprintf '%s\\n' \"$YTDLP_NO_PLUGINS\" > '{}'\nprintf '%s\\n' \"$@\" >> '{}'\nprintf '%s' '{{\"title\":\"Env\",\"formats\":[{{\"format_id\":\"18\",\"format\":\"360p\",\"ext\":\"mp4\",\"url\":\"https://cdn.example.test/v\",\"vcodec\":\"avc1\",\"acodec\":\"mp4a\"}}]}}'\n",
            capture.display(),
            capture.display()
        );
        std::fs::write(&fake, script).unwrap();
        std::fs::set_permissions(&fake, std::fs::Permissions::from_mode(0o755)).unwrap();
        let result = resolve_with_ytdlp_binary(
            Some(&fake),
            "https://example.test/watch?v=1",
            YtdlpResolveOptions::default(),
            CancellationToken::new(),
        )
        .await
        .expect("fake resolve");
        assert_eq!(result.title, "Env");
        let captured = std::fs::read_to_string(&capture).unwrap();
        let mut lines = captured.lines();
        assert_eq!(lines.next(), Some("1"), "YTDLP_NO_PLUGINS must be set");
        let args: Vec<&str> = lines.collect();
        assert!(args.contains(&"--no-plugin-dirs"));
        assert!(args.contains(&"--ignore-config"));
        assert!(args.contains(&"--no-js-runtimes"));
        assert!(!args.contains(&"--plugin-dirs"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn error_text_redacts_sensitive_values_and_bounds_output() {
        let raw = concat!(
            "ERROR https://user:synthetic-password@host.example/watch?v=SYNTH_QUERY&token=SYNTH_TOKEN#SYNTH_FRAG\n",
            "Authorization: synthetic-auth-value\n",
            "Cookie: synthetic-cookie-value\n",
            "proxy_password=synthetic-proxy-value\n",
            "C:\\Users\\alice\\secret.txt\n",
            "https://cdn.example.test/path?sig=SYNTH_SIG\n",
            "SYNTH_MULTILINE\n",
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        );
        let out = sanitize_error_text(raw);
        for marker in [
            "synthetic-password",
            "SYNTH_QUERY",
            "SYNTH_TOKEN",
            "SYNTH_FRAG",
            "synthetic-auth-value",
            "synthetic-cookie-value",
            "synthetic-proxy-value",
            "SYNTH_SIG",
            "alice",
        ] {
            assert!(!out.contains(marker), "{marker} leaked: {out}");
        }
        assert!(out.chars().count() <= 512);
        assert!(!out.contains('\n'));
        assert!(out.contains("[URL]"));
    }

    #[test]
    fn options_debug_redacts_proxy_password_and_cookie() {
        let options = YtdlpResolveOptions {
            proxy: Some("http://proxyuser:synthetic-proxy-password@proxy.example:8080".to_owned()),
            cookies: Some("synthetic-cookie-value".to_owned()),
            ..YtdlpResolveOptions::default()
        };
        let debug = format!("{options:?}");
        assert!(!debug.contains("synthetic-proxy-password"), "{debug}");
        assert!(!debug.contains("synthetic-cookie-value"), "{debug}");
        assert!(debug.contains("<redacted>"), "{debug}");
    }
}
