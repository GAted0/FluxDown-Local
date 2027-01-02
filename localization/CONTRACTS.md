# FluxDown-Local P04 保留能力合同与测试基线（CONTRACTS）

本文件记录 P04 阶段建立的可执行、可比较基线。**P04 不删除任何功能**；本阶段的测试用于在
P05 之后确认原有下载协议、RPC、本地管理面没有倒退。所有测试都在 GitHub Actions 中执行，
本机不运行。未取得对应 SHA 的成功证据前一律为**待 CI 验证**。

## 1. 固定夹具与可比较合同

| 夹具/脚本 | 作用 |
|---|---|
| `scripts/local/contracts/aria2_contract.json` | aria2 兼容层的稳定快照：`ARIA2_VERSION=1.37.0`、`enabledFeatures`、36 个方法（按 `METHOD_NAMES` 顺序）及实现/降级/拒绝分类、6 个通知、token 规则、Unsupported 文案。 |
| `scripts/local/contracts/rpc_surface_contract.json` | `/jsonrpc` HTTP+WS、Agent `/rpc`、Daemon `/rpc`、REST/OpenAPI、P05 MCP 删除负向断言（路由/源码/OpenAPI/测试）、协议方法保留/允许删除分类规则。 |
| `scripts/local/contracts/test_evidence.json` | 逐项列出每个要求对应的真实测试文件/函数及级别（单元 / 集成 / `e2e_local`），防止测试被静默删掉。 |
| `scripts/local/contracts/outbound_baseline.json` | 原有非必要外联的源码锚点（删除/拆分目标，**不是永久例外**）；模块被移除时必须在同一审阅变更中更新此夹具。 |
| `scripts/local/contracts/verify_contracts.py` | 只读静态核对：源码常量 vs 夹具、路由/OpenAPI、P05 MCP 已删除（产品源码无 `mcp`、OpenAPI 无 `/mcp`）、协议方法分类、必需测试存在、外联锚点存在；`--self-test` 验证受控损坏样本可被抓到。 |
| `scripts/local/contracts/outbound_guard.py` | Linux `strace` 观测辅助：解析 `connect`/`sendto`/`sendmsg`/`sendmmsg` 与 `execve`，只允许回环/未指定地址，拒绝外网目标与 `curl`/`wget`/`powershell`/`pwsh` 等辅助进程；`--self-test` 验证受控失败样本可被抓到。 |
| `native/api/src/tests.rs::localization_aria2_http_ws_fixture_contract` | 读取 `aria2_contract.json`，真实 TCP HTTP 与真实 WS `/jsonrpc` 双路径断言稳定字段；不包含随机 ID/时间/端口。 |

运行入口：`Local Check` 的 `static` job 执行 `verify_contracts.py`、其 `--self-test` 与 `outbound_guard.py --self-test`；
`Local Build` 的 `check` job 复用整个 `Local Check`，因此同样执行。真实契约测试由 `rust-tests`（API/protocol/
engine/daemon/agent 单测）与新 `contract-tests` job（engine 全测试目标）执行。

S4 工件集合合同：`Local Build` 只保留 `local-build-full-windows-x64-portable`、`local-build-full-docker-amd64`、
`local-build-full-docker-arm64` 三个可下载工件；`check_workflows.py` 校验全部上传/下载名称、路径与矩阵展开，
`verify_acceptance.py` 校验产品目录集合恰好为 `windows` 与 `docker/{amd64,arm64}` 并拒绝额外 extension/source/架构。

C5 同步移除合同：`native/agent/src/sync/**`、`SyncService`、`sync_events`/`sync_pull`/`sync_push` 与全部
`agent.sync.*` 协议方法/`CAPABILITY_AGENT_SYNC` 已从活动源码移除；`rpc_surface_contract.json` 将 `agent.sync.`
列为 forbidden prefix，`outbound_baseline.json` 将 `agent-sync-module` 记为 removed，`verify_contracts.py` 与
Gateway 负向回归继续检查旧 RPC 明确拒绝且无状态变化。

