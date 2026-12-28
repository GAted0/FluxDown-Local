//! 主窗口状态栏右下角的版本条目（chrome 布局条目 [`VERSION_WIDGET_ID`]）：显示当前版本号。
//! 单击弹出菜单：复制诊断信息（用于问题反馈）、打开日志目录、关于。
//! 官方更新入口（检查更新 / 下载 / 安装 / 跳过版本 / 更新徽标）已移除。

use std::rc::Rc;

use fluxdown_protocol::{APP_VERSION, PROTOCOL_VERSION, UpdateStatusDto};
use fluxdown_ui_components::toast;
use fluxdown_ui_components::{FluxIcon, tabular_numbers};
use fluxdown_ui_i18n::Translator;
use fluxdown_ui_theme::active_theme;
use gpui::{
    Anchor, App, ClipboardItem, Context, Entity, InteractiveElement as _, IntoElement, MouseButton,
    ParentElement as _, Render, SharedString, Styled as _, Window, div, prelude::FluentBuilder as _,
};
use gpui_component::{
    Sizable as _, Size, WindowExt as _,
    button::{Button, ButtonVariants as _},
    h_flex,
    menu::{DropdownMenu as _, PopupMenu, PopupMenuItem},
};

use crate::store::SettingsStore;

/// chrome 布局条目 id（与 Web `web/src/shell/chromeCatalog.ts` 一致）。
pub const VERSION_WIDGET_ID: &str = "appVersion";
/// 编辑布局时的占位 / 拖拽预览文案键。
pub const VERSION_WIDGET_LABEL_KEY: &str = "chromeWidgetVersion";

/// 宿主动作。
pub type VersionHostAction = Rc<dyn Fn(&mut App)>;

/// 版本菜单里需要宿主能力的动作。
#[derive(Clone)]
pub struct VersionHost {
    pub open_logs_folder: VersionHostAction,
    /// 打开设置「关于」页。
    pub open_about: VersionHostAction,
}

pub struct VersionButton {
    store: Entity<SettingsStore>,
    translator: Entity<Translator>,
    host: VersionHost,
    /// 菜单相对条目的锚点：随所在区域变化（状态栏向上弹，顶栏向下弹）。
    anchor: Anchor,
}

impl VersionButton {
    pub fn new(
        translator: Entity<Translator>,
        store: Entity<SettingsStore>,
        host: VersionHost,
        cx: &mut Context<Self>,
    ) -> Self {
        cx.observe(&translator, |_, _, cx| cx.notify()).detach();
        Self {
            store,
            translator,
            host,
            anchor: Anchor::BottomRight,
        }
    }

    /// 版本条目不再因更新状态临时显示；保留接口供 chrome 布局查询。
    #[must_use]
    pub fn needs_attention(&self) -> bool {
        false
    }

    /// 按摆放位置设置菜单锚点；未变化时不写，避免渲染期无条件改写实体。
    pub fn set_anchor(&mut self, anchor: Anchor, cx: &mut Context<Self>) {
        if self.anchor != anchor {
            self.anchor = anchor;
            cx.notify();
        }
    }
}

/// 「复制诊断信息」的纯文本，可直接贴进问题反馈。只含版本、渠道、协议、平台、安装形态与界面
/// 语言——绝不含路径、账户、设备名或下载地址。格式与 Web `web/src/lib/diagnosticInfo.ts` 一致。
#[must_use]
pub fn diagnostic_text(status: &UpdateStatusDto, locale: &str) -> String {
    let mut text = format!("FluxDown v{APP_VERSION}");
    if !status.channel.is_empty() {
        text.push_str(&format!(" ({})", status.channel));
    }
    text.push('\n');
    // 界面与 agent 版本不一致（如更新只完成了一半）时单独列出，这正是反馈最需要的信息。
    if !status.current_version.is_empty() && status.current_version != APP_VERSION {
        text.push_str(&format!("Service: v{}\n", status.current_version));
    }
    text.push_str(&format!("Protocol: {PROTOCOL_VERSION}\n"));
    text.push_str(&format!(
        "Platform: {} {} ({})\n",
        std::env::consts::OS,
        std::env::consts::ARCH,
        install_kind_name(status),
    ));
    text.push_str("Client: desktop\n");
    text.push_str(&format!("Locale: {locale}"));
    if status.has_update && !status.latest_version.is_empty() {
        text.push_str(&format!("\nLatest: v{}", status.latest_version));
    }
    text
}

/// 安装形态的 wire 名（camelCase，与 Web 侧一致）。
fn install_kind_name(status: &UpdateStatusDto) -> String {
    match serde_json::to_value(status.install_kind) {
        Ok(serde_json::Value::String(name)) => name,
        // 单元枚举恒序列化为字符串；其它结果按未知处理。
        Ok(_) | Err(_) => "unknown".to_owned(),
    }
}

