//! 已配对局域网设备的展示辅助：名称校验与平台文案键。

/// 设备名长度上限（与 agent 一致，按字符计）。
pub(crate) const NAME_MAX_CHARS: usize = 64;

/// 规整重命名输入：去首尾空白后必须是 1–64 个字符。
pub(crate) fn normalize_device_name(raw: &str) -> Option<String> {
    let name = raw.trim();
    let count = name.chars().count();
    (1..=NAME_MAX_CHARS)
        .contains(&count)
        .then(|| name.to_owned())
}

/// 平台名 → 已有文案键；未识别的平台原样显示。
pub(crate) fn platform_label_key(platform: &str) -> Option<&'static str> {
    match platform.trim().to_ascii_lowercase().as_str() {
        "windows" | "win32" => Some("accountDevicePlatformWindows"),
        "macos" | "darwin" => Some("accountDevicePlatformMacos"),
        "linux" => Some("accountDevicePlatformLinux"),
        "android" => Some("accountDevicePlatformAndroid"),
        "ios" => Some("accountDevicePlatformIos"),
        "web" => Some("accountDevicePlatformWeb"),
        _ => None,
    }
}

#[cfg(test)]
#[allow(clippy::expect_used)]
mod tests {
    use super::*;

    #[test]
    fn rename_input_is_trimmed_and_bounded_by_characters() {
        assert_eq!(
            normalize_device_name("  Living room  "),
            Some("Living room".to_owned())
        );
        assert_eq!(normalize_device_name("   "), None);
        assert_eq!(normalize_device_name(""), None);
        assert!(normalize_device_name(&"名".repeat(NAME_MAX_CHARS)).is_some());
        assert_eq!(
            normalize_device_name(&"名".repeat(NAME_MAX_CHARS + 1)),
            None
        );
    }

    #[test]
    fn platform_labels_cover_known_platforms_only() {
        assert_eq!(
            platform_label_key("Windows"),
            Some("accountDevicePlatformWindows")
        );
        assert_eq!(
            platform_label_key("darwin"),
            Some("accountDevicePlatformMacos")
        );
        assert_eq!(platform_label_key("freebsd"), None);
    }
}
