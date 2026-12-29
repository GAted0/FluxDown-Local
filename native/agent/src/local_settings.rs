//! 本地设置的持久化入口：不依赖 FluxCloud 账号、同步连接或发送队列。
//!
//! 这里按设置的 owner 分流：agent 偏好写入 `AgentState.preferences`，daemon 配置走
//! `daemon.config.patch`，集合成员与集合范围键拒绝直接写；自定义主题成员作为本机偏好写入。
//! 每次写入都返回偏好 revision、串行互斥、成功落盘后才发布 `PreferencesChanged`，写盘失败时回滚内存状态。
//! 本模块不创建或修改同步条目，也不发布 `SyncChanged`。

use std::collections::BTreeMap;
use std::sync::Arc;

use fluxdown_protocol::{
    AgentEvent, ApplicationErrorCode, CUSTOM_THEMES_KEY, DaemonConfigPatch, RpcErrorData,
    SettingOwner, daemon_config_default, method, setting_spec,
    sync_collections::collection_scope_of, validate_value, value_to_daemon_config,
};
use serde_json::Value;
use tokio::sync::Mutex;

use crate::daemon_client::DaemonClient;
use crate::event_hub::AgentEventHub;
use crate::state::{AgentState, StateStore};

#[derive(Debug, thiserror::Error)]
pub enum LocalSettingsError {
    #[error("invalid local setting value: {0}")]
    InvalidValue(String),
    #[error("daemon rejected the local setting update")]
    Daemon(RpcErrorData),
    #[error("local settings protocol error: {0}")]
    Protocol(String),
    #[error(transparent)]
    State(#[from] crate::state::StateError),
}

/// 共享的本地设置写入器。所有调用者复用同一个实例，保证状态更新与落盘串行。
pub(crate) struct LocalSettings {
    daemon: Arc<DaemonClient>,
    events: AgentEventHub,
    state: Arc<Mutex<AgentState>>,
    store: Arc<StateStore>,
    write_lock: Mutex<()>,
}

impl LocalSettings {
    #[must_use]
    pub(crate) fn new(
        daemon: Arc<DaemonClient>,
        events: AgentEventHub,
        state: Arc<Mutex<AgentState>>,
        store: Arc<StateStore>,
    ) -> Self {
        Self {
            daemon,
            events,
            state,
            store,
            write_lock: Mutex::new(()),
        }
    }

    /// 按 key 的真实归属写本地设置；返回写入后的偏好 revision。
    pub(crate) async fn set_preference(
        &self,
        key: String,
        value: Value,
        deleted: bool,
    ) -> Result<u64, LocalSettingsError> {
        let _guard = self.write_lock.lock().await;
        self.route_preference(key, value, deleted).await
    }

    /// 把外部持久化的偏好投影到状态并落盘（例如日志级别文件已经先写入）。
    pub(crate) async fn project_preference(
        &self,
        key: String,
        value: Value,
    ) -> Result<u64, LocalSettingsError> {
        let _guard = self.write_lock.lock().await;
        self.write_preference_value(key, value, false).await
    }

    async fn route_preference(
        &self,
        key: String,
        value: Value,
        deleted: bool,
    ) -> Result<u64, LocalSettingsError> {
        if key == CUSTOM_THEMES_KEY || collection_scope_of(&key).is_some() {
            return Err(LocalSettingsError::InvalidValue(format!(
                "{key} is managed by the collection engine"
            )));
        }
        let Some(spec) = setting_spec(&key) else {
            return self.write_preference_value(key, value, deleted).await;
        };
        match spec.owner {
            SettingOwner::Daemon => {
                if !deleted {
                    validate_value(spec.key, &value).map_err(LocalSettingsError::InvalidValue)?;
                }
                let daemon_value = if deleted {
                    daemon_config_default(spec.storage_key).to_owned()
                } else {
                    value_to_daemon_config(spec, &value)
                        .map_err(LocalSettingsError::InvalidValue)?
                };
                self.patch_daemon(BTreeMap::from([(
                    spec.storage_key.to_owned(),
                    daemon_value,
                )]))
                .await?;
                Ok(self.state.lock().await.preferences.revision)
            }
            SettingOwner::Agent | SettingOwner::Preferences => {
                if !deleted {
                    validate_value(spec.key, &value).map_err(LocalSettingsError::InvalidValue)?;
                }
                self.write_preference_value(key, value, deleted).await
            }
            SettingOwner::Collection => Err(LocalSettingsError::InvalidValue(format!(
                "{key} belongs to a synced collection; the collection engine writes its members"
            ))),
            SettingOwner::Excluded => self.write_preference_value(key, value, deleted).await,
        }
    }

