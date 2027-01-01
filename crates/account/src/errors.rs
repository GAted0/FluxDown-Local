//! RPC 错误 → 本地化文案键：优先按 `RpcErrorData.reason`，缺失再按 `code` 与调用上下文回退。
//!
//! 云账号登录 / 注册 / 验证码上下文已移除；保留通用与局域网配对两种上下文。

use fluxdown_protocol::{ApplicationErrorCode, ErrorReason, RpcErrorData};
use fluxdown_ui_i18n::Translator;
use gpui::SharedString;

/// 错误出现的位置，决定按 `code` 回退时的措辞。
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) enum ErrorContext {
    General,
    /// 局域网直连配对与已配对设备操作。
    Pairing,
}

pub(crate) fn error_key(error: &RpcErrorData, context: ErrorContext) -> &'static str {
    error
        .reason
        .and_then(reason_key)
        .unwrap_or_else(|| code_key(error, context))
}

pub(crate) fn error_text(
    translator: &Translator,
    error: &RpcErrorData,
    context: ErrorContext,
) -> SharedString {
    crate::t(translator, error_key(error, context))
}

pub(crate) fn reason_key(reason: ErrorReason) -> Option<&'static str> {
    Some(match reason {
        ErrorReason::PairingCodeInvalid => "errReasonPairingCodeInvalid",
        ErrorReason::PairingSessionExpired => "errReasonPairingSessionExpired",
        ErrorReason::PairingTimeout => "errReasonPairingTimeout",
        ErrorReason::PeerClockSkew => "errReasonPeerClockSkew",
        ErrorReason::PairingPeerUnreachable => "errReasonPairingPeerUnreachable",
        ErrorReason::PairingNotFluxDown => "errReasonPairingNotFluxDown",
        ErrorReason::PairingThrottled => "errReasonPairingThrottled",
        ErrorReason::PairingRejected => "errReasonPairingRejected",
        ErrorReason::PairingSignatureInvalid => "errReasonPairingSignatureInvalid",
        ErrorReason::PairingSelf => "errReasonPairingSelf",
        ErrorReason::PairingVersionMismatch => "errReasonPairingVersionMismatch",
        ErrorReason::PeerNotPaired => "errReasonPeerNotPaired",
        ErrorReason::PeerOffline => "errReasonPeerOffline",
        ErrorReason::PeerOutdated => "errReasonPeerOutdated",
        ErrorReason::LinkUnavailable => "errReasonLinkUnavailable",
        ErrorReason::TargetDeviceOffline => "errReasonTargetDeviceOffline",
        ErrorReason::TaskStateConflict => "errReasonTaskStateConflict",
        ErrorReason::SaveDirUnavailable => "errReasonSaveDirUnavailable",
        ErrorReason::TaskFilesInUse => "errReasonTaskFilesInUse",
        ErrorReason::TaskFilesNotDeleted => "errReasonTaskFilesNotDeleted",
        ErrorReason::TaskFileClearPending => "errReasonTaskFileClearPending",
        ErrorReason::BrowserRequestRequired => "taskErrorPostOnlyResume",
        ErrorReason::TaskRestartTimeout => "errReasonTaskRestartTimeout",
        _ => return None,
    })
}

fn code_key(error: &RpcErrorData, context: ErrorContext) -> &'static str {
    use ApplicationErrorCode as Code;
    match context {
        ErrorContext::Pairing => {
            // 不带 reason 的 Unavailable 是本机服务 / 远端主机断开：落到通用的「服务已断开」，
            // 真正的对端不可达由 `PairingPeerUnreachable` reason 表达。
            if error.code == Code::InvalidArgument {
                return "localPairingAddressInvalid";
            }
        }
        ErrorContext::General => {}
    }
    generic_key(error.code)
}

fn generic_key(code: ApplicationErrorCode) -> &'static str {
    match code {
        ApplicationErrorCode::Unavailable | ApplicationErrorCode::Timeout => {
            "localServiceDisconnected"
        }
        ApplicationErrorCode::InvalidArgument | ApplicationErrorCode::NotFound => {
            "localServiceInvalidArgument"
        }
        ApplicationErrorCode::Conflict => "localServiceConflict",
        ApplicationErrorCode::Unsupported => "settingsUnsupportedOnPlatform",
        ApplicationErrorCode::ProtocolIncompatible
        | ApplicationErrorCode::Unauthorized
        | ApplicationErrorCode::Cancelled
        | ApplicationErrorCode::Internal => "localServiceActionFailed",
    }
}

