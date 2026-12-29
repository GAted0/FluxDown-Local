//! 关于：版本、日志导出、浏览器扩展一键安装与捐赠链接（官方软件更新入口已移除）。

use fluxdown_protocol::browser_extension::{BrowserExtensionEntryDto, BrowserKind};
use fluxdown_protocol::method;
use fluxdown_ui_components::{ButtonVariant, FluxIcon, button, loading_button};
use fluxdown_ui_theme::active_theme;
use gpui::{
    App, IntoElement as _, ParentElement, SharedString, StatefulInteractiveElement as _, Styled,
    div,
};
use gpui_component::h_flex;
use serde_json::json;

use super::SectionContext;
use crate::store::{BROWSER_EXTENSION_INSTALL, BROWSER_EXTENSION_LOAD};
use crate::ui::{Control, SettingsPage, SettingsRow, SettingsSection, body_text};

pub(crate) const APP_VERSION: &str = fluxdown_protocol::APP_VERSION;
const WEBSITE: &str = "https://fluxdown.com";
const DONATE: &str = "https://fluxdown.com/sponsor";
const DB_IP: &str = "https://db-ip.com";
const FLAG_ICONS: &str = "https://github.com/lipis/flag-icons";
pub(crate) fn page(ctx: &SectionContext, cx: &mut App) -> SettingsPage {
    let mut sections = vec![Some(version_section(ctx)), Some(logs_section(ctx, cx))];
    #[cfg(not(feature = "local-portable"))]
    sections.push(Some(browser_extension_section(ctx, cx)));
    sections.extend([Some(links_section(ctx)), Some(open_source_section(ctx))]);
    SettingsPage::new(
        "about",
        ctx.t("settingsCatAbout"),
        ctx.t("settingsCatAboutDesc"),
        FluxIcon::Info,
    )
    .sections(sections.into_iter().flatten())
}

fn version_section(ctx: &SectionContext) -> SettingsSection {
    let version = SharedString::from(format!("v{APP_VERSION}"));
    let protocol = SharedString::from(fluxdown_protocol::PROTOCOL_VERSION.to_string());
    let translator = ctx.translator.clone();
    let copy = ctx.t("copyDiagnosticInfo");
    SettingsSection::new()
        .title(SharedString::from("FluxDown"))
        .row(ctx.item(
            "currentVersion",
            None,
            Control::custom(move |_, _, _, cx: &mut App| {
                let translator = translator.clone();
                h_flex()
                    .gap(active_theme(cx).tokens().spacing.sm)
                    .items_center()
                    .child(body_text(cx).child(version.clone()))
                    .child(
                        button(
                            "about-copy-diagnostics",
                            copy.clone(),
                            ButtonVariant::Secondary,
                            cx,
                        )
                        .on_click(move |_, window, cx| {
                            crate::version_button::copy_diagnostics(&translator, window, cx);
                        }),
                    )
            }),
        ))
        .row(ctx.item(
            "protocolVersionLabel",
            None,
            Control::custom(move |_, _, _, cx: &mut App| body_text(cx).child(protocol.clone())),
        ))
}

fn logs_section(ctx: &SectionContext, cx: &App) -> SettingsSection {
    const LOG_LEVEL_PREF: &str = "diagnostics.log_level";
    let size = ctx
        .daemon_number("log_max_size_mb")
        .unit(fluxdown_ui_components::size_units::labels()[2]);
    let mut section = SettingsSection::new()
        .title(ctx.t("logExport"))
        .subtitle(ctx.t("logExportDesc"));
    if ctx.store.read(cx).pref(LOG_LEVEL_PREF).is_some() {
        let options = [
            ("auto", "diagnosticsLogLevelAuto"),
            ("debug", "diagnosticsLogLevelDebug"),
            ("info", "diagnosticsLogLevelInfo"),
            ("warn", "diagnosticsLogLevelWarn"),
            ("error", "diagnosticsLogLevelError"),
        ]
        .into_iter()
        .map(|(value, label)| (SharedString::from(value), ctx.t(label)))
        .collect();
        section = section.row(ctx.item(
            "diagnosticsLogLevel",
            Some("diagnosticsLogLevelDesc"),
            ctx.pref_dropdown(LOG_LEVEL_PREF, "auto", options),
        ));
    }
    section
        .row(ctx.item("logMaxSize", Some("logMaxSizeDesc"), size))
        .row(ctx.item("logExportButton", None, export_control(ctx)))
}

