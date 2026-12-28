//! 账户状态的全局宿主：一个 [`AccountHost`] 订阅 agent 会话，供设置窗口的账户页、
//! 「添加设备」对话框共享；这里把它的一次性提示落到窗口上——
//! 入站局域网配对请求弹确认框，agent 的 `SessionRevoked` 给一次性通知。

use std::sync::Arc;

use fluxdown_protocol::ErrorReason;
use fluxdown_ui_account::{
    AccountHost, AccountHostEvent, confirm_unpair_by_fingerprint, open_add_device,
    open_link_rename_by_fingerprint, open_pairing_prompt, open_plan_purchase,
};
use fluxdown_ui_components::toast;
use fluxdown_ui_i18n::Translator;
use gpui::{App, AppContext as _, Entity, Window};
use gpui_component::WindowExt as _;

use crate::{
    account_port::AgentAccountPort,
    agent_client::AgentClient,
    app::Desktop,
    session::{AgentSession, attach},
    windows::{WindowRegistry, bring_to_front},
};

/// 创建并装配账户宿主：订阅会话，登记提示落点。
pub(crate) fn install(
    translator: &Entity<Translator>,
    session: &Entity<AgentSession>,
    client: &Arc<AgentClient>,
    cx: &mut App,
) -> Entity<AccountHost> {
    let port = Arc::new(AgentAccountPort::new(client.clone()));
    let host = cx.new(|cx| AccountHost::new(translator.clone(), port, cx));
    cx.subscribe(&host, |host, event, cx| match event {
        AccountHostEvent::PairingRequested(id) => show_pairing_prompt(&host, id, cx),
        AccountHostEvent::SessionRevoked(reason) => notify_session_revoked(&host, *reason, cx),
        AccountHostEvent::DevicePaired { name } => notify_device_paired(&host, name, cx),
        AccountHostEvent::OpenSettingsRequested => {
            let row = Desktop::global(cx)
                .translator
                .read(cx)
                .text("apiServiceLanEnable")
                .to_owned();
            crate::windows::settings::reveal(
                cx,
                fluxdown_ui_settings::SettingsTarget {
                    page: "api",
                    tab: "",
                    row: Some(row.into()),
                },
            );
        }
        AccountHostEvent::SnapshotReplaced => {}
    })
    .detach();
    attach(session, &host, cx);
    host
}

/// 主窗口就绪后补弹窗口尚不存在时被跳过的提示：入站配对请求与会话撤销通知（各一次）。
pub(crate) fn replay_pending(cx: &mut App) {
    let host = Desktop::global(cx).account_host.clone();
    for id in host.read(cx).pending_pairing_requests() {
        show_pairing_prompt(&host, &id, cx);
    }
    if let Some(reason) = host.read(cx).pending_revocation() {
        notify_session_revoked(&host, reason, cx);
    }
}

fn show_pairing_prompt(host: &Entity<AccountHost>, id: &str, cx: &mut App) {
    let Some(handle) = WindowRegistry::overlay_window(cx) else {
        // 只剩托盘 / 没有承载窗口：打开并聚焦主窗口；新窗口就绪后 `replay_pending` 补弹本请求
        // （对端只等 60 秒，不能静默丢失）。
        if host.read(cx).pairing_request(id).is_some() {
            cx.defer(crate::windows::main::reveal);
        }
        return;
    };
    let host = host.clone();
    let id = id.to_owned();
    // 重复弹窗由确认框队列按 `session_id` 去重（已显示 / 已排队的请求不会再开）。
    if let Err(error) = handle.update(cx, |_, window, cx| {
        bring_to_front(window, cx);
        open_pairing_prompt(&host, &id, window, cx);
    }) {
        log::debug!("pairing prompt window released before showing: {error:#}");
    }
}

/// 响应方成功反馈：已配对列表出现对端指纹后提示一次；无承载窗口时不补弹（设备已在列表里）。
fn notify_device_paired(host: &Entity<AccountHost>, name: &str, cx: &mut App) {
    let Some(handle) = WindowRegistry::overlay_window(cx) else {
        return;
    };
    let message = host.read(cx).device_paired_message(name, cx);
    if let Err(error) = handle.update(cx, |_, window, cx| {
        window.push_notification(toast::success(message), cx);
    }) {
        log::debug!("window released before paired notification: {error:#}");
    }
}

/// 会话被撤销的一次性通知；没有承载窗口时原因留在宿主里，等主窗口打开后补弹。
fn notify_session_revoked(host: &Entity<AccountHost>, reason: ErrorReason, cx: &mut App) {
    let Some(handle) = WindowRegistry::overlay_window(cx) else {
        return;
    };
    let message = host.read(cx).session_revoked_message(reason, cx);
    let shown = handle
        .update(cx, |_, window, cx| {
            window.push_notification(toast::warning(message), cx);
        })
        .is_ok();
    if shown {
        host.update(cx, |host, _| {
            host.take_pending_revocation();
        });
    }
}

/// 侧栏「添加设备」入口：在触发它的窗口里打开对话框。
pub(crate) fn open_add_device_dialog(window: &mut Window, cx: &mut App) {
    let host = Desktop::global(cx).account_host.clone();
    open_add_device(&host, window, cx);
}

/// AI 助手「开通会员」卡片入口：打开套餐购买对话框（选套餐 → 扫码 → 成功）。
pub(crate) fn open_plan_purchase_dialog(window: &mut Window, cx: &mut App) {
    let host = Desktop::global(cx).account_host.clone();
    open_plan_purchase(&host, window, cx);
}

/// 侧栏直连设备「重命名」入口。
pub(crate) fn open_link_rename_dialog(fingerprint: String, window: &mut Window, cx: &mut App) {
    let host = Desktop::global(cx).account_host.clone();
    open_link_rename_by_fingerprint(&host, &fingerprint, window, cx);
}

/// 侧栏直连设备「解除配对」入口。
pub(crate) fn confirm_link_unpair(fingerprint: String, window: &mut Window, cx: &mut App) {
    let host = Desktop::global(cx).account_host.clone();
    confirm_unpair_by_fingerprint(&host, &fingerprint, window, cx);
}
