//! 局域网已配对设备对话框：重命名与解除配对确认。
//!
//! 全部以 `Entity<AccountHost>` 为入口，可从设置窗口的配对设备页或下载页侧栏打开。

use fluxdown_protocol::{LinkDeviceInfo, LinkDeviceParams, LinkRenameParams};
use fluxdown_ui_components::toast;
use fluxdown_ui_components::{
    BusyExt as _, ControlExt as _, DialogIntent, dialog_footer, dialog_title, field_error, form,
    form_field,
};
use fluxdown_ui_theme::active_theme;
use gpui::{
    App, AppContext as _, ClickEvent, Context, Entity, IntoElement, ParentElement, Render,
    SharedString, Styled, Window, prelude::FluentBuilder as _,
};
use gpui_component::{
    Disableable as _, WindowExt as _,
    button::{Button, ButtonVariants as _},
    h_flex,
    input::{Input, InputEvent, InputState},
    v_flex,
};

use crate::device_list::normalize_device_name;
use crate::errors::{ErrorContext, error_text};
use crate::host::AccountHost;
use crate::{AccountCommand, t, t_with};

fn translated(host: &Entity<AccountHost>, key: &str, cx: &App) -> SharedString {
    t(host.read(cx).translator().read(cx), key)
}

// ───────────────────────── 重命名 ─────────────────────────

struct RenameDialog {
    host: Entity<AccountHost>,
    fingerprint: String,
    input: Entity<InputState>,
    hint: Option<SharedString>,
    busy: bool,
    error: Option<SharedString>,
}

/// 重命名已配对的直连设备：输入框预填当前生效名，留空恢复对方自报名。
pub(crate) fn open_link_rename(
    host: &Entity<AccountHost>,
    device: &LinkDeviceInfo,
    window: &mut Window,
    cx: &mut App,
) {
    let hint = translated(host, "linkedDeviceRenameHint", cx);
    let title = translated(host, "accountDeviceRenameTitle", cx);
    let initial = device
        .custom_name
        .clone()
        .unwrap_or_else(|| device.name.clone());
    let name = SharedString::from(initial);
    let host = host.clone();
    let fingerprint = device.fingerprint.clone();
    let view = cx.new(|cx| {
        let input = cx.new(|cx| InputState::new(window, cx).default_value(name));
        cx.subscribe_in(
            &input,
            window,
            |this: &mut RenameDialog, _, event, window, cx| {
                if matches!(event, InputEvent::PressEnter { .. }) {
                    this.submit(window, cx);
                }
            },
        )
        .detach();
        RenameDialog {
            host,
            fingerprint,
            input,
            hint: Some(hint),
            busy: false,
            error: None,
        }
    });
    let input = view.read(cx).input.clone();
    window.open_dialog(cx, move |dialog, _, cx| {
        let view = view.clone();
        dialog
            .title(dialog_title(title.clone(), cx))
            .w(active_theme(cx).text_extent(440.))
            // 回车由输入框 `PressEnter` 提交；默认 Confirm 会抢先关窗。
            .on_ok(|_, _, _| false)
            .content(move |content, _, _| content.child(view.clone()))
    });
    input.update(cx, |input, cx| input.focus(window, cx));
}

impl RenameDialog {
    fn submit(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        if self.busy {
            return;
        }
        let raw = self.input.read(cx).value().to_string();
        let name = if raw.trim().is_empty() {
            None
        } else {
            let Some(name) = normalize_device_name(&raw) else {
                self.error = Some(translated(&self.host, "accountDeviceRenameInvalid", cx));
                cx.notify();
                return;
            };
            Some(name)
        };
        let params = serde_json::to_value(LinkRenameParams {
            fingerprint: self.fingerprint.clone(),
            name,
        })
        .unwrap_or_default();
        self.busy = true;
        self.error = None;
        cx.notify();
        let future = self.host.read(cx).port().execute(AccountCommand::Link {
            method: fluxdown_protocol::method::AGENT_LINK_RENAME,
            params,
        });
        cx.spawn_in(window, async move |this, cx| {
            let result = future.await;
            let Ok(()) = this.update_in(cx, |this, window, cx| {
                this.busy = false;
                match result {
                    Ok(_) => window.close_dialog(cx),
                    Err(error) => {
                        this.error = Some(error_text(
                            this.host.read(cx).translator().read(cx),
                            &error,
                            ErrorContext::General,
                        ));
                    }
                }
                cx.notify();
            }) else {
                // 对话框或窗口已释放，停止回写异步结果。
                return;
            };
        })
        .detach();
    }
}