    async fn write_preference_value(
        &self,
        key: String,
        value: Value,
        deleted: bool,
    ) -> Result<u64, LocalSettingsError> {
        let mut state = self.state.lock().await;
        let previous = state.preferences.clone();
        if deleted {
            state.preferences.values.remove(&key);
        } else {
            state.preferences.values.insert(key, value);
        }
        state.preferences.revision = state.preferences.revision.saturating_add(1);
        let next = state.preferences.clone();
        if let Err(error) = self.store.save(&state).await {
            state.preferences = previous;
            return Err(LocalSettingsError::State(error));
        }
        drop(state);
        self.events
            .publish(AgentEvent::PreferencesChanged(next.clone()));
        Ok(next.revision)
    }

    async fn patch_daemon(
        &self,
        values: BTreeMap<String, String>,
    ) -> Result<(), LocalSettingsError> {
        let mut expected_revision = self
            .events
            .inspect(|snapshot| snapshot.daemon.config.revision);
        for attempt in 0..2 {
            let result = self
                .daemon
                .call::<DaemonConfigPatch, Value>(
                    method::DAEMON_CONFIG_PATCH,
                    Some(DaemonConfigPatch {
                        expected_revision,
                        values: values.clone(),
                    }),
                )
                .await;
            match result {
                Ok(_) => return Ok(()),
                Err(error) if attempt == 0 && error.code == ApplicationErrorCode::Conflict => {
                    expected_revision = error.revision.unwrap_or_else(|| {
                        self.events
                            .inspect(|snapshot| snapshot.daemon.config.revision)
                    });
                }
                Err(error) => return Err(LocalSettingsError::Daemon(error)),
            }
        }
        Err(LocalSettingsError::Protocol(
            "daemon config revision kept changing during local preference write".to_owned(),
        ))
    }
}

#[cfg(test)]
mod tests {
    use std::sync::Arc;

    use fluxdown_protocol::{AgentEvent, ServiceEvent};
    use serde_json::json;
    use tokio::sync::Mutex;

    use super::{LocalSettings, LocalSettingsError};
    use crate::event_hub::AgentEventHub;
    use crate::state::{AgentState, PersistedSyncEntry, StateStore};

    async fn fixture(
        label: &str,
    ) -> (
        std::path::PathBuf,
        Arc<StateStore>,
        Arc<Mutex<AgentState>>,
        AgentEventHub,
        Arc<LocalSettings>,
        crate::daemon_client::RecordedCalls,
        tokio::sync::broadcast::Receiver<Arc<fluxdown_protocol::EventFrame>>,
    ) {
        let dir = std::env::temp_dir().join(format!(
            "fluxdown_local_settings_{label}_{}_{}",
            std::process::id(),
            uuid::Uuid::new_v4().simple()
        ));
        let store = Arc::new(StateStore::open(dir.clone()).await.expect("state store"));
        let state = Arc::new(Mutex::new(AgentState::default()));
        let events = AgentEventHub::new(fluxdown_protocol::AgentSnapshot::default());
        let (daemon, calls) = crate::daemon_client::DaemonClient::recording();
        let settings = Arc::new(LocalSettings::new(
            Arc::new(daemon),
            events.clone(),
            state.clone(),
            store.clone(),
        ));
        let (receiver, _) = events.subscribe_and_snapshot();
        (dir, store, state, events, settings, calls, receiver)
    }

    async fn cleanup(dir: &std::path::Path) {
        if let Err(error) = tokio::fs::remove_dir_all(dir).await {
            tracing::warn!(%error, "local settings test cleanup failed");
        }
    }