/// 菜单：标题（版本）→ 复制诊断信息、打开日志目录、关于。
fn version_menu(menu: PopupMenu, entity: &Entity<VersionButton>, cx: &App) -> PopupMenu {
    let this = entity.read(cx);
    let translator = this.translator.read(cx);
    let text = |key: &str| SharedString::from(translator.text(key).to_owned());
    let title = SharedString::from(format!("FluxDown v{APP_VERSION}"));
    let menu = menu
        .max_w(active_theme(cx).density().status_control * 14.)
        .item(
            PopupMenuItem::element(move |_, _| div().child(title.clone())).disabled(true),
        )
        .separator();

    let logs = this.host.open_logs_folder.clone();
    let about = this.host.open_about.clone();
    let copy_store = this.store.clone();
    let copy_translator = this.translator.clone();
    menu.item(
        PopupMenuItem::new(text("copyDiagnosticInfo"))
            .icon(FluxIcon::Copy)
            .on_click(move |_, window, cx| {
                let translator = copy_translator.read(cx).clone();
                copy_diagnostics(&copy_store, &translator, window, cx);
            }),
    )
    .item(
        PopupMenuItem::new(text("menuOpenLogsFolder"))
            .icon(FluxIcon::FolderOpen)
            .on_click(move |_, _, cx| logs(cx)),
    )
    .item(
        PopupMenuItem::new(text("menuAbout"))
            .icon(FluxIcon::Info)
            .on_click(move |_, _, cx| about(cx)),
    )
}

/// 复制诊断信息并提示（版本菜单与设置「关于」页共用）。
pub(crate) fn copy_diagnostics(
    store: &Entity<SettingsStore>,
    translator: &Translator,
    window: &mut Window,
    cx: &mut App,
) {
    let text = diagnostic_text(store.read(cx).update_status(), translator.locale());
    cx.write_to_clipboard(ClipboardItem::new_string(text));
    let copied = translator.text("diagnosticInfoCopied").to_owned();
    window.push_notification(toast::success(copied), cx);
}

impl Render for VersionButton {
    fn render(&mut self, _window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        let theme = active_theme(cx);
        let tokens = theme.tokens();
        let radius = theme.components().button_radius;
        let control_height = theme.density().status_control;
        let extended = theme.extended();
        let tooltip = SharedString::from(format!("FluxDown v{APP_VERSION}"));
        let content = h_flex()
            .items_center()
            .gap(tokens.spacing.xxs)
            .whitespace_nowrap()
            .text_size(extended.caption.size)
            .line_height(extended.caption.line_height)
            .font_features(tabular_numbers())
            .text_color(tokens.colors.muted_foreground)
            .child(SharedString::from(format!("v{APP_VERSION}")));
        let view = cx.entity();
        let anchor = self.anchor;
        let trigger = Button::new("status-app-version")
            .ghost()
            .with_size(Size::XSmall)
            .h(control_height)
            .px(tokens.spacing.xs)
            .tooltip(tooltip)
            .child(content)
            .dropdown_menu_with_anchor(anchor, move |menu, window, cx| {
                cx.observe_in(&view, window, |menu, entity, window, cx| {
                    menu.rebuild(window, cx, |menu, _, cx| version_menu(menu, &entity, cx));
                })
                .detach();
                version_menu(menu, &view, cx)
            });

        h_flex()
            .id("status-app-version-badge")
            .flex_none()
            .items_center()
            .rounded(radius)
            .on_mouse_down(MouseButton::Left, |_, _, cx| cx.stop_propagation())
            .child(trigger)
    }
}

#[cfg(test)]
mod tests {
    use fluxdown_protocol::UpdateInstallKind;

    use super::*;

    #[test]
    fn diagnostic_text_reports_versions_and_platform_only() {
        let mut current = UpdateStatusDto {
            current_version: APP_VERSION.to_owned(),
            channel: "stable".to_owned(),
            install_kind: UpdateInstallKind::MacosApp,
            ..UpdateStatusDto::default()
        };
        let text = diagnostic_text(&current, "zh");
        let lines: Vec<&str> = text.lines().collect();
        assert_eq!(lines[0], format!("FluxDown v{APP_VERSION} (stable)"));
        assert_eq!(lines[1], format!("Protocol: {PROTOCOL_VERSION}"));
        assert_eq!(
            lines[2],
            format!(
                "Platform: {} {} (macosApp)",
                std::env::consts::OS,
                std::env::consts::ARCH
            )
        );
        assert_eq!(&lines[3..], ["Client: desktop", "Locale: zh"]);

        // 界面与服务版本不一致、已知新版本时都要写出来。
        current.current_version = "0.0.1".to_owned();
        current.has_update = true;
        current.latest_version = "9.9.9".to_owned();
        let text = diagnostic_text(&current, "en");
        assert!(text.contains("\nService: v0.0.1\n"), "{text}");
        assert!(text.ends_with("\nLatest: v9.9.9"), "{text}");
    }
}