impl Render for RenameDialog {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let tokens = active_theme(cx).tokens().clone();
        v_flex()
            .w_full()
            .gap(tokens.spacing.lg)
            .child(form(cx).child(form_field(
                translated(&self.host, "accountFieldDeviceName", cx),
                Input::new(&self.input).control(cx).w_full(),
                self.hint.clone(),
                cx,
            )))
            .when_some(self.error.clone(), |column, error| {
                column.child(field_error(error, cx))
            })
            .child(
                h_flex()
                    .w_full()
                    .justify_end()
                    .gap(tokens.spacing.sm)
                    .child(
                        Button::new("account-device-rename-cancel")
                            .outline()
                            .label(translated(&self.host, "cancel", cx))
                            .control(cx)
                            .disabled(self.busy)
                            .on_click(|_, window, cx| window.close_dialog(cx)),
                    )
                    .child(
                        Button::new("account-device-rename-submit")
                            .primary()
                            .label(translated(&self.host, "confirm", cx))
                            .control(cx)
                            .busy(self.busy)
                            .disabled(self.busy)
                            .on_click(cx.listener(|this, _: &ClickEvent, window, cx| {
                                this.submit(window, cx);
                            })),
                    ),
            )
    }
}

// ───────────────────────── 解除配对 ─────────────────────────

/// 解除局域网配对确认。
pub(crate) fn confirm_unpair(
    host: &Entity<AccountHost>,
    device: &LinkDeviceInfo,
    window: &mut Window,
    cx: &mut App,
) {
    let translator = host.read(cx).translator().read(cx).clone();
    let title = t(&translator, "linkedDeviceRemoveTitle");
    let description = t_with(
        &translator,
        "linkedDeviceRemoveDesc",
        &[("name", &device.name)],
    );
    let ok = t(&translator, "linkedDeviceRemove");
    let cancel = t(&translator, "cancel");
    let host = host.clone();
    let fingerprint = device.fingerprint.clone();
    window.open_alert_dialog(cx, move |alert, _, cx| {
        let host = host.clone();
        let fingerprint = fingerprint.clone();
        alert
            .title(dialog_title(title.clone(), cx))
            .description(description.clone())
            .footer(dialog_footer(
                Some(cancel.clone()),
                ok.clone(),
                DialogIntent::Destructive,
                cx,
            ))
            .on_ok(move |_, window, cx| {
                let params = serde_json::to_value(LinkDeviceParams {
                    fingerprint: fingerprint.clone(),
                })
                .unwrap_or_default();
                let future = host.read(cx).port().execute(AccountCommand::Link {
                    method: fluxdown_protocol::method::AGENT_LINK_REMOVE,
                    params,
                });
                let host = host.clone();
                window
                    .spawn(cx, async move |cx| {
                        if let Err(error) = future.await {
                            let Ok(()) = cx.update(|window, cx| {
                                let message = error_text(
                                    host.read(cx).translator().read(cx),
                                    &error,
                                    ErrorContext::General,
                                );
                                window.push_notification(toast::error(message), cx);
                            }) else {
                                // 对话框或窗口已释放，结束回调，不再更新状态。
                                return;
                            };
                        }
                    })
                    .detach();
                true
            })
    });
}

/// 按指纹打开直连设备重命名（下载页侧栏入口）；设备已不在名册则不动作。
pub fn open_link_rename_by_fingerprint(
    host: &Entity<AccountHost>,
    fingerprint: &str,
    window: &mut Window,
    cx: &mut App,
) {
    if let Some(device) = linked_device(host, fingerprint, cx) {
        open_link_rename(host, &device, window, cx);
    }
}

/// 按指纹打开解除配对确认（下载页侧栏入口）；设备已不在名册则不动作。
pub fn confirm_unpair_by_fingerprint(
    host: &Entity<AccountHost>,
    fingerprint: &str,
    window: &mut Window,
    cx: &mut App,
) {
    if let Some(device) = linked_device(host, fingerprint, cx) {
        confirm_unpair(host, &device, window, cx);
    }
}

fn linked_device(
    host: &Entity<AccountHost>,
    fingerprint: &str,
    cx: &App,
) -> Option<LinkDeviceInfo> {
    host.read(cx)
        .controller
        .linked_devices()
        .iter()
        .find(|device| device.fingerprint == fingerprint)
        .cloned()
}