    #[tokio::test]
    async fn owner_routing_persists_local_values_without_sync_entries() {
        let (dir, store, state, events, settings, calls, mut receiver) = fixture("owner").await;

        let revision = settings
            .set_preference("appearance.theme_mode".to_owned(), json!("dark"), false)
            .await
            .expect("valid synced preference local write");
        assert_eq!(revision, 1);
        assert_eq!(
            state.lock().await.preferences.values["appearance.theme_mode"],
            json!("dark")
        );
        assert!(state.lock().await.sync_entries.is_empty());
        assert!(state.lock().await.sync.dirty_keys.is_empty());
        let frame = receiver.try_recv().expect("preferences event");
        assert!(matches!(
            &frame.event,
            ServiceEvent::Agent(AgentEvent::PreferencesChanged(prefs)) if prefs.revision == revision
        ));

        let invalid = settings
            .set_preference("appearance.theme_mode".to_owned(), json!("invalid"), false)
            .await;
        assert!(matches!(invalid, Err(LocalSettingsError::InvalidValue(_))));
        assert_eq!(state.lock().await.preferences.revision, revision);
        assert!(receiver.try_recv().is_err());

        let revision = settings
            .set_preference("desktop.app_icon".to_owned(), json!("builtin:bolt"), false)
            .await
            .expect("icon preference");
        assert_eq!(revision, 2);
        let revision = settings
            .set_preference(
                "appearance.custom_themes.ocean".to_owned(),
                json!(r#"{"meta":{"name":"Ocean"}}"#),
                false,
            )
            .await
            .expect("theme member preference");
        assert_eq!(revision, 3);
        assert!(
            state
                .lock()
                .await
                .preferences
                .values
                .contains_key("appearance.custom_themes.ocean")
        );

        for key in [
            "appearance.custom_themes".to_owned(),
            fluxdown_protocol::sync_collections::member_key(
                fluxdown_protocol::sync_collections::PLUGINS_SCOPE,
                "a@b",
            ),
        ] {
            let rejected = settings.set_preference(key, json!({}), false).await;
            assert!(matches!(rejected, Err(LocalSettingsError::InvalidValue(_))));
        }
        assert_eq!(state.lock().await.preferences.revision, revision);
        assert!(state.lock().await.sync_entries.is_empty());

        let revision = settings
            .set_preference(
                "appearance.theme_mode".to_owned(),
                serde_json::Value::Null,
                true,
            )
            .await
            .expect("restore default");
        assert_eq!(revision, 4);
        assert!(
            !state
                .lock()
                .await
                .preferences
                .values
                .contains_key("appearance.theme_mode")
        );

        let revision = settings
            .set_preference("download.speed_limit_bytes".to_owned(), json!(1024), false)
            .await
            .expect("daemon-owned local setting");
        assert_eq!(revision, 4);
        assert!(
            !state
                .lock()
                .await
                .preferences
                .values
                .contains_key("download.speed_limit_bytes")
        );
        let calls = calls.lock().await;
        let (method, params) = calls.last().expect("daemon config patch call");
        assert_eq!(
            method.as_str(),
            fluxdown_protocol::method::DAEMON_CONFIG_PATCH
        );
        assert_eq!(
            params.as_ref().expect("patch params")["values"]["speed_limit_bytes"],
            json!("1024")
        );
        drop(calls);

        let revision = settings
            .project_preference("diagnostics.log_level".to_owned(), json!("debug"))
            .await
            .expect("project log level");
        assert_eq!(revision, 5);
        assert_eq!(
            state.lock().await.preferences.values["diagnostics.log_level"],
            "debug"
        );
        assert!(state.lock().await.sync_entries.is_empty());
        assert!(state.lock().await.sync.dirty_keys.is_empty());

        drop(receiver);
        drop(settings);
        drop(events);
        drop(state);
        drop(store);
        let reopened = StateStore::open(dir.clone())
            .await
            .expect("reopen state store");
        let loaded = reopened.load().await.expect("load persisted state");
        assert_eq!(loaded.preferences.values["diagnostics.log_level"], "debug");
        assert_eq!(
            loaded.preferences.values["desktop.app_icon"],
            "builtin:bolt"
        );
        assert_eq!(loaded.preferences.revision, 5);
        assert!(loaded.sync_entries.is_empty());
        assert!(loaded.sync.dirty_keys.is_empty());
        drop(reopened);
        cleanup(&dir).await;
    }

    #[tokio::test]
    async fn concurrent_local_writes_serialize_and_keep_both_values() {
        let (dir, store, state, _events, settings, _calls, _receiver) = fixture("concurrent").await;
        let (left, right) = tokio::join!(
            settings.set_preference("ui.show_sidebar_devices".to_owned(), json!(true), false),
            settings.set_preference("desktop.app_icon".to_owned(), json!("builtin:bolt"), false),
        );
        assert!(left.is_ok());
        assert!(right.is_ok());
        let revisions = [left.expect("left write"), right.expect("right write")];
        assert_eq!(
            revisions
                .iter()
                .copied()
                .collect::<std::collections::BTreeSet<_>>()
                .len(),
            2
        );
        let snapshot = state.lock().await.preferences.clone();
        assert_eq!(snapshot.values["ui.show_sidebar_devices"], json!(true));
        assert_eq!(snapshot.values["desktop.app_icon"], json!("builtin:bolt"));
        assert!(state.lock().await.sync_entries.is_empty());
        drop(settings);
        drop(state);
        drop(store);
        let reopened = StateStore::open(dir.clone())
            .await
            .expect("reopen concurrent store");
        let loaded = reopened.load().await.expect("load concurrent state");
        assert_eq!(
            loaded.preferences.values["ui.show_sidebar_devices"],
            json!(true)
        );
        assert_eq!(
            loaded.preferences.values["desktop.app_icon"],
            json!("builtin:bolt")
        );
        drop(reopened);
        cleanup(&dir).await;
    }

    #[tokio::test]
    async fn persist_failure_rolls_back_state_and_emits_no_event() {
        let (dir, store, state, _events, settings, _calls, mut receiver) =
            fixture("rollback").await;
        let before = state.lock().await.preferences.clone();
        let state_path = dir.join("agent-state.json");
        let _ = tokio::fs::remove_file(&state_path).await;
        tokio::fs::create_dir_all(&state_path)
            .await
            .expect("obstruct state file");
        let result = settings
            .set_preference("ui.show_sidebar_devices".to_owned(), json!(true), false)
            .await;
        assert!(matches!(result, Err(LocalSettingsError::State(_))));
        assert_eq!(state.lock().await.preferences, before);
        assert!(receiver.try_recv().is_err());
        drop(settings);
        drop(state);
        drop(store);
        cleanup(&dir).await;
    }

    #[tokio::test]
    async fn local_writes_preserve_old_preferences_and_existing_sync_state() {
        let (dir, store, state, _events, settings, _calls, _receiver) =
            fixture("legacy_and_sync").await;
        {
            let mut current = state.lock().await;
            current
                .preferences
                .values
                .insert("legacy.old.key".to_owned(), json!("keep"));
            current.sync_entries.insert(
                "appearance.theme_mode".to_owned(),
                PersistedSyncEntry {
                    value: json!("light"),
                    version: 2,
                    dirty: false,
                    deleted: false,
                    edited_at_ms: None,
                    last_device: None,
                },
            );
            current.refresh_sync_projection();
        }
        let revision = settings
            .set_preference("appearance.theme_mode".to_owned(), json!("dark"), false)
            .await
            .expect("local write over existing sync entry");
        assert_eq!(revision, 1);
        let current = state.lock().await;
        assert_eq!(current.preferences.values["legacy.old.key"], json!("keep"));
        assert_eq!(
            current.sync_entries["appearance.theme_mode"].value,
            json!("light")
        );
        assert!(!current.sync_entries["appearance.theme_mode"].dirty);
        assert!(current.sync.dirty_keys.is_empty());
        drop(current);
        drop(settings);
        drop(state);
        drop(store);
        cleanup(&dir).await;
    }
}
