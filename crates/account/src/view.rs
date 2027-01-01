//! 设置窗口的配对设备页：只展示局域网已配对设备与「添加设备」入口。
//!
//! FluxCloud 账号资料、登录、云设备、套餐与服务器地址卡片已移除。

use std::sync::Arc;

use fluxdown_ui_components::BusyHold;
use fluxdown_ui_i18n::Translator;
use fluxdown_ui_theme::active_theme;
use gpui::{
    App, Context, Entity, IntoElement, ParentElement, Render, SharedString, Styled, Subscription,
    Window, div, px,
};

use crate::controller::AccountController;
use crate::errors::{ErrorContext, error_text};
use crate::host::{AccountHost, AccountHostEvent};
use crate::pages;
use crate::{AccountCommand, AccountPort};

/// 顶部居中卡片列的最大宽度。
const CONTENT_MAX_WIDTH: f32 = 760.;

pub struct AccountView {
    translator: Entity<Translator>,
    host: Entity<AccountHost>,
    last_error: Option<SharedString>,
    /// 已配对设备「刷新」在途。
    linked_refreshing: bool,
    /// 刷新按钮的最短可见保持（本地调用常在一帧内返回，菊花否则不可见）；仅由用户点击启动。
    linked_hold: BusyHold,
    _host_subscription: Subscription,
}

impl AccountView {
    pub fn new(
        translator: Entity<Translator>,
        host: Entity<AccountHost>,
        _window: &mut Window,
        cx: &mut Context<Self>,
    ) -> Self {
        cx.observe(&translator, |_, _, cx| cx.notify()).detach();
        cx.observe(&host, |_, _, cx| cx.notify()).detach();
        let _host_subscription = cx.subscribe(&host, |this, _, event, cx| {
            if matches!(event, AccountHostEvent::SnapshotReplaced) {
                this.last_error = None;
                cx.notify();
            }
        });
        Self {
            translator,
            host,
            last_error: None,
            linked_refreshing: false,
            linked_hold: BusyHold::default(),
            _host_subscription,
        }
    }

    pub(crate) fn controller<'a>(&self, cx: &'a App) -> &'a AccountController {
        &self.host.read(cx).controller
    }

    pub(crate) fn port(&self, cx: &App) -> Arc<dyn AccountPort> {
        self.host.read(cx).port()
    }

    /// 已配对设备「刷新」：探测在线状态；结果经 `LinkedDevicesChanged` 回流。
    pub(crate) fn refresh_linked(&mut self, cx: &mut Context<Self>) {
        if self.linked_refreshing {
            return;
        }
        let future = self.port(cx).execute(AccountCommand::Link {
            method: fluxdown_protocol::method::AGENT_LINK_REFRESH,
            params: serde_json::json!({}),
        });
        self.linked_refreshing = true;
        self.linked_hold.start(cx);
        self.last_error = None;
        cx.notify();
        cx.spawn(async move |this, cx| {
            let result = future.await;
            let Ok(()) = this.update(cx, |this, cx| {
                this.linked_refreshing = false;
                if let Err(error) = result {
                    this.last_error = Some(error_text(
                        this.translator.read(cx),
                        &error,
                        ErrorContext::Pairing,
                    ));
                }
                cx.notify();
            }) else {
                // 配对设备页或窗口已释放，结束回调，不再更新状态。
                return;
            };
        })
        .detach();
    }
}

impl Render for AccountView {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let translator = self.translator.read(cx).clone();
        let tokens = active_theme(cx).tokens().clone();
        let (disabled, linked) = {
            let controller = self.controller(cx);
            (controller.is_stale(), controller.linked_devices().to_vec())
        };
        // 连接断开时只读并提示；恢复后由快照清除。
        let last_error = if disabled {
            Some(crate::t(&translator, "localServiceDisconnected"))
        } else {
            self.last_error.clone()
        };
        let column = div()
            .flex()
            .flex_col()
            .w_full()
            .max_w(px(CONTENT_MAX_WIDTH))
            .gap(tokens.spacing.xl)
            .child(pages::devices::render(
                &translator,
                &tokens,
                &pages::devices::DevicesState {
                    host: &self.host,
                    linked: &linked,
                    disabled,
                    refreshing: self.linked_refreshing || self.linked_hold.is_held(),
                    last_error,
                },
                cx,
            ));

        div()
            .w_full()
            .flex()
            .flex_col()
            .items_center()
            .child(column)
    }
}