C6 同步协议/状态合同：`AgentSnapshot.sync`、`AgentEvent::SyncChanged` 与 `Sync*` 云同步 DTO/状态字段已移除；
`rpc_surface_contract.json::sync_schema_removed` 与 `verify_contracts.py::check_sync_schema_removed` 检查活动协议/agent
源码无回退；`AgentState` 保留 serde 兼容边界（旧同步字段被忽略且无网络重放），休眠 `native/mobile` 旧符号不属本版目标构建。

C7 有效路径补证：`CloudObserver` 明确计数 `/api/v1/sync/events`/`/api/v1/sync/items` 与通知/设备 PATCH 并断言零请求；
浏览器检查扩展 cloud API 零请求范围；Local Check 关键回归按测试逐个执行，`check_workflows.py` 禁止 OR 选择器合并关键测试。

R1 历史证据曾增加真实 agent `CloudClient` 的 `agent.plan.list` 只读出口对照与无控制头分类计数单测；
06-2 C2 已删除 `CloudClient`/`native/agent/src/cloud/**`，C3 仅保留缺失/禁止恢复检查，不再为测试恢复云客户端；
旧状态夹具仍覆盖脱敏旧同步/待发/偏好与合成旧账号，Local Check 以独立测试名和 `running 1 test` 校验真实 daemon/旧账号路径。

R2 Windows 默认路径：`build_windows_portable.py::verify_portable_default_paths` 从实际 ZIP 的中文/空格解压根启动正常桌面
agent/daemon，隔离 cwd 与用户档案并验证 `portable_data`/`agent` 写入、偏好重启读取和无回退；`verify_acceptance.py::windows_portable_path_issues`
将 ZIP SHA-256、程序版本、source SHA 与路径证据绑定并拒绝缺证据/目录错误/哈希不一致。

D1 Web 云远控过渡：Web 方法表、协议 DTO、快照/事件与下载页不再使用 `agent.remote.*`、`remoteTasks` 或云派发路由；保留
`agent.link.*`/`daemon.link.*` 与已配对设备；旧快照 `remoteTasks` 与旧 `remoteTasksChanged` 事件按兼容边界忽略；Rust 后端旧定义不提前要求删除。

D2 GPUI 云远控过渡：GPUI 新建下载仅接受已配对 LAN 目标，旧云/失效选择进入不可用提示而不回落本机；下载控制不发送
`agent.remote.*` 或生成远程命令。协议/后端 `RemoteTaskDto`、`RemoteTasksChanged`、`agent.remote.*` 与 GPUI 远端模型/Store 防御
结构保留给 D3/D4 同批清理，不得作为活入口复活；LAN 配对、批准、撤销、授权设备与普通本地任务保持。

D3 云任务远控生产路径：Agent 不再构造/启动 `RemoteTaskService`，Gateway 不再宣告或分发 `agent.remote.*` / 远程能力，
cloud remote HTTP/WS 方法与 socket 握手已删除，协议 `ALL_METHODS`/能力移除五个远控方法并列入 `forbidden_prefixes`；
旧有凭据请求必须明确拒绝。LAN/本地任务正例保留；仅 D4 收尾的协议 DTO/事件/状态与 GPUI 防御存储仍保留。

D4 云远控残留清理：删除 `AgentSnapshot.remote_tasks`、`RemoteTasksChanged` 与远控 DTO/状态/GPUI Remote 行模型；
旧快照/旧状态含历史字段仍可读但被忽略，`offline_bindings` 保留且账号隔离不回归。真实 /rpc 负例覆盖 5 个旧远控方法，
R1 observer 对 `/api/v1/tasks/*` REST、events SSE、ws 零请求且可命中控制探针。

E1 GPUI 云离线：`fluxdown_ui_offline` 页面与依赖已移除；`ActivityEntry::Offline`/旧 layout 条目、
命令面板/快捷键和新建下载云离线模式不再存在；`agent.offline.*` 不再由 GPUI 轮询或提交；
本地任务创建/暂停/恢复/重启与配对 LAN 下发保留，旧 `/api/v1/offline/*` 请求由 observer 计数为零；
`1cc1cbfe5` 的 Local Check #211 验证通过。

