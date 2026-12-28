//! 本机通知分发（与云端推送无关）：把 daemon 的 `TaskNotice` 送给桌面托盘的
//! 任务结果记录、提示音与失败通知，其余 daemon 事件照常并入 agent 事件流。
//!
//! `TaskNotice` 含任务元数据，不进入 UI 事件广播，也不写日志；是否上报云端由
//! 其它消费者自行决定（本模块不依赖云服务、云登录或云通知状态）。

use fluxdown_protocol::{DaemonEvent, TaskNoticeDto};

use crate::event_hub::AgentEventHub;

/// 本地分发一条 daemon 事件。
///
/// 返回 `Some(notice)` 表示这是 `TaskNotice`，调用方可再交给其它消费者（如云端推送）；
/// 返回 `None` 表示事件已并入 agent 事件流，不再交给其它消费者。
pub(crate) fn route_daemon_event(
    events: &AgentEventHub,
    sounds: Option<&crate::sound::SoundSender>,
    failures: Option<&crate::failure_notice::FailureSender>,
    event: DaemonEvent,
) -> Option<TaskNoticeDto> {
    match event {
        DaemonEvent::TaskNotice(notice) => {
            #[cfg(all(windows, feature = "desktop"))]
            events.record_tray_result(&notice);
            if let Some(sounds) = sounds {
                crate::sound::offer(sounds, &notice);
            }
            if let Some(failures) = failures {
                crate::failure_notice::offer(failures, &notice);
            }
            Some(notice)
        }
        event => {
            events.apply_daemon_event(event);
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use fluxdown_protocol::{AgentSnapshot, DaemonEvent, TaskNoticeDto, TaskNoticeTaskDto};

    use super::route_daemon_event;
    use crate::event_hub::AgentEventHub;

    fn notice(delivery_id: &str, event: &str) -> TaskNoticeDto {
        TaskNoticeDto {
            delivery_id: delivery_id.to_owned(),
            event: event.to_owned(),
            timestamp_ms: 0,
            queue_id: "queue".to_owned(),
            queue_name: "default".to_owned(),
            task: Some(TaskNoticeTaskDto {
                id: "task-1".to_owned(),
                file_name: "ubuntu.iso".to_owned(),
                url: String::new(),
                save_dir: String::new(),
                total_bytes: 0,
                status: 0,
                ..TaskNoticeTaskDto::default()
            }),
        }
    }

    #[test]
    fn task_notice_is_dispatched_locally_and_never_leaks_to_ui() {
        let events = AgentEventHub::new(AgentSnapshot::default());
        let (mut ui, _) = events.subscribe_and_snapshot();
        let (sound_sender, mut sound_receiver) = crate::sound::channel();
        let (failure_sender, mut failure_receiver) = crate::failure_notice::channel();

        let routed = route_daemon_event(
            &events,
            Some(&sound_sender),
            Some(&failure_sender),
            DaemonEvent::TaskNotice(notice("d1", "task.completed")),
        )
        .expect("task notice is handed back to other consumers");
        assert_eq!(routed.delivery_id, "d1");
        assert!(ui.try_recv().is_err(), "TaskNotice 不得出现在 agent 事件流");
        assert_eq!(
            sound_receiver.try_recv().ok(),
            Some(crate::sound::SoundKind::TaskCompleted),
            "提示音恰好收到一次"
        );
        assert!(sound_receiver.try_recv().is_err(), "提示音不重复");
        assert!(
            failure_receiver.try_recv().is_err(),
            "完成事件不进入失败通知"
        );

        let routed = route_daemon_event(
            &events,
            Some(&sound_sender),
            Some(&failure_sender),
            DaemonEvent::TaskNotice(notice("d2", "task.failed")),
        )
        .expect("failed notice is handed back too");
        assert_eq!(routed.delivery_id, "d2");
        assert!(ui.try_recv().is_err(), "失败事件同样不进入 agent 事件流");
        assert_eq!(
            failure_receiver.try_recv().ok().map(|failed| failed.name),
            Some("ubuntu.iso".to_owned()),
            "失败通知收到 task.failed"
        );
        assert!(failure_receiver.try_recv().is_err(), "失败通知不重复");
    }

    #[test]
    fn local_dispatch_works_without_cloud_or_sound_consumers() {
        let events = AgentEventHub::new(AgentSnapshot::default());
        let (mut ui, _) = events.subscribe_and_snapshot();

        let routed = route_daemon_event(
            &events,
            None,
            None,
            DaemonEvent::TaskNotice(notice("d3", "task.completed")),
        )
        .expect("notice is still available for other consumers");
        assert_eq!(routed.delivery_id, "d3");
        assert!(ui.try_recv().is_err());
    }

    #[test]
    fn ordinary_daemon_events_are_forwarded_verbatim_to_ui() {
        let events = AgentEventHub::new(AgentSnapshot::default());
        let (mut ui, _) = events.subscribe_and_snapshot();

        let routed = route_daemon_event(
            &events,
            None,
            None,
            DaemonEvent::TaskDeleted {
                task_id: "t".to_owned(),
            },
        );
        assert!(routed.is_none());
        assert!(ui.try_recv().is_ok(), "普通事件照常进入 agent 事件流");
    }
}
