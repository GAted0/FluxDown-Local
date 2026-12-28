// 任务生命周期语义事件 DTO（native/protocol）。

/** 一条任务生命周期语义事件（`DaemonEvent::TaskNotice`，agent 消费、不转发给 UI）。 */
export interface TaskNoticeDto {
  /** 事件唯一 ID（UUID v4）。 */
  deliveryId: string;
  /** `task.created` / `task.started` / `task.completed` / `task.failed` / `task.paused` / `queue.started` / `queue.drained`。 */
  event: string;
  timestampMs: number;
  queueId: string;
  queueName: string;
  /** `queue.started` / `queue.drained` 为 null/缺省，其余事件必有。 */
  task?: TaskNoticeTaskDto | null;
}

export interface TaskNoticeTaskDto {
  id: string;
  fileName: string;
  url: string;
  saveDir: string;
  totalBytes: number;
  status: number;
  errorMessage: string;
}
