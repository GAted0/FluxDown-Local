//! 活动栏「推送通知」页：本机 Webhook 端点与投递记录。
//!
//! 复用 app 常驻的 `SettingsStore` 与既有 agent 会话，不挂载到设置分类或下载页；页面自身只持有
//! 已注入的 store 与翻译器，其余状态全部在 store 里。

use std::rc::Rc;

use fluxdown_ui_i18n::Translator;
use fluxdown_ui_theme::{Pane, active_theme};
use gpui::{
    App, Context, Entity, InteractiveElement as _, IntoElement, ParentElement, Render,
    SharedString, Styled, Window, div, px,
};
use gpui_component::{h_flex, scroll::ScrollableElement as _, v_flex};

use crate::sections::{SectionContext, webhook};
use crate::store::{SettingsErrorKind, SettingsStore};
use crate::ui::{
    CONTENT_PADDING_LEFT, CONTENT_PADDING_RIGHT, field_layout_of, meta_text, page_heading,
};

/// 宿主 / 页面内的窗口动作回调。
pub type WindowAction = Rc<dyn Fn(&mut Window, &mut App)>;

/// 主窗口中的独立「推送通知」页面。
pub struct PushView {
    store: Entity<SettingsStore>,
    translator: Entity<Translator>,
}

impl PushView {
    /// 复用 app 持有的配置存储；关闭设置窗口不影响事件订阅和待保存的修改。
    pub fn new(
        translator: Entity<Translator>,
        store: Entity<SettingsStore>,
        cx: &mut Context<Self>,
    ) -> Self {
        cx.observe(&translator, |_, _, cx| cx.notify()).detach();
        cx.observe(&store, |_, _, cx| cx.notify()).detach();
        Self { store, translator }
    }

    fn feedback(&self, cx: &Context<Self>) -> Option<SharedString> {
        let store = self.store.read(cx);
        let translator = self.translator.read(cx);
        if !store.daemon_connected() {
            return Some(
                translator
                    .text(SettingsErrorKind::Disconnected.i18n_key())
                    .to_owned()
                    .into(),
            );
        }
        store.last_error().map(|error| {
            let mut text = translator.text(error.kind.i18n_key()).to_owned();
            if error.kind == SettingsErrorKind::InvalidArgument && !error.detail.is_empty() {
                text.push_str(": ");
                text.push_str(&error.detail);
            }
            text.into()
        })
    }
}

impl Render for PushView {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let tokens = active_theme(cx).tokens().clone();
        let hairline = active_theme(cx).extended().colors.hairline;
        let surface = active_theme(cx).pane(Pane::Surface);
        let translator = self.translator.read(cx).clone();
        let feedback = self.feedback(cx);

        let ctx = SectionContext {
            store: &self.store,
            translator: &translator,
            open_account: None,
        };
        let sections = [
            webhook::endpoints_group(&ctx, cx),
            webhook::delivery_log_group(&ctx, cx),
        ];
        let layout = field_layout_of(&sections, window, cx);
        let body = v_flex()
            .w_full()
            .gap(tokens.spacing.lg)
            .children(sections.iter().enumerate().map(|(index, section)| {
                section
                    .render("webhooks", index, layout, window, cx)
                    .into_any_element()
            }))
            .into_any_element();
        v_flex()
            .size_full()
            .min_w_0()
            .min_h_0()
            .bg(surface)
            .text_color(tokens.colors.foreground)
            .child(
                h_flex()
                    .flex_none()
                    .w_full()
                    .items_center()
                    .justify_between()
                    .gap(tokens.spacing.lg)
                    .px(px(CONTENT_PADDING_LEFT))
                    .pt(tokens.spacing.lg)
                    .pb(tokens.spacing.md)
                    .border_b_1()
                    .border_color(hairline)
                    .child(div().flex_1().min_w_0().child(page_heading(
                        translator.text("pushNavTitle").to_owned(),
                        translator.text("webhookEmptyDesc").to_owned(),
                        cx,
                    ))),
            )
            .children(feedback.map(|text| {
                meta_text(cx)
                    .px(px(CONTENT_PADDING_LEFT))
                    .py(tokens.spacing.sm)
                    .text_color(tokens.colors.destructive)
                    .child(text)
            }))
            .child(
                v_flex()
                    .id("push-body")
                    .flex_1()
                    .min_h_0()
                    .w_full()
                    .pl(px(CONTENT_PADDING_LEFT))
                    .pr(px(CONTENT_PADDING_RIGHT))
                    .pt(tokens.spacing.lg + tokens.spacing.xs)
                    .pb(tokens.spacing.xl)
                    .overflow_y_scrollbar()
                    .child(body),
            )
    }
}

#[cfg(test)]
mod tests {
    use std::collections::BTreeMap;
    use std::sync::{Arc, Mutex};

    use fluxdown_protocol::{AgentSnapshot, DaemonConfigSnapshot, DaemonSnapshot};
    use fluxdown_ui_i18n::I18nCatalog;
    use gpui::{AppContext as _, TestAppContext};
    use serde_json::Value;

    use super::PushView;
    use crate::port::{PortFuture, SettingsPort};
    use crate::sections::webhook;
    use crate::store::SettingsStore;

    #[derive(Default)]
    struct RecordingPort {
        calls: Mutex<Vec<&'static str>>,
    }

    impl SettingsPort for RecordingPort {
        fn call(&self, method: &'static str, _params: Value) -> PortFuture<Value> {
            self.calls.lock().expect("recording port lock").push(method);
            Box::pin(async { Ok(Value::Null) })
        }
    }

    /// 已连接且仅有本机 Webhook 端点时，打开通知页不会发任何 RPC（包括旧的云端自动刷新）。
    #[gpui::test]
    fn webhook_only_page_does_not_issue_cloud_rpc(cx: &mut TestAppContext) {
        cx.update(|cx| {
            gpui_component::init(cx);
            fluxdown_ui_theme::init(cx);
        });
        let port = Arc::new(RecordingPort::default());
        let settings_port: Arc<dyn SettingsPort> = port.clone();
        let endpoints = r#"[{"id":"local","url":"https://x.test","events":["task.completed"]}]"#;
        let snapshot = AgentSnapshot {
            daemon: DaemonSnapshot {
                config: DaemonConfigSnapshot {
                    values: BTreeMap::from([(
                        webhook::ENDPOINTS_KEY.to_owned(),
                        endpoints.to_owned(),
                    )]),
                    ..Default::default()
                },
                ..Default::default()
            },
            daemon_connected: true,
            ..Default::default()
        };
        let (_root, window_cx) = cx.add_window_view(|window, cx| {
            let translator =
                cx.new(|_| I18nCatalog::load_embedded().expect("i18n").translator("en"));
            let store = cx.new(|cx| {
                let mut store = SettingsStore::new(settings_port.clone());
                store.replace_snapshot(&snapshot, cx);
                store
            });
            let view = cx.new(|cx| PushView::new(translator, store, cx));
            gpui_component::Root::new(view, window, cx)
        });
        window_cx.refresh().expect("draw webhook page");
        let calls = port.calls.lock().expect("recording port lock");
        assert!(calls.is_empty(), "PushView issued RPCs: {calls:?}");
    }
}