E2 云离线后端：`OfflineService`、`agent.offline.*` 七个方法、云离线 DTO/能力/错误原因、`native/offline_worker`
与旧 `offline_bindings` 账号缓存已移除；旧 `offlineBindings`/`accountStash` 状态可读但忽略，不续签、不删除、不请求
`/api/v1/offline/*`。七个旧方法通过有效凭据 `/rpc` 明确拒绝且前后状态与出站计数不变；本地任务创建/暂停/恢复/重启保留。

E3 作用域与迁移：Windows 便携只构建 desktop/agent/daemon，Docker 只构建 agent/daemon，构建脚本/最终产物断言拒绝
Worker、额外 CLI、移动端、扩展与 NMH 回归；历史 `offlineBindings`/`accountStash`/`accountUid` 只做本地原子清理，
保存失败保留原文件，重试可重复，不请求远端、不重放、不覆盖用户下载文件。

## 2. aria2 兼容层（真实分派依据：`native/api/src/aria2.rs`、`jsonrpc.rs`、`jsonrpc_ws.rs`）

- 传输：`POST /jsonrpc`（HTTP JSON；也接受不带 `Content-Type` 的 raw body）、`GET /jsonrpc`（WebSocket 升级）；
  二者使用同一 `dispatch_method`。
- 方法：`system.listMethods` 返回 36 个名字（顺序即 `METHOD_NAMES`）；分类：
  - **真实实现（经 `ApiHost`）**：`addUri`、`addTorrent`、`remove`/`forceRemove`、`pause`/`forcePause`、
    `unpause`、`pauseAll`/`forcePauseAll`、`unpauseAll`、`tellStatus`、`tellActive`、`tellWaiting`、
    `tellStopped`、`getUris`、`getFiles`、`getOption`、`getGlobalOption`、`changeGlobalOption`、
    `getGlobalStat`、`purgeDownloadResult`、`removeDownloadResult`、`getVersion`、`getSessionInfo`、
    `system.listMethods`、`system.listNotifications`；
  - **降级（有近似能力，返回合法退化值）**：`getPeers`、`getServers` → `[]`；`changeOption`、`saveSession` → `"OK"`；
  - **明确拒绝（引擎/DB 无对应能力）**：`addMetalink`、`changePosition`、`changeUri`、
    `shutdown`、`forceShutdown` → `"<method> is not supported by FluxDown."`；
  - `system.multicall` 由外层单独实现（每个子调用独立鉴权、成功包成单元素数组、禁止嵌套）。
- 未实现的方法没有伪造成功：`aria2_http_ws_fixture_contract` 断言 `aria2.shutdown` 的稳定错误文案。
- 通知（6）：`aria2.onDownloadStart`、`onDownloadPause`、`onDownloadStop`、`onDownloadComplete`、
  `onDownloadError`、`onBtDownloadComplete`。
- token 规则：HTTP 可走 `X-FluxDown-Token` 头或 `params[0]="token:xxx"`；WS 没有逐帧头，**只**认
  `params[0]="token:xxx"`（`jsonrpc_ws.rs` 固定 `header_token_ok=false`）；`system.listMethods` /
  `system.listNotifications` / `system.multicall` 外层不鉴权（子调用各自鉴权）；错误为
  `{"code":1,"message":"Unauthorized"}`；协议解析错误 `-32700`/`-32600`；未知方法 code 1
  `No such method: ...`。
- 鉴权/来源覆盖：未初始化（`require_token_rejects_takeover_and_jsonrpc_until_a_token_exists`）、
  缺凭据、错凭据、正确凭据、`system.listMethods` 免鉴权、跨源拒绝、扩展同源/无 Origin 允许、
  回环 Host 校验、WS 开关关闭/ token 轮换后断开（见 `test_evidence.json` 的 `aria2-*` 用例）。
- 桌面与服务器形态：API 服务器 config/路由开关在 `native/api/src/server.rs`；`local_server_jsonrpc_enabled`
  / `local_server_api_enabled` 默认与 server 模式覆盖差异由 `tests.rs` 的
  `runtime_switches_hot_toggle_routes_and_cors_without_rebinding`、`management_disabled_returns_404_for_tasks`、
  `require_token_rejects_takeover_and_jsonrpc_until_a_token_exists` 与 `native/agent/src/server_mode.rs` 的
  `rpc_auth_accepts_agent_bearer_access_key_bearer_and_subprotocol_only`、
  `empty_access_key_never_authenticates`、`origin_must_match_host_when_present`、
  `explicit_flag_extends_task_file_actions_to_remote_connections` 等覆盖（见 `test_evidence.json` 的
  `desktop-vs-server-auth`）。**未确认**：尚未新增单独的“编译后 agent --server 子进程黑盒”测试；当前是真实路由 +
  MockHost 的进程内集成测试（见 §6 缺口）。

