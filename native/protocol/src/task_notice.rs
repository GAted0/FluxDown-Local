//! 任务生命周期语义事件 wire 契约。

use serde::{Deserialize, Serialize};

/// 一条任务生命周期语义事件（与引擎 webhook 事件同源同语义）。
#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[cfg_attr(feature = "openapi", derive(utoipa::ToSchema))]
#[serde(rename_all = "camelCase")]
pub struct TaskNoticeDto {
    /// 事件唯一 ID（UUID v4）。
    pub delivery_id: String,
    /// webhook wire 名：`task.created` / `task.started` / `task.completed` /
    /// `task.failed` / `task.paused` / `queue.started` / `queue.drained`。
    pub event: String,
    pub timestamp_ms: i64,
    pub queue_id: String,
    pub queue_name: String,
    /// `queue.started` / `queue.drained` 为 `None`，其余事件必有。
    #[serde(default)]
    pub task: Option<TaskNoticeTaskDto>,
}

/// [`TaskNoticeDto`] 里的任务快照（字段语义同 `engine::webhook::WebhookTask`）。
#[derive(Clone, Debug, Default, Deserialize, Eq, PartialEq, Serialize)]
#[cfg_attr(feature = "openapi", derive(utoipa::ToSchema))]
#[serde(rename_all = "camelCase")]
pub struct TaskNoticeTaskDto {
    pub id: String,
    pub file_name: String,
    pub url: String,
    pub save_dir: String,
    pub total_bytes: i64,
    pub status: i32,
    pub error_message: String,
}
