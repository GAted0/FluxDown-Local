//! 局域网配对与已配对设备状态：从快照 / 事件应用链路状态，并产出一次性配对请求通知。
//!
//! FluxCloud 账号会话、云设备名册与云连接状态已从 Windows GPUI 入口移除。

use std::collections::BTreeMap;
use std::sync::Arc;

use fluxdown_protocol::{
    AgentEvent, AgentSnapshot, LinkDeviceInfo, LinkDiscoveredPeer, LinkPairingRequestDto,
    ServiceEvent,
};

use crate::AccountPort;

/// 一次快照/事件应用产生的一次性通知。
#[derive(Debug, Default, Eq, PartialEq)]
pub(crate) struct Transition {
    /// 首次出现的入站配对请求（`session_id`）。
    pub new_pairing_requests: Vec<String>,
    /// 配对 / 设备相关状态是否发生变化；无关的服务事件（下载进度等）为 `false`，宿主据此跳过重渲染。
    pub changed: bool,
}

pub struct AccountController {
    pub(crate) port: Arc<dyn AccountPort>,
    linked: Vec<LinkDeviceInfo>,
    discovered: Vec<LinkDiscoveredPeer>,
    pairing_requests: Vec<LinkPairingRequestDto>,
    lan_enabled: bool,
    lan_active: bool,
    stale: bool,
    /// 已经提示过的入站配对请求，避免重连快照重复弹窗。
    seen_requests: BTreeMap<String, i64>,
}

impl AccountController {
    #[must_use]
    pub fn new(port: Arc<dyn AccountPort>) -> Self {
        Self {
            port,
            linked: Vec::new(),
            discovered: Vec::new(),
            pairing_requests: Vec::new(),
            lan_enabled: false,
            lan_active: false,
            stale: true,
            seen_requests: BTreeMap::new(),
        }
    }

    pub(crate) fn replace_snapshot(&mut self, snapshot: &AgentSnapshot) -> Transition {
        self.linked.clone_from(&snapshot.linked_devices);
        self.discovered.clone_from(&snapshot.link_discovered);
        self.pairing_requests
            .clone_from(&snapshot.link_pairing_requests);
        self.lan_enabled = snapshot.gateway.lan_enabled;
        self.lan_active = snapshot.gateway.lan_active;
        self.stale = false;
        Transition {
            new_pairing_requests: self.take_new_requests(),
            changed: true,
        }
    }

    pub(crate) fn apply_event(&mut self, event: &ServiceEvent) -> Transition {
        let ServiceEvent::Agent(event) = event else {
            return Transition::default();
        };
        let mut transition = Transition::default();
        match event {
            AgentEvent::LinkedDevicesChanged(devices) => {
                transition.changed = true;
                self.linked.clone_from(devices);
            }
            AgentEvent::LinkDiscoveredChanged(peers) => {
                transition.changed = true;
                self.discovered.clone_from(peers);
            }
            AgentEvent::LinkPairingRequestsChanged(requests) => {
                transition.changed = true;
                self.pairing_requests.clone_from(requests);
                transition.new_pairing_requests = self.take_new_requests();
            }
            AgentEvent::GatewayChanged(gateway) => {
                transition.changed = true;
                self.lan_enabled = gateway.lan_enabled;
                self.lan_active = gateway.lan_active;
            }
            _ => {}
        }
        transition
    }

    /// 已存在的入站请求集合里首次出现的 ID；同时丢弃已消失请求的记录。
    /// 首次看到时记下本机截止时刻（收到时刻 + `ttlMs`），之后不再随快照重放而变。
    fn take_new_requests(&mut self) -> Vec<String> {
        self.seen_requests.retain(|id, _| {
            self.pairing_requests
                .iter()
                .any(|request| &request.session_id == id)
        });
        let now = crate::link::now_unix_ms();
        let mut fresh = Vec::new();
        for request in &self.pairing_requests {
            if !self.seen_requests.contains_key(&request.session_id) {
                let deadline =
                    crate::link::local_deadline_ms(request.ttl_ms, request.expires_at_unix_ms, now);
                self.seen_requests
                    .insert(request.session_id.clone(), deadline);
                fresh.push(request.session_id.clone());
            }
        }
        fresh
    }

    /// 入站请求的本机截止时刻（Unix 毫秒）；请求不存在时为 `None`。
    #[must_use]
    pub fn pairing_deadline_ms(&self, session_id: &str) -> Option<i64> {
        self.seen_requests.get(session_id).copied()
    }

    pub fn mark_stale(&mut self) {
        self.stale = true;
    }

    #[must_use]
    pub fn linked_devices(&self) -> &[LinkDeviceInfo] {
        &self.linked
    }

    #[must_use]
    pub fn discovered(&self) -> &[LinkDiscoveredPeer] {
        &self.discovered
    }

    #[must_use]
    pub fn pairing_requests(&self) -> &[LinkPairingRequestDto] {
        &self.pairing_requests
    }

    /// 本机网关是否对局域网开放（关闭时配对码没有可供对端输入的地址）。
    #[must_use]
    pub fn lan_enabled(&self) -> bool {
        self.lan_enabled
    }