fn export_control(ctx: &SectionContext) -> Control {
    let store = ctx.store();
    let export = ctx.t("logExportButton");
    let open = ctx.t("doctorActionOpenLogDir");
    Control::custom(move |disabled, _key, _window, cx: &mut App| {
        let tokens = active_theme(cx).tokens();
        let busy = store.read(cx).is_busy("logExport");
        let opening = store.read(cx).is_busy_tagged("logExport", "openLogDir");
        let exporting = store.read(cx).is_busy_tagged("logExport", "exportLogs");
        let export_store = store.clone();
        let open_store = store.clone();
        h_flex()
            .gap(tokens.spacing.sm)
            .child(
                loading_button(
                    "about-open-log-dir",
                    open.clone(),
                    ButtonVariant::Secondary,
                    opening,
                    cx,
                )
                .disabled(disabled || opening)
                .on_click(move |_, _, cx| {
                    open_store.update(cx, |store, cx| {
                        store.call_with(
                            "logExport",
                            method::AGENT_DIAGNOSTICS_LOG_PATHS,
                            json!({}),
                            cx,
                            |store, result, cx| {
                                if let Ok(value) = result
                                    && let Some(dir) = value
                                        .get("agentLogDir")
                                        .and_then(serde_json::Value::as_str)
                                        .filter(|dir| !dir.is_empty())
                                {
                                    store.call_simple(
                                        "logExport",
                                        method::AGENT_PLATFORM_OPEN_PATH,
                                        json!({ "path": dir, "reveal": false }),
                                        None,
                                        cx,
                                    );
                                    store.tag_busy("logExport", "openLogDir");
                                }
                            },
                        );
                        store.tag_busy("logExport", "openLogDir");
                    });
                }),
            )
            .child(
                loading_button(
                    "about-export-logs",
                    export.clone(),
                    ButtonVariant::Primary,
                    exporting,
                    cx,
                )
                .disabled(disabled || busy)
                .on_click(move |_, _, cx| {
                    let store = export_store.clone();
                    let receiver =
                        cx.prompt_for_new_path(&std::env::temp_dir(), Some("fluxdown-logs.zip"));
                    cx.spawn(async move |cx| {
                        if let Ok(Ok(Some(path))) = receiver.await {
                            let target = path.display().to_string();
                            store.update(cx, |store, cx| {
                                store.call_simple(
                                    "logExport",
                                    method::AGENT_DIAGNOSTICS_EXPORT_LOGS,
                                    json!({ "targetPath": target }),
                                    Some("logExportSuccessNotice"),
                                    cx,
                                );
                                store.tag_busy("logExport", "exportLogs");
                            });
                        }
                    })
                    .detach();
                }),
            )
    })
}

fn links_section(ctx: &SectionContext) -> SettingsSection {
    SettingsSection::new().row(link_item(
        ctx,
        "donateTitle",
        &[("donateButton", DONATE), ("officialWebsite", WEBSITE)],
    ))
}

/// 浏览器扩展：每个浏览器一行（安装状态 + 一键安装 + 前往商店）。进入时按需检测；每次打开设置
/// 窗口重新放行一次（扩展可能已在浏览器里启用 / 移除），旧结果保留到新结果到达。断线只读时
/// 不发，失败后本轮不再重发。
fn browser_extension_section(ctx: &SectionContext, cx: &mut App) -> SettingsSection {
    let store = ctx.store.read(cx);
    if !store.is_read_only()
        && !store.in_flight(BROWSER_EXTENSION_LOAD)
        && !store.load_attempted(BROWSER_EXTENSION_LOAD)
        && ctx
            .store
            .update(cx, |store, _| store.begin_load(BROWSER_EXTENSION_LOAD))
    {
        ctx.store
            .update(cx, |store, cx| store.load_browser_extensions(cx));
    }
    let status = ctx.store.read(cx).browser_extensions().cloned();
    let section = BrowserKind::ALL.into_iter().fold(
        SettingsSection::new()
            .title(ctx.t("extensionCardTitle"))
            .subtitle(ctx.t("browserExtensionInstallDesc")),
        |section, kind| {
            let entry = status
                .as_ref()
                .and_then(|status| status.browsers.iter().find(|entry| entry.browser == kind));
            section.row(browser_extension_row(ctx, kind, entry))
        },
    );
    section.row(ctx.item(
        "browserExtensionRefresh",
        Some("browserExtensionRefreshDesc"),
        browser_extension_refresh_control(ctx),
    ))
}

/// 在浏览器里启用 / 移除扩展后无需重开设置：手动重新检测。
fn browser_extension_refresh_control(ctx: &SectionContext) -> Control {
    let store = ctx.store();
    let label = ctx.t("browserExtensionRefreshButton");
    Control::custom(move |disabled, _key, _window, cx: &mut App| {
        let (checking, read_only) = {
            let store = store.read(cx);
            (store.is_busy(BROWSER_EXTENSION_LOAD), store.is_read_only())
        };
        let refresh_store = store.clone();
        loading_button(
            "about-ext-refresh",
            label.clone(),
            ButtonVariant::Secondary,
            checking,
            cx,
        )
        .disabled(disabled || checking || read_only)
        .on_click(move |_, _, cx| {
            refresh_store.update(cx, |store, cx| store.load_browser_extensions(cx));
        })
    })
}

