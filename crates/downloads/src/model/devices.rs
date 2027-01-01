//! 侧栏设备区与「下载到」目标共用的设备投影：过滤本机、去重、同名消歧。
//!
//! 云设备名册 API 已移除；当前只有局域网已配对设备（排除对方已解除的）与旧持久化
//! `cloud:` 目标（一律视为不可用，不回落本机）。

use std::collections::{HashMap, HashSet};

use fluxdown_protocol::{LinkDeviceInfo, PathStyle};

/// 设备来源（`Cloud` 仅保留旧目标判别，不再产生云设备条目）。
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum DeviceKind {
    /// 历史云设备目标。
    Cloud,
    /// 局域网直连配对设备。
    Paired,
}

/// 「下载到」目标：本机、历史云设备或已配对设备。
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub enum DispatchTarget {
    #[default]
    Local,
    /// 历史云设备 id（现已不可用）。
    Cloud(String),
    /// 已配对设备指纹。
    Paired(String),
}

impl DispatchTarget {
    /// 设备本地偏好里的持久化编码：`local` / `cloud:<id>` / `link:<fingerprint>`。
    #[must_use]
    pub fn to_pref(&self) -> String {
        match self {
            Self::Local => "local".to_owned(),
            Self::Cloud(id) => format!("cloud:{id}"),
            Self::Paired(fingerprint) => format!("link:{fingerprint}"),
        }
    }

    /// [`Self::to_pref`] 的逆运算；空 id 或未知前缀视为无记录。
    #[must_use]
    pub fn from_pref(value: &str) -> Option<Self> {
        match value.split_once(':') {
            None if value == "local" => Some(Self::Local),
            Some(("cloud", id)) if !id.is_empty() => Some(Self::Cloud(id.to_owned())),
            Some(("link", id)) if !id.is_empty() => Some(Self::Paired(id.to_owned())),
            _ => None,
        }
    }
}

/// 一台其他设备（已去重、名称已消歧）。
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct DeviceEntry {
    /// 已配对设备指纹（选择 id）。
    pub id: String,
    pub kind: DeviceKind,
    /// 保留字段：历史云条目挂接的直连指纹；当前配对条目恒为 `None`。
    pub link_fingerprint: Option<String>,
    /// 保留字段：挂接直连的在线状态；当前配对条目恒为 `None`。
    pub link_online: Option<bool>,
    /// 显示名；与其他设备同名时追加短码。
    pub label: String,
    pub online: Option<bool>,
    /// 目标自报的默认下载目录（远程下发不填目录时使用）。
    pub default_save_dir: Option<String>,
    /// 目标的路径风格；未上报时已按平台推断，仍未知则为 `None`。
    pub path_style: Option<PathStyle>,
}

impl DeviceEntry {
    /// 选择 / 持久化用的目标。
    #[must_use]
    pub fn target(&self) -> DispatchTarget {
        match self.kind {
            DeviceKind::Cloud => DispatchTarget::Cloud(self.id.clone()),
            DeviceKind::Paired => DispatchTarget::Paired(self.id.clone()),
        }
    }

    /// 实际下发路由：历史挂接直连且在线时走局域网，否则按条目本身。
    #[must_use]
    pub fn route(&self) -> DispatchTarget {
        match (&self.link_fingerprint, self.link_online) {
            (Some(fingerprint), Some(true)) => DispatchTarget::Paired(fingerprint.clone()),
            _ => self.target(),
        }
    }

    /// 「下载到」下拉里要带「直连」标签：独立直连条目。
    #[must_use]
    pub fn is_standalone_link(&self) -> bool {
        self.kind == DeviceKind::Paired
    }
}

fn clean_dir(dir: Option<&str>) -> Option<String> {
    dir.map(str::trim)
        .filter(|dir| !dir.is_empty())
        .map(str::to_owned)
}

/// 设备 id 的短码（末 4 位字母数字），用于同名设备消歧。
fn short_code(id: &str) -> String {
    let mut tail: Vec<char> = id
        .chars()
        .rev()
        .filter(char::is_ascii_alphanumeric)
        .take(4)
        .collect();
    tail.reverse();
    tail.into_iter().collect()
}

fn paired_style(device: &LinkDeviceInfo) -> Option<PathStyle> {
    device
        .path_style
        .filter(|style| *style != PathStyle::Unknown)
        .or_else(|| {
            device
                .platform
                .as_deref()
                .and_then(PathStyle::from_platform)
        })
}

/// D2 下载页目标名册：只投影已配对且未撤销的局域网设备。
#[must_use]
pub(crate) fn paired_devices(linked: &[LinkDeviceInfo], service_current: bool) -> Vec<DeviceEntry> {
    let mut entries = Vec::new();
    let mut seen = HashSet::new();
    for device in linked
        .iter()
        .filter(|device| !device.fingerprint.is_empty() && !device.revoked)
    {
        if !seen.insert(device.fingerprint.as_str()) {
            continue;
        }
        entries.push(DeviceEntry {
            id: device.fingerprint.clone(),
            kind: DeviceKind::Paired,
            link_fingerprint: None,
            link_online: None,
            label: device.name.trim().to_owned(),
            online: service_current.then_some(device.online),
            default_save_dir: clean_dir(device.default_save_dir.as_deref()),
            path_style: paired_style(device),
        });
    }
    disambiguate(&mut entries);
    entries
}