    /// 本机网关本次运行是否实际监听非回环地址（`lan_enabled` 只是下次启动生效的持久化配置）。
    #[must_use]
    pub fn lan_active(&self) -> bool {
        self.lan_active
    }

    #[must_use]
    pub fn is_stale(&self) -> bool {
        self.stale
    }

    /// 供页面渲染函数发起额外命令（设备刷新、配对等）。
    #[must_use]
    pub(crate) fn port(&self) -> Arc<dyn AccountPort> {
        self.port.clone()
    }
}

#[cfg(test)]
#[allow(clippy::expect_used)]
mod tests {
    use std::sync::Arc;

    use fluxdown_protocol::{GatewayStatusDto, LinkPairingRequestDto};

    use super::*;
    use crate::{AccountCommand, PortFuture};

    struct NoopPort;

    impl AccountPort for NoopPort {
        fn execute(&self, _command: AccountCommand) -> PortFuture<serde_json::Value> {
            Box::pin(async { Ok(serde_json::Value::Null) })
        }
    }

    fn request(id: &str) -> LinkPairingRequestDto {
        LinkPairingRequestDto {
            session_id: id.to_owned(),
            peer_name: "Peer".to_owned(),
            peer_fingerprint: "fp".to_owned(),
            peer_platform: None,
            sas: "123456".to_owned(),
            requests_control: false,
            ttl_ms: 0,
            expires_at_unix_ms: 0,
        }
    }

    fn controller() -> AccountController {
        AccountController::new(Arc::new(NoopPort))
    }

    #[test]
    fn pairing_requests_are_reported_once_until_they_disappear() {
        let mut controller = controller();
        let snapshot = AgentSnapshot {
            link_pairing_requests: vec![request("a")],
            ..AgentSnapshot::default()
        };
        assert_eq!(
            controller.replace_snapshot(&snapshot).new_pairing_requests,
            vec!["a".to_owned()]
        );
        // 重连快照里仍是同一请求：不重复弹窗。
        assert!(
            controller
                .replace_snapshot(&snapshot)
                .new_pairing_requests
                .is_empty()
        );

        let event = |requests: Vec<LinkPairingRequestDto>| {
            ServiceEvent::Agent(AgentEvent::LinkPairingRequestsChanged(requests))
        };
        let transition = controller.apply_event(&event(vec![request("a"), request("b")]));
        assert_eq!(transition.new_pairing_requests, vec!["b".to_owned()]);

        // 请求消失后再次出现同一 ID 视为新请求。
        controller.apply_event(&event(Vec::new()));
        let transition = controller.apply_event(&event(vec![request("a")]));
        assert_eq!(transition.new_pairing_requests, vec!["a".to_owned()]);
    }

    #[test]
    fn gateway_event_tracks_lan_access_for_the_pairing_hint() {
        let mut controller = controller();
        assert!(!controller.lan_enabled());
        controller.apply_event(&ServiceEvent::Agent(AgentEvent::GatewayChanged(
            GatewayStatusDto {
                lan_enabled: true,
                ..GatewayStatusDto::default()
            },
        )));
        assert!(controller.lan_enabled());
    }

    #[test]
    fn linked_devices_and_discovery_events_update_state() {
        let mut controller = controller();
        let device = LinkDeviceInfo {
            fingerprint: "fp".to_owned(),
            name: "Peer".to_owned(),
            platform: None,
            online: true,
            paired_at: 1,
            last_seen_at: 1,
            default_save_dir: None,
            path_style: None,
            custom_name: None,
            app_version: None,
            cloud_device_id: None,
            grants_control: false,
            controllable: false,
            revoked: false,
        };
        let linked_event = ServiceEvent::Agent(AgentEvent::LinkedDevicesChanged(vec![device]));
        assert!(controller.apply_event(&linked_event).changed);
        assert_eq!(controller.linked_devices().len(), 1);
        let peer = LinkDiscoveredPeer {
            fingerprint: None,
            name: "Peer".to_owned(),
            platform: None,
            host: "192.168.1.2".to_owned(),
            port: 17800,
            app_version: None,
            source: "mdns".to_owned(),
        };
        let discovered_event = ServiceEvent::Agent(AgentEvent::LinkDiscoveredChanged(vec![peer]));
        assert!(controller.apply_event(&discovered_event).changed);
        assert_eq!(controller.discovered().len(), 1);
        controller.mark_stale();
        assert!(controller.is_stale());
    }

    #[test]
    fn only_pairing_and_link_events_report_change() {
        let mut controller = controller();
        let first = request("a");
        let requests_event =
            ServiceEvent::Agent(AgentEvent::LinkPairingRequestsChanged(vec![first]));
        assert!(controller.apply_event(&requests_event).changed);
        // 下载进度等与配对无关的事件不应唤醒设备视图。
        let unrelated = ServiceEvent::Daemon(fluxdown_protocol::DaemonEvent::TaskDeleted {
            task_id: "t".to_owned(),
        });
        assert!(!controller.apply_event(&unrelated).changed);
        let unrelated = ServiceEvent::Agent(AgentEvent::DaemonConnectionChanged(true));
        assert!(!controller.apply_event(&unrelated).changed);
    }
}