## 3. 其他 RPC 面与测试

| 面 | 真实实现/注册 | P04 覆盖 | 级别 |
|---|---|---|---|
| `/rpc`（Agent UI Gateway） | `native/agent/src/gateway.rs`（`.route("/rpc", get(rpc_upgrade))`），首帧 `system.hello`；`system.snapshot`/`system.taskPage`/`service.event` | `service_bearer_is_exact_stable_and_private`、`snapshot_is_a_header_and_tables_page_over_the_socket`、`hello_advertises_the_device_link_capability_only_with_a_link_service`、`server_mode_hello_advertises_task_file_actions_by_request_host`；`gateway.rs` 内联断线/重连/鉴权用例 | 集成（进程内真实路由/WS）+ 单元 |
| `/rpc`（Daemon 控制面） | `native/daemon/src/http.rs::.route("/rpc", get(rpc_upgrade))`、`native/daemon/src/rpc.rs`（`DaemonAuth`、`AuthGate`）；认证前只放行 `system.auth.challenge`/`system.auth.prove` | `anonymous_connection_is_refused_everything_but_the_challenge`、`mutual_handshake_authenticates_and_issues_a_session_http_credential`；`native/protocol/src/handshake.rs` 证明域分离/空 token 用例 | 集成 + 单元 |
| REST `/api/v1/*` 与 OpenAPI | `native/api/src/routes.rs`、`server.rs`、`openapi.rs`；`website-v2/public/openapi.json` | `management_api_*`、`openapi_spec_*`、`jsonrpc_*`（`tests.rs`）；`verify_contracts.py` 校验 11 个保留路径同时出现在 OpenAPI 文件与 `routes.rs`、OpenAPI route 常量存在 | 集成 + 静态合同 |
| Native Messaging（NMH，S2/S3 停用） | `native/nmh/src/main.rs`、`native/nmh/tests/relay/main.rs`、`native/agent/src/nmh.rs`（`EXTENSION_PROTOCOL_VERSION=2`） | 源码与历史保留，不再作为本版产品或 CI 目标；`contract-tests` 只运行 `fluxdown_engine`；S3 Windows 包不打包、不启动 | 保留源码，不执行 |
| `/rpc` 与 `/jsonrpc` 不互换 | `routes.rs::JSONRPC="/jsonrpc"`、Agent `gateway.rs` `/rpc`、Daemon `http.rs` `/rpc` | `rpc_surface_contract.json` 断言三处注册 needle；API 测试与 gateway 测试分别使用各自路径 | 静态合同 + 集成 |
| MCP 已删除（P05） | `native/api/src/mcp.rs` 已删除；`routes.rs` 无 `MCP` 常量；`server.rs` 无 `/mcp` 路由/`RouteGroup::Mcp`/`mcp_enabled`；设置/UI/移动端/OpenAPI 同步移除；旧 `local_server_mcp_enabled` 不再被读取 | `verify_contracts.py::check_mcp_removed` 扫描产品源码与 OpenAPI；`native/api/src/tests.rs` 的 `removed_mcp_routes_are_404_with_valid_credentials_and_other_rpcs_still_work` 与 `legacy_mcp_config_key_cannot_enable_any_mcp_route` 用有效凭据断言 `/mcp` 及别名 POST/GET 为 404（非 401/405/200） | 静态合同 + 集成负向测试 |

## 4. 真实下载/解析测试地图（P04 沿用既有可执行测试；级别已标注）

> 所有“本地/真实”测试只访问 `127.0.0.1`/Unix socket 的协议夹具；不连接公网 P2P、真实账号或遥测端点。
> `e2e_local` = 真实引擎下载路径 + 本地 loopback 协议夹具（不是公网端到端）。纯解析测试单独归为单元。