/// 状态说明的 i18n 键与版本参数；状态未加载时为 `None`。
fn browser_extension_state(
    entry: Option<&BrowserExtensionEntryDto>,
) -> Option<(&'static str, Option<&str>)> {
    let entry = entry?;
    Some(if !entry.browser_installed {
        ("browserExtensionBrowserMissing", None)
    } else if let Some(version) = entry.extension_version.as_deref() {
        ("browserExtensionInstalledVersion", Some(version))
    } else if entry.external_registered {
        ("browserExtensionPendingEnable", None)
    } else if entry.external_supported {
        ("browserExtensionNotInstalled", None)
    } else {
        ("browserExtensionNotInstalledStoreOnly", None)
    })
}

/// 安装按钮的形态：未安装「安装」；已登记但未检测到扩展（提示被忽略、浏览器未重启）可「重新安装」；
/// 已安装只显示状态（扩展由商店自动更新；在浏览器里移除后回到前两种）。
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ExtensionAction {
    Install,
    Pending,
    Installed,
}

fn browser_extension_action(entry: Option<&BrowserExtensionEntryDto>) -> ExtensionAction {
    match entry {
        Some(entry) if entry.extension_version.is_some() => ExtensionAction::Installed,
        Some(entry) if entry.external_registered => ExtensionAction::Pending,
        _ => ExtensionAction::Install,
    }
}

fn browser_extension_install_variant(
    action: ExtensionAction,
    browser_installed: bool,
) -> ButtonVariant {
    if action == ExtensionAction::Install && browser_installed {
        ButtonVariant::Primary
    } else {
        ButtonVariant::Secondary
    }
}

fn browser_extension_row(
    ctx: &SectionContext,
    kind: BrowserKind,
    entry: Option<&BrowserExtensionEntryDto>,
) -> SettingsRow {
    let store = ctx.store();
    let browser_installed = entry.is_some_and(|entry| entry.browser_installed);
    let action = browser_extension_action(entry);
    let install_label = ctx.t(match action {
        ExtensionAction::Install => "browserExtensionInstall",
        ExtensionAction::Pending => "browserExtensionReinstall",
        ExtensionAction::Installed => "browserExtensionInstalledButton",
    });
    let store_label = ctx.t("browserExtensionOpenStore");
    let mut row = SettingsRow::new(
        SharedString::from(kind.label()),
        Control::custom(move |disabled, _key, _window, cx: &mut App| {
            let tokens = active_theme(cx).tokens();
            let (installing, busy) = {
                let store = store.read(cx);
                (
                    store.is_busy_tagged(BROWSER_EXTENSION_INSTALL, kind.as_str()),
                    store.in_flight(BROWSER_EXTENSION_INSTALL),
                )
            };
            let install_store = store.clone();
            let store_url = kind.store_url();
            h_flex()
                .gap(tokens.spacing.sm)
                .child(
                    button(
                        SharedString::from(format!("about-ext-store-{}", kind.as_str())),
                        store_label.clone(),
                        ButtonVariant::Secondary,
                        cx,
                    )
                    .on_click(move |_, _, cx| cx.open_url(store_url)),
                )
                .child(
                    loading_button(
                        SharedString::from(format!("about-ext-install-{}", kind.as_str())),
                        install_label.clone(),
                        browser_extension_install_variant(action, browser_installed),
                        installing,
                        cx,
                    )
                    // 已安装时不重复安装（由商店自动更新；在浏览器里移除后会回到可安装）。
                    .disabled(
                        disabled
                            || busy
                            || !browser_installed
                            || action == ExtensionAction::Installed,
                    )
                    .on_click(move |_, _, cx| {
                        install_store
                            .update(cx, |store, cx| store.install_browser_extension(kind, cx));
                    }),
                )
        }),
    )
    .keywords(["extensionCardTitle".to_owned(), kind.label().to_owned()]);
    if let Some((key, version)) = browser_extension_state(entry) {
        let text = match version {
            Some(version) => ctx.translator.text_with(key, &[("version", version)]),
            None => ctx.translator.text(key).to_owned(),
        };
        row = row.description(text);
    }
    row
}

