use fluxdown_protocol::{YtdlpEnqueueParams, YtdlpFormatDto, YtdlpResolveResponse};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(super) enum MediaResolveStatus {
    #[default]
    Idle,
    Loading,
    Ready,
    Empty,
    MissingTool,
    Failed,
}

#[derive(Default)]
pub(super) struct MediaResolveState {
    generation: u64,
    pub(super) status: MediaResolveStatus,
    pub(super) response: Option<YtdlpResolveResponse>,
    pub(super) selected_format: Option<String>,
    pub(super) failure: Option<String>,
    pub(super) enqueueing: bool,
    pub(super) task: Option<gpui::Task<()>>,
    pub(super) enqueue_task: Option<gpui::Task<()>>,
}

impl MediaResolveState {
    pub(super) fn begin(&mut self) -> u64 {
        self.generation = self.generation.wrapping_add(1);
        self.status = MediaResolveStatus::Loading;
        self.response = None;
        self.selected_format = None;
        self.failure = None;
        self.enqueueing = false;
        let _ = self.task.take();
        let _ = self.enqueue_task.take();
        self.generation
    }

    pub(super) fn cancel(&mut self) {
        self.generation = self.generation.wrapping_add(1);
        self.status = MediaResolveStatus::Idle;
        self.response = None;
        self.selected_format = None;
        self.failure = None;
        self.enqueueing = false;
        let _ = self.task.take();
        let _ = self.enqueue_task.take();
    }

    pub(super) fn finish_resolve(
        &mut self,
        generation: u64,
        result: Result<YtdlpResolveResponse, String>,
    ) -> bool {
        if generation != self.generation {
            return false;
        }
        match result {
            Ok(response) if response.formats.is_empty() => {
                self.response = Some(response);
                self.selected_format = None;
                self.status = MediaResolveStatus::Empty;
            }
            Ok(response) => {
                self.selected_format = response
                    .formats
                    .get(response.default_index)
                    .or_else(|| response.formats.first())
                    .map(|format| format.format_id.clone());
                self.response = Some(response);
                self.status = MediaResolveStatus::Ready;
            }
            Err(message) => {
                self.status = if missing_tool(&message) {
                    MediaResolveStatus::MissingTool
                } else {
                    MediaResolveStatus::Failed
                };
                self.failure = Some(message);
            }
        }
        true
    }

    pub(super) fn select_format(&mut self, format_id: &str) {
        let Some(response) = self.response.as_ref() else {
            return;
        };
        if response
            .formats
            .iter()
            .any(|format| format.format_id == format_id)
        {
            self.selected_format = Some(format_id.to_owned());
        }
    }

    pub(super) fn selected_format(&self) -> Option<&YtdlpFormatDto> {
        let response = self.response.as_ref()?;
        let selected = self.selected_format.as_deref()?;
        response
            .formats
            .iter()
            .find(|format| format.format_id == selected)
    }

    pub(super) fn begin_enqueue(
        &mut self,
        url: &str,
        save_dir: &str,
        batch_id: &str,
    ) -> Option<YtdlpEnqueueParams> {
        if self.status != MediaResolveStatus::Ready || self.enqueueing {
            return None;
        }
        let format_id = self.selected_format.clone()?;
        self.enqueueing = true;
        Some(YtdlpEnqueueParams {
            batch_id: batch_id.to_owned(),
            url: url.to_owned(),
            save_dir: save_dir.to_owned(),
            queue_id: String::new(),
            format_id: Some(format_id),
            start_paused: false,
        })
    }

    pub(super) fn finish_enqueue(&mut self, result: Result<(), String>) -> bool {
        self.enqueueing = false;
        match result {
            Ok(()) => true,
            Err(message) => {
                self.failure = Some(message);
                false
            }
        }
    }
}

fn missing_tool(message: &str) -> bool {
    let lower = message.to_ascii_lowercase();
    lower.contains("yt-dlp")
        && (lower.contains("missing")
            || lower.contains("not configured")
            || lower.contains("not found")
            || lower.contains("unavailable"))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn response(default_index: usize) -> YtdlpResolveResponse {
        YtdlpResolveResponse {
            title: "Demo".to_owned(),
            webpage_url: "https://example.test/watch?v=1".to_owned(),
            default_index,
            formats: vec![
                YtdlpFormatDto {
                    format_id: "18".to_owned(),
                    label: "360p".to_owned(),
                    ext: "mp4".to_owned(),
                    url: "https://cdn.example.test/18".to_owned(),
                    has_video: true,
                    has_audio: true,
                    ..YtdlpFormatDto::default()
                },
                YtdlpFormatDto {
                    format_id: "137".to_owned(),
                    label: "1080p".to_owned(),
                    ext: "mp4".to_owned(),
                    url: "https://cdn.example.test/137".to_owned(),
                    has_video: true,
                    has_audio: false,
                    ..YtdlpFormatDto::default()
                },
            ],
        }
    }

    #[test]
    fn preview_selects_default_and_ignores_stale_generation() {
        let mut state = MediaResolveState::default();
        let first = state.begin();
        let second = state.begin();
        assert!(!state.finish_resolve(first, Ok(response(0))));
        assert_eq!(state.status, MediaResolveStatus::Loading);
        assert!(state.finish_resolve(second, Ok(response(1))));
        assert_eq!(state.status, MediaResolveStatus::Ready);
        assert_eq!(state.selected_format.as_deref(), Some("137"));
    }

    #[test]
    fn empty_and_missing_tool_are_distinct_and_cancel_invalidates() {
        let mut state = MediaResolveState::default();
        let generation = state.begin();
        assert!(state.finish_resolve(generation, Ok(YtdlpResolveResponse::default())));
        assert_eq!(state.status, MediaResolveStatus::Empty);
        state.cancel();
        let generation = state.begin();
        assert!(state.finish_resolve(
            generation,
            Err("yt-dlp is not configured".to_owned())
        ));
        assert_eq!(state.status, MediaResolveStatus::MissingTool);
        state.cancel();
        let generation = state.begin();
        assert!(state.finish_resolve(generation, Err("network failed".to_owned())));
        assert_eq!(state.status, MediaResolveStatus::Failed);
    }

    #[test]
    fn selection_builds_one_confirmed_enqueue_only() {
        let mut state = MediaResolveState::default();
        let generation = state.begin();
        assert!(state.finish_resolve(generation, Ok(response(0))));
        state.select_format("137");
        let params = state
            .begin_enqueue("https://example.test/watch?v=1", "/downloads", "batch-1")
            .expect("enqueue params");
        assert_eq!(params.format_id.as_deref(), Some("137"));
        assert_eq!(params.save_dir, "/downloads");
        assert_eq!(params.batch_id, "batch-1");
        assert!(state
            .begin_enqueue("https://example.test/watch?v=1", "/downloads", "batch-2")
            .is_none());
        assert!(state.finish_enqueue(Ok(())));
    }
}
