//! 已配对局域网设备：在线状态、刷新、重命名、解除配对与「添加设备」入口。

use fluxdown_protocol::LinkDeviceInfo;
use fluxdown_ui_components::{
    Button as BaseButton, ButtonVariant, FluxIcon, IconControlExt as _, button, card,
    loading_button,
};
use fluxdown_ui_i18n::Translator;
use fluxdown_ui_theme::{SemanticThemeTokens, active_theme};
use gpui::{
    App, ClickEvent, Context, Entity, FontWeight, IntoElement, ParentElement, SharedString, Styled,
    div, prelude::FluentBuilder as _,
};
use gpui_component::{
    button::{Button, ButtonVariants as _},
    h_flex, v_flex,
};

use crate::device_list::platform_label_key;
use crate::dialogs::device::confirm_unpair;
use crate::host::AccountHost;
use crate::view::AccountView;
use crate::{t, ui};

pub(crate) struct DevicesState<'a> {
    pub host: &'a Entity<AccountHost>,
    pub linked: &'a [LinkDeviceInfo],
    pub disabled: bool,
    pub refreshing: bool,
    pub last_error: Option<SharedString>,
}

pub(crate) fn render(
    translator: &Translator,
    tokens: &SemanticThemeTokens,
    state: &DevicesState<'_>,
    cx: &mut Context<AccountView>,
) -> impl IntoElement {
    let mut column = div().flex().flex_col().gap(tokens.spacing.xl);
    if let Some(error) = state.last_error.clone() {
        column = column.child(ui::notice(ui::NoticeTone::Warning, error, cx));
    }
    column.child(render_linked(translator, tokens, state, cx))
}

fn add_device_button(
    translator: &Translator,
    host: &Entity<AccountHost>,
    disabled: bool,
    cx: &App,
) -> BaseButton {
    let host = host.clone();
    button(
        "account-devices-add",
        t(translator, "addDeviceEntry"),
        ButtonVariant::Secondary,
        cx,
    )
    .disabled(disabled)
    .on_click(move |_, window, cx| crate::dialogs::add_device::open(&host, window, cx))
}

fn render_linked(
    translator: &Translator,
    tokens: &SemanticThemeTokens,
    state: &DevicesState<'_>,
    cx: &mut Context<AccountView>,
) -> impl IntoElement {
    let title = t(translator, "linkedDevicesTitle");
    let desc = t(translator, "linkedDevicesDesc");
    let empty_label = t(translator, "linkedDevicesEmpty");
    let refresh_label = t(translator, "linkedDeviceRefresh");
    let host = state.host.clone();
    let disabled = state.disabled;
    let refreshing = state.refreshing;
    let mut linked = state.linked.to_vec();
    linked.sort_by(|a, b| {
        b.online
            .cmp(&a.online)
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });
    let rows: Vec<_> = linked
        .iter()
        .enumerate()
        .map(|(index, device)| {
            linked_row(state.host, device, index > 0, translator, cx).into_any_element()
        })
        .collect();

    div()
        .flex()
        .flex_col()
        .gap(tokens.spacing.sm)
        .child(
            h_flex()
                .w_full()
                .justify_between()
                .items_center()
                .child(ui::group_heading(title, Some(desc), cx))
                .child(
                    h_flex()
                        .gap(tokens.spacing.sm)
                        .child(add_device_button(translator, &host, disabled, cx))
                        .child(
                            loading_button(
                                "account-linked-refresh",
                                refresh_label,
                                ButtonVariant::Secondary,
                                refreshing,
                                cx,
                            )
                            .disabled(disabled || refreshing)
                            .on_click(cx.listener(
                                move |view, _: &ClickEvent, _: &mut gpui::Window, cx| {
                                    view.refresh_linked(cx);
                                },
                            )),
                        ),
                ),
        )
        .child(card(cx).w_full().map(|card| {
            if rows.is_empty() {
                card.p(tokens.spacing.lg).flex().justify_center().child(
                    div()
                        .text_size(tokens.typography.xs.size)
                        .line_height(tokens.typography.xs.line_height)
                        .text_color(tokens.colors.muted_foreground)
                        .child(empty_label),
                )
            } else {
                card.flex().flex_col().children(rows)
            }
        }))
}

fn presence_dot(online: bool, cx: &App) -> impl IntoElement {
    let theme = active_theme(cx);
    div()
        .flex_none()
        .size(gpui::px(8.))
        .rounded_full()
        .bg(if online {
            theme.extended().colors.success
        } else {
            theme.extended().colors.text_tertiary
        })
}

fn platform_text(translator: &Translator, platform: Option<&str>) -> String {
    let platform = platform.unwrap_or_default();
    platform_label_key(platform)
        .map_or_else(|| platform.to_owned(), |key| t(translator, key).to_string())
}