/// 第三方数据 / 素材署名：对端国家来自 DB-IP lite（CC BY 4.0，要求署名并链接），旗帜为 flag-icons（MIT）。
/// 两者都是专有名词署名行，按原文显示，不走翻译（`link_item` 对非目录键回落为键名本身）。
fn open_source_section(ctx: &SectionContext) -> SettingsSection {
    SettingsSection::new()
        .title(ctx.t("mobileOpenSource"))
        .row(link_item(
            ctx,
            "IP Geolocation by DB-IP",
            &[("db-ip.com", DB_IP)],
        ))
        .row(link_item(
            ctx,
            "flag-icons (MIT)",
            &[("GitHub", FLAG_ICONS)],
        ))
}

fn link_item(
    ctx: &SectionContext,
    title_key: &str,
    links: &[(&'static str, &'static str)],
) -> SettingsRow {
    let links: Vec<(SharedString, &'static str)> = links
        .iter()
        .map(|(label, url)| {
            let text = ctx.translator.text(label);
            (SharedString::from(text.to_owned()), *url)
        })
        .collect();
    let title = ctx.t(title_key);
    SettingsRow::custom(move |_, _, _, cx: &mut App| {
        let tokens = active_theme(cx).tokens();
        h_flex()
            .w_full()
            .items_center()
            .justify_between()
            .gap(tokens.spacing.md)
            .child(body_text(cx).child(title.clone()))
            .child(
                h_flex()
                    .gap(tokens.spacing.sm)
                    .children(links.iter().map(|(label, url)| {
                        let url = *url;
                        button(
                            SharedString::from(format!("about-link-{url}")),
                            label.clone(),
                            ButtonVariant::Secondary,
                            cx,
                        )
                        .on_click(move |_, _, cx| cx.open_url(url))
                    })),
            )
            .into_any_element()
    })
    .keywords([title_key.to_owned()])
}

#[cfg(test)]
mod tests {
    use fluxdown_protocol::browser_extension::{BrowserExtensionEntryDto, BrowserKind};

    use fluxdown_ui_components::ButtonVariant;

    use super::{
        ExtensionAction, browser_extension_action, browser_extension_install_variant,
        browser_extension_state,
    };

    #[test]
    fn browser_extension_install_button_only_offers_install_when_nothing_is_added() {
        let entry = |version: Option<&str>, registered: bool| BrowserExtensionEntryDto {
            browser: BrowserKind::Edge,
            browser_installed: true,
            extension_version: version.map(str::to_owned),
            external_registered: registered,
            external_supported: true,
        };
        assert_eq!(browser_extension_action(None), ExtensionAction::Install);
        assert_eq!(
            browser_extension_action(Some(&entry(None, false))),
            ExtensionAction::Install
        );
        assert_eq!(
            browser_extension_action(Some(&entry(None, true))),
            ExtensionAction::Pending
        );
        assert_eq!(
            browser_extension_action(Some(&entry(Some("0.6.8"), true))),
            ExtensionAction::Installed
        );
    }

    #[test]
    fn browser_extension_install_variant_uses_primary_only_when_installable() {
        assert_eq!(
            browser_extension_install_variant(ExtensionAction::Install, true),
            ButtonVariant::Primary
        );
        assert_eq!(
            browser_extension_install_variant(ExtensionAction::Install, false),
            ButtonVariant::Secondary
        );
        assert_eq!(
            browser_extension_install_variant(ExtensionAction::Pending, true),
            ButtonVariant::Secondary
        );
        assert_eq!(
            browser_extension_install_variant(ExtensionAction::Installed, true),
            ButtonVariant::Secondary
        );
    }

    #[test]
    fn browser_extension_state_prefers_missing_then_installed_then_pending() {
        let entry = |installed: bool, version: Option<&str>, registered: bool, supported: bool| {
            BrowserExtensionEntryDto {
                browser: BrowserKind::Chrome,
                browser_installed: installed,
                extension_version: version.map(str::to_owned),
                external_registered: registered,
                external_supported: supported,
            }
        };
        assert_eq!(browser_extension_state(None), None);
        let cases = [
            (
                entry(false, Some("0.6.8"), true, true),
                "browserExtensionBrowserMissing",
            ),
            (
                entry(true, Some("0.6.8"), true, true),
                "browserExtensionInstalledVersion",
            ),
            (
                entry(true, None, true, true),
                "browserExtensionPendingEnable",
            ),
            (
                entry(true, None, false, true),
                "browserExtensionNotInstalled",
            ),
            (
                entry(true, None, false, false),
                "browserExtensionNotInstalledStoreOnly",
            ),
        ];
        for (entry, key) in cases {
            assert_eq!(
                browser_extension_state(Some(&entry)).map(|(k, _)| k),
                Some(key)
            );
        }
        assert_eq!(
            browser_extension_state(Some(&entry(true, Some("0.6.8"), false, true))),
            Some(("browserExtensionInstalledVersion", Some("0.6.8")))
        );
    }
}
