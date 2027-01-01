//! 跨窗口共享的局域网配对状态：设置窗口的配对设备页、「添加设备」对话框与入站配对确认框
//! 读同一份数据；需要窗口的一次性提示（入站配对请求、已配对成功）以事件抛给 app，由 app 选窗口展示。

use std::sync::Arc;

use fluxdown_protocol::{AgentSnapshot, LinkPairingRequestDto, ServiceEvent};
use fluxdown_ui_i18n::Translator;
use gpui::{Context, Entity, EventEmitter, SharedString};

use crate::controller::AccountController;
use crate::AccountPort;

/// 需要 app 在某个窗口里展示的一次性提示。
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum AccountHostEvent {
    /// 收到新的入站配对请求（`session_id`）：应弹出确认框。
    PairingRequested(String),
    /// 收到连接后的全量快照（配对设备页据此清除旧错误）。
    SnapshotReplaced,
    /// 用户在「添加设备」对话框里点了「前往设置」：由 app 打开设置窗口并定位到
    /// 「API 服务 → 允许局域网 / 组网访问」。
    OpenSettingsRequested,
    /// 本机批准的入站配对已真正完成（已配对列表出现了对端指纹）：应提示一次「已配对」。
    DevicePaired { name: String },
}

/// 等待已配对列表确认的最长时间（超过对端决定窗口 60 秒后仍无结果即视为未配成）。
const AWAITED_PAIRING_TTL_MS: i64 = 90_000;

/// 本机已批准、正等待对端指纹出现在已配对列表的入站配对。
struct AwaitedPairing {
    fingerprint: String,
    name: String,
    /// 登记时该指纹已有的 `paired_at`（重新配对以更新的 `paired_at` 判定完成）。
    baseline_paired_at: Option<i64>,
    deadline_unix_ms: i64,
}

pub struct AccountHost {
    translator: Entity<Translator>,
    pub(crate) controller: AccountController,
    /// 本机已批准、正等待已配对列表出现对端指纹的入站配对。
    awaited_pairings: Vec<AwaitedPairing>,
}

impl EventEmitter<AccountHostEvent> for AccountHost {}

impl AccountHost {
    pub fn new(
        translator: Entity<Translator>,
        port: Arc<dyn AccountPort>,
        cx: &mut Context<Self>,
    ) -> Self {
        cx.observe(&translator, |_, _, cx| cx.notify()).detach();
        Self {
            translator,
            controller: AccountController::new(port),
            awaited_pairings: Vec::new(),
        }
    }

    /// 请求 app 打开设置窗口的「允许局域网 / 组网访问」行。
    pub(crate) fn request_open_lan_settings(&self, cx: &mut Context<Self>) {
        cx.emit(AccountHostEvent::OpenSettingsRequested);
    }

    /// 「已配对 {device}」提示文案。
    #[must_use]
    pub fn device_paired_message(&self, name: &str, cx: &gpui::App) -> SharedString {
        crate::t_with(
            self.translator.read(cx),
            "localPairingPaired",
            &[("device", name)],
        )
    }

    /// 承载确认框的窗口被关闭而请求仍在等待：把仍有效的请求重新抛给 app 选窗口再弹。
    pub(crate) fn reemit_pairing_requests(&self, ids: Vec<String>, cx: &mut Context<Self>) {
        for id in ids {
            if self.pairing_request(&id).is_some() {
                cx.emit(AccountHostEvent::PairingRequested(id));
            }
        }
    }

    pub fn replace_snapshot(&mut self, snapshot: &AgentSnapshot, cx: &mut Context<Self>) {
        let transition = self.controller.replace_snapshot(snapshot);
        cx.emit(AccountHostEvent::SnapshotReplaced);
        self.emit_transition(transition, cx);
        self.resolve_awaited_pairings(cx);
        cx.notify();
    }

