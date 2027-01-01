//! GPUI 本机配对与局域网设备 capability。
//!
//! FluxCloud 账号页面、登录 / 注册、资料、云设备、套餐与订单入口已从 Windows GPUI 移除；
//! 本 crate 只保留局域网直连配对、入站配对确认与已配对设备管理。

mod controller;
mod device_list;
mod dialogs;
mod errors;
mod host;
mod link;
mod pages;
mod ui;
mod verification;
mod view;

use std::future::Future;
use std::pin::Pin;

use fluxdown_ui_i18n::Translator;
use gpui::SharedString;

pub use controller::AccountController;
pub use dialogs::add_device::open as open_add_device;
pub use dialogs::device::{confirm_unpair_by_fingerprint, open_link_rename_by_fingerprint};
pub use dialogs::pairing_prompt::open as open_pairing_prompt;
pub use host::{AccountHost, AccountHostEvent};
pub use view::AccountView;

pub type PortFuture<T> =
    Pin<Box<dyn Future<Output = Result<T, fluxdown_protocol::RpcErrorData>> + Send + 'static>>;

pub enum AccountCommand {
    /// 局域网直连配对与已配对设备（`agent.link.*`）。
    Link {
        method: &'static str,
        params: serde_json::Value,
    },
}

pub trait AccountPort: Send + Sync {
    fn execute(&self, command: AccountCommand) -> PortFuture<serde_json::Value>;
}

/// 查表并转为可克隆的 `SharedString`；本 crate 内部统一走这层小转换。
pub(crate) fn t(translator: &Translator, key: &str) -> SharedString {
    SharedString::from(translator.text(key).to_owned())
}

/// 查表并做 `{name}` 占位插值。
pub(crate) fn t_with(
    translator: &Translator,
    key: &str,
    arguments: &[(&str, &str)],
) -> SharedString {
    SharedString::from(translator.text_with(key, arguments))
}