/// 把持久化 / 旧选择解析到当前存在的目标：已配对目标按指纹匹配；历史云目标不可用。
#[must_use]
pub(crate) fn resolve_target(
    target: DispatchTarget,
    entries: &[DeviceEntry],
) -> Option<DispatchTarget> {
    match &target {
        DispatchTarget::Local => Some(target),
        DispatchTarget::Cloud(_) => None,
        DispatchTarget::Paired(fingerprint) => entries.iter().find_map(|entry| {
            let standalone = entry.kind == DeviceKind::Paired && entry.id == *fingerprint;
            let attached = entry.link_fingerprint.as_deref() == Some(fingerprint.as_str());
            (standalone || attached).then(|| entry.target())
        }),
    }
}

fn disambiguate(entries: &mut [DeviceEntry]) {
    let mut counts: HashMap<String, usize> = HashMap::new();
    for entry in entries.iter() {
        *counts.entry(entry.label.to_lowercase()).or_default() += 1;
    }
    for entry in entries.iter_mut() {
        let duplicated = counts
            .get(&entry.label.to_lowercase())
            .is_some_and(|n| *n > 1);
        if entry.label.is_empty() {
            entry.label = short_code(&entry.id);
        } else if duplicated {
            entry.label = format!("{} · {}", entry.label, short_code(&entry.id));
        }
    }
}

/// 侧栏设备区可见性：偏好显式设置则按值；未设置时只要存在已配对设备就显示。
#[must_use]
pub(crate) fn devices_section_visible(pref: Option<bool>, other_devices: usize) -> bool {
    pref.unwrap_or(other_devices > 0)
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    #[test]
    fn devices_section_defaults_to_visible_only_with_paired_devices() {
        assert!(!devices_section_visible(None, 0));
        assert!(devices_section_visible(None, 1));
        // 显式偏好优先于自动判定。
        assert!(!devices_section_visible(Some(false), 3));
        assert!(devices_section_visible(Some(true), 0));
    }

    fn linked(value: serde_json::Value) -> LinkDeviceInfo {
        serde_json::from_value(value).expect("link device")
    }

    #[test]
    fn paired_devices_keep_fingerprint_ids_and_dedupe() {
        let paired = [
            linked(
                json!({"fingerprint":"fp1","name":"Box","online":true,"pairedAt":0,"lastSeenAt":0,
                "pathStyle":"windows"}),
            ),
            linked(
                json!({"fingerprint":"fp1","name":"Box again","online":false,"pairedAt":0,"lastSeenAt":0}),
            ),
            linked(
                json!({"fingerprint":"","name":"No id","online":true,"pairedAt":0,"lastSeenAt":0}),
            ),
            linked(
                json!({"fingerprint":"fp2","name":"Revoked","online":true,"pairedAt":0,"lastSeenAt":0,"revoked":true}),
            ),
        ];
        let entries = paired_devices(&paired, true);
        assert_eq!(entries.len(), 1);
        assert_eq!(entries[0].id, "fp1");
        assert_eq!(entries[0].kind, DeviceKind::Paired);
        assert_eq!(entries[0].online, Some(true));
        assert_eq!(entries[0].path_style, Some(PathStyle::Windows));
        assert!(entries[0].is_standalone_link());
    }

    #[test]
    fn paired_devices_stale_service_marks_presence_unknown() {
        let paired = [linked(
            json!({"fingerprint":"fp1","name":"LAN","online":true,"pairedAt":0,"lastSeenAt":0}),
        )];
        assert_eq!(paired_devices(&paired, false)[0].online, None);
        assert_eq!(paired_devices(&paired, true)[0].online, Some(true));
    }

    #[test]
    fn paired_names_are_disambiguated() {
        let paired = [
            linked(
                json!({"fingerprint":"aaaa-1111","name":"PC","online":true,"pairedAt":0,"lastSeenAt":0}),
            ),
            linked(
                json!({"fingerprint":"bbbb-2222","name":" pc ","online":true,"pairedAt":0,"lastSeenAt":0}),
            ),
            linked(
                json!({"fingerprint":"cccc-3333","name":"","online":true,"pairedAt":0,"lastSeenAt":0}),
            ),
        ];
        let entries = paired_devices(&paired, true);
        let labels: Vec<_> = entries.iter().map(|entry| entry.label.as_str()).collect();
        assert_eq!(labels, ["PC · 1111", "pc · 2222", "3333"]);
    }

    #[test]
    fn resolve_target_keeps_paired_and_rejects_legacy_cloud() {
        let paired = [linked(
            json!({"fingerprint":"fp1","name":"LAN","online":true,"pairedAt":0,"lastSeenAt":0}),
        )];
        let entries = paired_devices(&paired, true);
        assert_eq!(
            resolve_target(DispatchTarget::Paired("fp1".to_owned()), &entries),
            Some(DispatchTarget::Paired("fp1".to_owned()))
        );
        assert_eq!(
            resolve_target(DispatchTarget::Paired("gone".to_owned()), &entries),
            None
        );
        assert_eq!(
            resolve_target(DispatchTarget::Cloud("dev-a".to_owned()), &entries),
            None
        );
        assert_eq!(
            resolve_target(DispatchTarget::Local, &entries),
            Some(DispatchTarget::Local)
        );
    }

    #[test]
    fn dispatch_target_pref_round_trips_and_rejects_garbage() {
        for target in [
            DispatchTarget::Local,
            DispatchTarget::Cloud("a:b".to_owned()),
            DispatchTarget::Paired("f0f0".to_owned()),
        ] {
            assert_eq!(DispatchTarget::from_pref(&target.to_pref()), Some(target));
        }
        assert_eq!(DispatchTarget::from_pref("cloud:"), None);
        assert_eq!(DispatchTarget::from_pref("other:1"), None);
        assert_eq!(DispatchTarget::from_pref(""), None);
    }
}