    pub fn apply_event(&mut self, event: &ServiceEvent, cx: &mut Context<Self>) {
        let transition = self.controller.apply_event(event);
        let changed = transition.changed;
        self.emit_transition(transition, cx);
        self.resolve_awaited_pairings(cx);
        if changed {
            cx.notify();
        }
    }

    /// 本机批准入站请求之前登记：之后已配对列表里出现该指纹（或其 `paired_at` 比登记时更新，
    /// 即同一指纹重新配对）才发 [`AccountHostEvent::DevicePaired`]——批准只是提交本机决定，
    /// 对端仍可能拒绝，不能据此报成功。
    pub(crate) fn await_pairing(&mut self, fingerprint: &str, name: &str) {
        let baseline = self
            .controller
            .linked_devices()
            .iter()
            .find(|device| device.fingerprint == fingerprint)
            .map(|device| device.paired_at);
        self.awaited_pairings
            .retain(|awaited| awaited.fingerprint != fingerprint);
        self.awaited_pairings.push(AwaitedPairing {
            fingerprint: fingerprint.to_owned(),
            name: name.to_owned(),
            baseline_paired_at: baseline,
            deadline_unix_ms: crate::link::now_unix_ms() + AWAITED_PAIRING_TTL_MS,
        });
    }

    /// 批准失败 / 请求被取消：不再等待。
    pub(crate) fn cancel_awaited_pairing(&mut self, fingerprint: &str) {
        self.awaited_pairings
            .retain(|awaited| awaited.fingerprint != fingerprint);
    }

    fn resolve_awaited_pairings(&mut self, cx: &mut Context<Self>) {
        if self.awaited_pairings.is_empty() {
            return;
        }
        let now = crate::link::now_unix_ms();
        let linked = self.controller.linked_devices();
        let mut paired = Vec::new();
        self.awaited_pairings.retain(|awaited| {
            let done = linked.iter().find(|device| {
                device.fingerprint == awaited.fingerprint
                    && awaited
                        .baseline_paired_at
                        .is_none_or(|baseline| device.paired_at > baseline)
            });
            if let Some(device) = done {
                let name = if device.name.is_empty() {
                    awaited.name.clone()
                } else {
                    device.name.clone()
                };
                paired.push(name);
                return false;
            }
            awaited.deadline_unix_ms > now
        });
        for name in paired {
            cx.emit(AccountHostEvent::DevicePaired { name });
        }
    }

    pub fn mark_stale(&mut self, cx: &mut Context<Self>) {
        self.controller.mark_stale();
        cx.notify();
    }

    fn emit_transition(
        &mut self,
        transition: crate::controller::Transition,
        cx: &mut Context<Self>,
    ) {
        for id in transition.new_pairing_requests {
            cx.emit(AccountHostEvent::PairingRequested(id));
        }
    }

    #[must_use]
    pub(crate) fn translator(&self) -> &Entity<Translator> {
        &self.translator
    }

    #[must_use]
    pub(crate) fn port(&self) -> Arc<dyn AccountPort> {
        self.controller.port()
    }

    /// 仍在等待确认的入站请求（已被对端取消 / 过期后为 `None`）。
    #[must_use]
    pub fn pairing_request(&self, session_id: &str) -> Option<LinkPairingRequestDto> {
        self.controller
            .pairing_requests()
            .iter()
            .find(|request| request.session_id == session_id)
            .cloned()
    }

    /// 入站配对请求的本机截止时刻（Unix 毫秒）：收到时刻 + `ttlMs`，免疫远端主机的时钟偏差。
    #[must_use]
    pub fn pairing_deadline_ms(&self, session_id: &str) -> Option<i64> {
        self.controller.pairing_deadline_ms(session_id)
    }

    /// 当前全部待确认的入站请求 ID（app 在窗口就绪后补弹启动前已存在的请求）。
    #[must_use]
    pub fn pending_pairing_requests(&self) -> Vec<String> {
        self.controller
            .pairing_requests()
            .iter()
            .map(|request| request.session_id.clone())
            .collect()
    }
}