#[cfg(test)]
#[allow(clippy::expect_used)]
mod tests {
    use fluxdown_ui_i18n::I18nCatalog;

    use super::*;

    fn error(code: ApplicationErrorCode) -> RpcErrorData {
        RpcErrorData::new(code, false)
    }

    #[test]
    fn reason_takes_precedence_over_code() {
        let invalid_code = RpcErrorData::new(ApplicationErrorCode::InvalidArgument, false)
            .with_reason(ErrorReason::PairingCodeInvalid);
        assert_eq!(
            error_key(&invalid_code, ErrorContext::Pairing),
            "errReasonPairingCodeInvalid"
        );
        let rejected =
            error(ApplicationErrorCode::Conflict).with_reason(ErrorReason::PairingRejected);
        assert_eq!(
            error_key(&rejected, ErrorContext::Pairing),
            "errReasonPairingRejected"
        );
    }

    #[test]
    fn pairing_invalid_argument_is_address_error_not_generic_argument() {
        let invalid = error(ApplicationErrorCode::InvalidArgument);
        assert_eq!(
            error_key(&invalid, ErrorContext::Pairing),
            "localPairingAddressInvalid"
        );
        assert_eq!(
            error_key(&invalid, ErrorContext::General),
            "localServiceInvalidArgument"
        );
    }

    #[test]
    fn reasonless_unavailable_in_pairing_is_a_local_disconnect_not_peer_unreachable() {
        let unavailable = RpcErrorData::new(ApplicationErrorCode::Unavailable, true);
        assert_eq!(
            error_key(&unavailable, ErrorContext::Pairing),
            "localServiceDisconnected"
        );
        let peer = RpcErrorData::new(ApplicationErrorCode::Unavailable, true)
            .with_reason(ErrorReason::PairingPeerUnreachable);
        assert_eq!(
            error_key(&peer, ErrorContext::Pairing),
            "errReasonPairingPeerUnreachable"
        );
    }

    #[test]
    fn generic_codes_keep_local_fallbacks() {
        assert_eq!(
            error_key(
                &error(ApplicationErrorCode::Unavailable),
                ErrorContext::General
            ),
            "localServiceDisconnected"
        );
        assert_eq!(
            error_key(
                &error(ApplicationErrorCode::NotFound),
                ErrorContext::General
            ),
            "localServiceInvalidArgument"
        );
        assert_eq!(
            error_key(
                &error(ApplicationErrorCode::Conflict),
                ErrorContext::General
            ),
            "localServiceConflict"
        );
        assert_eq!(
            error_key(
                &error(ApplicationErrorCode::Unsupported),
                ErrorContext::General
            ),
            "settingsUnsupportedOnPlatform"
        );
        assert_eq!(
            error_key(
                &error(ApplicationErrorCode::Internal),
                ErrorContext::General
            ),
            "localServiceActionFailed"
        );
    }

    #[test]
    fn every_reason_key_exists_in_the_shared_catalog() {
        let catalog = I18nCatalog::load_embedded().expect("embedded catalog");
        let reasons = [
            ErrorReason::PairingCodeInvalid,
            ErrorReason::PairingSessionExpired,
            ErrorReason::PairingTimeout,
            ErrorReason::PeerClockSkew,
            ErrorReason::PairingPeerUnreachable,
            ErrorReason::PairingNotFluxDown,
            ErrorReason::PairingThrottled,
            ErrorReason::PairingRejected,
            ErrorReason::PairingSignatureInvalid,
            ErrorReason::PairingSelf,
            ErrorReason::PairingVersionMismatch,
            ErrorReason::PeerNotPaired,
            ErrorReason::PeerOffline,
            ErrorReason::PeerOutdated,
            ErrorReason::LinkUnavailable,
            ErrorReason::TargetDeviceOffline,
            ErrorReason::TaskStateConflict,
            ErrorReason::SaveDirUnavailable,
            ErrorReason::TaskFilesInUse,
            ErrorReason::TaskFilesNotDeleted,
            ErrorReason::TaskFileClearPending,
            ErrorReason::BrowserRequestRequired,
            ErrorReason::TaskRestartTimeout,
        ];
        let mut keys = Vec::new();
        for reason in reasons {
            if let Some(key) = reason_key(reason) {
                keys.push(key);
            }
        }
        let translator = catalog.translator("en");
        for key in keys {
            assert_ne!(translator.text(key), key, "missing i18n key: {key}");
        }
    }
}