| 能力 | 代表测试（文件::函数） | 级别 |
|---|---|---|
| HTTP Range 多段 / 忽略 Range 回退 / 哈希拒绝 | `native/engine/src/components/segmented.rs::range_server_is_downloaded_in_parallel_segments`、`server_ignoring_range_falls_back_to_single_stream`、`interrupted_segment_resumes_from_where_it_stopped`、`install_download_uses_ranges_and_rejects_hash_mismatch` | e2e_local（本地 HTTP 服务器） |
| 添加/暂停/续传/内容 | `native/engine/src/downloader.rs::resume_206_*`、`resume_answered_by_mismatched_200_keeps_partial_data`、`resume_with_complete_temp_file_skips_download`、`range_server_upgrades_single_probe_get_to_multi_segment`；`download_manager.rs::resume_waits_for_pause_flush_and_stale_done_cannot_pause_new_generation`、`repeated_pause_cancels_pending_resume_request` | e2e_local |
| 校验和/文件存在 | `native/engine/src/download_manager/file_exists_tests.rs::checksum_match_adopts_without_prompt_and_mismatch_cannot_skip`、`resume_keeps_the_name_of_a_registered_zero_byte_partial` | e2e_local |
| FTP | `native/engine/src/ftp_downloader.rs::resume_appends_to_existing_partial`、`failed_checkpoint_flush_does_not_advance_resume_progress` | e2e_local |
| BitTorrent / Magnet | `native/engine/tests/engine/bt_ops/*`、`bt_sparse_add.rs`、`bt_file_selection.rs`（`contract-tests` job 运行整个 `fluxdown_engine`） | e2e_local（本地 swarm 夹具）；公网 P2P **未覆盖** |
| eD2K / Kad | `native/engine/src/ed2k/mod.rs::peer_session_downloads_all_blocks_with_one_slot_request`、`ed2k_resume_snapshot_skips_durable_blocks_and_resets_recreated_temp`；Kad 单元测试在 `ed2k/kad/` | 集成/单元；公网 Kad **未覆盖** |
| HLS / DASH | `native/engine/src/hls_downloader.rs::audio_track_resumes_from_checkpoint_and_drops_partial_tail`、`live_temp_resume_continues_from_saved_sequence`、`slow_vod_init_reports_transfer_and_both_resumed_prefixes`；`dash_downloader.rs::dash_rewrite_keeps_resume_fingerprint`、`dash_drop_keeps_init_and_order`；`native/engine/tests/engine/dash_track_pair_*`、`hls_live_recording.rs`（`contract-tests` job） | e2e_local；真实 ffmpeg remux 用例在无 `FLUXDOWN_TEST_FFMPEG` 时跳过（缺口） |
| RSS / 队列 / 计划任务 / Webhook | `rss/mod.rs` 三例；`download_manager/import_tests.rs`、`scaling_tests.rs`；`download_manager.rs::main_queue_rejects_stop_and_schedule`、`deleting_queue_reschedules_migrated_pending_task`、`schedule_edge_fires_once_per_day`；`webhook.rs::success_records_2xx_and_stops_after_one_attempt`、`client_error_is_not_retried`、`server_error_is_retried`、`invalid_endpoint_never_hits_the_network`、`emit_delivers_to_subscribed_endpoint`、`redirect_is_not_followed_and_not_retried` | 单元 + e2e_local（本地 HTTP/WS webhook 夹具） |

未把“解析通过”当作“能下载”：上表 `e2e_local` 条目均在真实引擎下载路径上运行本地服务器/协议夹具；
纯解析/映射测试只算单元。P04 未新增公网端到端测试（按 POLICY 禁止）。

## 5. 非必要外联的观测与基线（P04 只建基线，不把隐私问题当永久例外）

- **测试样本默认禁止外网**：P04 新增/引用的 Rust/HTTP/WS 测试只使用 `127.0.0.1`/`::1`/Unix socket 夹具；
  没有任何测试调用公网 P2P、官方云、统计或更新端点。`verify_contracts.py` 的 `--self-test` 可抓故意损坏的
  夹具；`outbound_guard.py --self-test` 可抓合成的非回环 IPv4/IPv6、公网 DNS `sendto` 与 `curl` `execve`
  受控失败样本（不产生真实网络请求）。
