use std::sync::Arc;

use crate::agent_client::AgentClient;

pub struct AgentRssPort {
    client: Arc<AgentClient>,
}

impl AgentRssPort {
    pub fn new(client: Arc<AgentClient>) -> Self {
        Self { client }
    }
}

impl fluxdown_ui_rss::RssPort for AgentRssPort {
    fn call(
        &self,
        method: &'static str,
        params: serde_json::Value,
    ) -> fluxdown_ui_rss::PortFuture<serde_json::Value> {
        self.client.call(method, Some(params))
    }

    fn image(
        &self,
        source_id: String,
        guid: String,
        index: usize,
    ) -> fluxdown_ui_rss::PortFuture<Vec<u8>> {
        self.client.rss_image(source_id, guid, index)
    }
}

pub struct AgentExtensionsPort {
    client: Arc<AgentClient>,
}

impl AgentExtensionsPort {
    pub fn new(client: Arc<AgentClient>) -> Self {
        Self { client }
    }
}

impl fluxdown_ui_extensions::ExtensionsPort for AgentExtensionsPort {
    fn call(
        &self,
        method: &'static str,
        params: serde_json::Value,
    ) -> fluxdown_ui_extensions::PortFuture<serde_json::Value> {
        self.client.call(method, Some(params))
    }

    fn feedback(
        &self,
        identity: String,
        report: Option<serde_json::Value>,
    ) -> fluxdown_ui_extensions::PortFuture<serde_json::Value> {
        self.client.plugin_feedback(identity, report)
    }
}

/// 插件界面脚本的 `fluxdown.call`：方法名来自脚本（运行期字符串），白名单在 capability 内校验。
pub struct AgentPluginUiPort {
    client: Arc<AgentClient>,
}

impl AgentPluginUiPort {
    pub fn new(client: Arc<AgentClient>) -> Self {
        Self { client }
    }
}

impl fluxdown_ui_plugin_ui::PluginUiPort for AgentPluginUiPort {
    fn call(
        &self,
        method: String,
        params: serde_json::Value,
    ) -> fluxdown_ui_plugin_ui::PortFuture<serde_json::Value> {
        self.client.call(&method, Some(params))
    }
    fn image(&self, session: String, id: String) -> fluxdown_ui_plugin_ui::PortFuture<Vec<u8>> {
        self.client.plugin_image(session, id)
    }
}

/// AI 助手页的 `agent.assistant.*` 调用：全部走统一的 agent 客户端。
pub struct AgentAssistantPort {
    client: Arc<AgentClient>,
}

impl AgentAssistantPort {
    pub fn new(client: Arc<AgentClient>) -> Self {
        Self { client }
    }

    /// 只关心成败的调用：结果是 `{ "ok": true }`，内容不读。
    fn call_ok<P>(&self, method: &str, params: P) -> fluxdown_ui_assistant::PortFuture<()>
    where
        P: serde::Serialize + Send + 'static,
    {
        let future = self
            .client
            .call::<P, serde_json::Value>(method, Some(params));
        Box::pin(async move { future.await.map(|_| ()) })
    }
}

/// 离线下载页的 `agent.offline.*` 调用：全部走统一的 agent 客户端。
pub struct AgentOfflinePort {
    client: Arc<AgentClient>,
}

impl AgentOfflinePort {
    pub fn new(client: Arc<AgentClient>) -> Self {
        Self { client }
    }
}

impl fluxdown_ui_offline::OfflinePort for AgentOfflinePort {
    fn quota(&self) -> fluxdown_ui_offline::PortFuture<fluxdown_protocol::OfflineQuotaDto> {
        self.client
            .call::<(), _>(fluxdown_protocol::method::AGENT_OFFLINE_QUOTA, None)
    }

    fn list(
        &self,
        params: fluxdown_protocol::OfflineListParams,
    ) -> fluxdown_ui_offline::PortFuture<fluxdown_protocol::OfflineTaskPageDto> {
        self.client
            .call(fluxdown_protocol::method::AGENT_OFFLINE_LIST, Some(params))
    }

    fn create(
        &self,
        params: fluxdown_protocol::OfflineCreateParams,
    ) -> fluxdown_ui_offline::PortFuture<fluxdown_protocol::OfflineCreateResultDto> {
        self.client.call(
            fluxdown_protocol::method::AGENT_OFFLINE_CREATE,
            Some(params),
        )
    }

    fn get(
        &self,
        task_id: String,
    ) -> fluxdown_ui_offline::PortFuture<fluxdown_protocol::OfflineTaskDto> {
        self.client.call(
            fluxdown_protocol::method::AGENT_OFFLINE_GET,
            Some(fluxdown_protocol::OfflineTaskIdParams { task_id }),
        )
    }

    fn delete(&self, task_id: String) -> fluxdown_ui_offline::PortFuture<()> {
        let future = self.client.call::<_, serde_json::Value>(
            fluxdown_protocol::method::AGENT_OFFLINE_DELETE,
            Some(fluxdown_protocol::OfflineTaskIdParams { task_id }),
        );
        Box::pin(async move { future.await.map(|_| ()) })
    }

    fn fetch(
        &self,
        params: fluxdown_protocol::OfflineFetchParams,
    ) -> fluxdown_ui_offline::PortFuture<fluxdown_protocol::OfflineFetchResultDto> {
        self.client
            .call(fluxdown_protocol::method::AGENT_OFFLINE_FETCH, Some(params))
    }

    fn release_capture(&self, transaction_id: String) -> fluxdown_ui_offline::PortFuture<()> {
        let future = self.client.call::<_, serde_json::Value>(
            fluxdown_protocol::method::AGENT_CAPTURE_RESOLVE,
            Some(fluxdown_protocol::CaptureResolveParams {
                transaction_id,
                accepted: false,
                failed: true,
                disable_category_route: true,
                request: None,
            }),
        );
        Box::pin(async move { future.await.map(|_| ()) })
    }
}