/// 小徽标（对方已解除 / 授权控制）。
fn tag_badge(text: SharedString, cx: &App) -> impl IntoElement {
    let theme = active_theme(cx);
    let tokens = theme.tokens().clone();
    let extended = theme.extended().clone();
    div()
        .flex_none()
        .px(tokens.spacing.xs)
        .py(tokens.spacing.xxs)
        .rounded(theme.components().badge_radius)
        .bg(tokens.colors.accent)
        .text_size(extended.caption.size)
        .line_height(extended.caption.line_height)
        .font_weight(FontWeight::MEDIUM)
        .text_color(tokens.colors.accent_foreground)
        .child(text)
}

/// 局域网已配对设备一行：在线点 + 名称（备注名优先）+ 标签（对方已解除 / 授权控制）+ 平台，
/// 右侧「重命名」「解除配对」。对方已解除配对的记录只能删除。
fn linked_row(
    host: &Entity<AccountHost>,
    device: &LinkDeviceInfo,
    with_divider: bool,
    translator: &Translator,
    cx: &App,
) -> impl IntoElement {
    let tokens = active_theme(cx).tokens().clone();
    let stale = host.read(cx).controller.is_stale();
    let status_key = if device.revoked {
        "linkedDeviceRevokedDesc"
    } else if stale {
        "devicePresenceUnknown"
    } else if device.online {
        "deviceOnline"
    } else {
        "deviceOffline"
    };
    let subtitle = [
        t(translator, status_key).to_string(),
        platform_text(translator, device.platform.as_deref()),
        device.app_version.clone().unwrap_or_default(),
    ]
    .into_iter()
    .filter(|part| !part.is_empty())
    .collect::<Vec<_>>()
    .join(" · ");
    let host = host.clone();
    let rename_host = host.clone();
    let target = device.clone();
    let rename_target = device.clone();
    let remove_id = gpui::ElementId::from(SharedString::from(format!(
        "account-linked-remove-{}",
        device.fingerprint
    )));
    let rename_id = gpui::ElementId::from(SharedString::from(format!(
        "account-linked-rename-{}",
        device.fingerprint
    )));

    div()
        .w_full()
        .when(with_divider, |this| this.child(ui::row_divider(cx)))
        .child(
            h_flex()
                .w_full()
                .items_center()
                .justify_between()
                .gap(tokens.spacing.md)
                .px(tokens.spacing.md)
                .py(tokens.spacing.sm)
                .child(
                    h_flex()
                        .min_w_0()
                        .items_center()
                        .gap(tokens.spacing.sm)
                        .child(presence_dot(!stale && !device.revoked && device.online, cx))
                        .child(
                            v_flex()
                                .min_w_0()
                                .gap(tokens.spacing.xxs)
                                .child(
                                    h_flex()
                                        .items_center()
                                        .gap(tokens.spacing.sm)
                                        .child(
                                            div()
                                                .min_w_0()
                                                .text_size(tokens.typography.sm.size)
                                                .line_height(tokens.typography.sm.line_height)
                                                .font_weight(FontWeight::MEDIUM)
                                                .text_color(tokens.colors.foreground)
                                                .truncate()
                                                .child(device.name.clone()),
                                        )
                                        .when(device.revoked, |this| {
                                            this.child(tag_badge(
                                                t(translator, "linkedDeviceRevokedTag"),
                                                cx,
                                            ))
                                        })
                                        .when(device.grants_control && !device.revoked, |this| {
                                            this.child(tag_badge(
                                                t(translator, "linkControlGrantedTag"),
                                                cx,
                                            ))
                                        }),
                                )
                                .child(
                                    div()
                                        .text_size(tokens.typography.xs.size)
                                        .line_height(tokens.typography.xs.line_height)
                                        .text_color(tokens.colors.muted_foreground)
                                        .truncate()
                                        .child(subtitle),
                                ),
                        ),
                )
                .child(
                    h_flex()
                        .flex_none()
                        .gap(tokens.spacing.xs)
                        .when(!device.revoked, |this| {
                            this.child(
                                Button::new(rename_id)
                                    .ghost()
                                    .control_icon(cx)
                                    .icon(FluxIcon::Pen)
                                    .tooltip(t(translator, "linkedDeviceRename"))
                                    .on_click(move |_, window, cx| {
                                        crate::dialogs::device::open_link_rename(
                                            &rename_host,
                                            &rename_target,
                                            window,
                                            cx,
                                        );
                                    }),
                            )
                        })
                        .child(
                            button(
                                remove_id,
                                t(translator, "linkedDeviceRemove"),
                                ButtonVariant::Secondary,
                                cx,
                            )
                            .on_click(move |_, window, cx| {
                                confirm_unpair(&host, &target, window, cx);
                            }),
                        ),
                ),
        )
}