- **Linux 观测方法**：`outbound_guard.py --wrap -- <command>` 内部执行
  `strace -f -qq -e trace=network,process -o trace.log -- <command>`，随后解析：
  - DNS/`sendto`/`sendmsg`/`sendmmsg` 与 TCP `connect` 的目标 IP（`AF_INET`/`AF_INET6`）：只允许回环/未指定；
  - 代理：代理连接同样以 TCP `connect` 目标出现（若指向非回环代理，测试必须显式归类为“用户指定代理”后才可放行；
    默认基线不放行公网代理）；
  - 子进程：所有 `execve` 记录并打印；`curl`/`wget`/`powershell`/`pwsh`/`nc`/`netcat`/`ssh`/`scp` 等直接失败；
  - 需要真正断网时可在 Linux runner 用独立 network namespace（如 `unshare --net`）包裹，但本次未接入 CI（缺口）。
- **Windows / macOS**：Windows WFP/ETW（DNS 客户端事件、TCP/UDP 事件）与 macOS `pf`/`dtruss` 需管理员/
  签名/特权，GitHub hosted Windows/macOS runner 上无法按普通步骤可靠启用；这两个 OS 的运行时网络观测
  目前只能做 **mock/静态基线**（`verify_contracts.py` + 源码锚点）——列为缺口，不宣称已覆盖。
- **已有基线锚点（`outbound_baseline.json`）**：当前保留 `runtime.rs::run_agent_with_paths` 与
  `update/mod.rs` 两个入口锚点；旧 `fluxcloud_base_url`、`cloud/`、`sync/`、`remote.rs`、`assistant/`
  锚点已随 06-2 C1–C3 移除并改为缺失/禁止恢复检查（`cloud/api.rs`、`cloud/auth.rs`、`cloud/client.rs`、
  `cloud/models.rs`、`cloud/mod.rs`、`update/member.rs` 在 `removed`，旧 token 在 `forbidden_tokens`）。
  这些是 P05+ 的删除/拆分目标，不是允许的永久例外；任何模块被移除时须同步更新该夹具（否则
  `verify_contracts.py` 会失败，促使显式审阅）。
- **隐私问题边界**：基线仅记录源码位置与测试观测方法；本阶段**未**授权保留任何官方云/统计/遥测外联，
  也未把基线中的隐私问题标记为允许。

## 6. 已知缺口（均待后续阶段/CI 验证）

1. ~~`/mcp` 的负向测试尚未实现~~：P05 已删除 MCP 并加入有效凭据负向测试（`check_mcp_removed` + 两个 `tests.rs` 测试）；MCP 相关旧文案/翻译清理的剩余项见 `PROGRESS.md` P05 缺口。
2. 未新增编译后 `fluxdown-agent --server` / `fluxdownd` 两个独立进程的黑盒测试；当前是真实 HTTP/WS
   路由 + `MockHost` 的进程内集成，以及各 crate 的本地路由/引擎测试。真实进程级认证/启动补齐属后续加强项。
3. 公网 P2P（真实 BT swarm、eD2K/Kad 公网节点）、真实账号、遥测/云中转、真实 HLS/DASH 公网源与真实
   ffmpeg remux **未覆盖**；依赖 `FLUXDOWN_TEST_FFMPEG` 的用例在未设置 env 时跳过（已标记跳过）。
4. `outbound_guard.py` 目前只在 `static` 中运行 `--self-test`；尚未把全部 Rust/引擎测试逐个包裹在
   `strace`/network namespace 中（会显著增加时间），也尚未在 Windows/macOS 做运行时观测；这些是缺口。
5. `rust-tests` 仍为 `--lib`；`contract-tests` job 只跑 `fluxdown_engine`（全部测试目标，S2 起不再运行
   `fluxdown_nmh`）。`fluxdown_daemon`/`fluxdown_agent` 的集成测试目标仍需后续补跑（其 lib 单测已运行）。
6. P04 所有新测试/静态检查均**待 CI 验证**；在取得对应 SHA 的 Actions 成功证据前不宣称通过。
