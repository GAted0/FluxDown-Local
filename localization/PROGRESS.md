# FluxDown-Local 进度（PROGRESS）

- **当前分支**：以 `git rev-parse --abbrev-ref HEAD` 为准（P06 执行时为 `work/initial`；基线分支 `local`；本文件不记录会随提交变化的 SHA）。
- **基线**：见 `UPSTREAM.json`（`tag: v0.6.14`，`commit: 66fb030eeb7bc819a00c0f6ac1a049365d6f1e86`）。
- **最近可核验的 Actions 证据**：提交 `3987015e9` 的 `Local Build` → `Resolve version and refs` job 失败（exit code 2）。**已确认**该提交的树中不包含 `scripts/local/**`（`git ls-tree -r --name-only HEAD` 无匹配），因此首个 `python3 scripts/local/record_refs.py` 无法打开文件（python 退出码 2）；已用补提交 `d1c4666ad` 补齐脚本。提交 `d1c4666ad` 的 `Local Check` → `static` 在 `check_build_scripts.py` 失败：旧正则把 `docker/server.Dockerfile` 末尾的本地 `HEALTHCHECK ... curl http://127.0.0.1:.../ping` 误判为 URL 下载；已改为仅拒绝非回环主机的 curl/wget URL，回环健康检查允许。提交 `3e8b01b4f` 的 `Local Check` → `rust-tests` → `Engine tests` 失败（`cargo test -p fluxdown_engine --lib` exit 101；日志只给到 cargo 摘要，具体失败测试名尚未提供）。上游 v0.6.14 `rust-test` 用 `cargo nextest` 跑 engine 单测（每个测试独立进程）；已将 `rust-tests` 全部改为 `cargo nextest run --locked --no-tests=pass --lib` 并安装 `taiki-e/install-action@nextest`（上游同款），避免 engine 全局状态单测在 `cargo test` 共享进程并行执行下互相污染。提交 `e2c579d33` 的 `Local Build` → `windows-portable` 在 `record_refs.py` 失败：Windows runner 的 Python 标准输出编码为 cp1252，`print(markdown)` 的中文表头触发 `UnicodeEncodeError`（exit code 1）；已在该脚本 main 开头将 stdout/stderr `reconfigure(encoding="utf-8", errors="replace")`。提交 `287a056ae` 的 `Local Build` → `windows-portable` 在 Windows 构建完成后的报告生成阶段失败：`_common.tool_versions()` 对 `npm`（Windows 上 `shutil.which` 返回 `npm.CMD`）直接 `subprocess.run(["npm", ...])` 抛 `FileNotFoundError`（exit code 1）；已改为使用 `shutil.which` 解析出的完整路径、捕获 `OSError` 并标记不可用、以 UTF-8 解码；`_common` 同时将 stdout/stderr 设为 UTF-8。Windows 构建与解压副本校验本身已通过（`fluxdown_nmh 0.6.14-local`）。修复后的 P03 验证仍**待 CI 验证**，未通过前不得标为成功。
- **S1 最新可核验 Actions 证据**：提交 `c4f5abaa57f95041499b43da138d611fb43d7792` 的 `Local Check`（run `52534403142`）全部 7 个 job 成功，包括 `Agent legacy cloud notify stack regression`、`Cloud notify removal regressions`、`P04 contract fixtures and static checks`、Rust/GPUI/Web 共用检查。
- **S2 最新可核验 Actions 证据**：提交 `65e2442418e4857da09b4025956489f37d4bf5a8` 的 `Local Check`（run `52546578676`）成功，Windows `gpui-check`、静态工作流注册表检查、Rust/合同/Web 共用检查均通过。
- **S3 最新可核验 Actions 证据**：提交 `88ae4a4f95df71bce67c7a70f2f1ebd3a70b0e8c` 的 `Local Check`（run `52640361549`）成功，Windows 便携构建脚本静态检查、Rust/合同/Web 共用检查通过。
- **S4 最新可核验 Actions 证据**：提交 `bcd6583989de8933d9d4d2e15b7d11faa02e9d46` 的 `Local Check`（run `52653127307`）成功，静态工作流/构建脚本/本地规则与 `verify_acceptance.py --self-test`、Rust/合同/Web 共用检查通过；后续 `Local Build #24` 对 `94f6d1aff46c9f7d43ded14bf38af764596a5210` 成功并产出三个保留工件（历史证据，不对应后续 SHA）。
- **C5 当前状态**：配置同步生产装配、同步服务模块、`agent.sync.*` 协议方法与云同步 HTTP 调用已移除；Local Check 已通过（见下），完整 Local Build 仍待 CI 验证。
- **C5 最新可核验 Actions 证据**：提交 `01b397eb843590c0687426baf10037f0f9173372` 的 `Local Check`（run `52695545027`）成功，Web `syncV2.test.ts`、Rust/合同/共享静态与测试检查通过；C5 实施完成并通过 Local Check。
- **C6 当前状态**：`AgentSnapshot.sync`、`AgentEvent::SyncChanged`、同步 DTO/参数/状态持久化字段与剩余调用已清理；尚未看到对应 SHA 的 Actions 结果，**待 CI 验证**。
- **C7 最新可核验 Actions 证据**：提交 `8557a7bd1704ec8ddede878caf029edbb7bca708` 的 `Local Check`（run `52709930462`）成功，Rust/Web/GPUI/合同/静态检查与逐测试精确回归通过；完整 Local Build 仍待 CI 验证。
- **Local Build #24 历史证据**：提交 `94f6d1aff46c9f7d43ded14bf38af764596a5210` 的 `Local Build` 成功，产出三个保留工件 `local-build-full-windows-x64-portable`、`local-build-full-docker-amd64`、`local-build-full-docker-arm64`；该结果不对应后续 C5–R1 提交。
- **Local Check #197 历史证据**：提交 `8557a7bd1704ec8ddede878caf029edbb7bca708` 的 `Local Check` 六项 job 成功，包含 C5 至 C7 累计代码；不将旧结果套用于 R1 新提交。
- **R1 当前状态**：`local_stack_recovery` 的真实 CloudClient 独立对照、可失败观察器分类计数、旧同步/待发/偏好夹具、合成旧账号重启场景与 Local Check 精确入口已补强；`125332b3e` 的 Local Check #198 因 `cargo fmt` 失败，`1ebea5d3b` 已修正；提交 `a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb` 的 Local Check #199 累计通过。
- **R2 当前状态**：Windows x64 便携 ZIP 的真实中文/空格解压路径、隔离 cwd/用户档案、真实桌面 agent/daemon 启动、偏好写入与重启读取、文件/无回退验收及 media-report 证据校验已实施；提交 `a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb` 的 Local Check #199 与 Local Build #25 均成功，Local Build 产出三个保留工件。
- **D1 当前状态**：Docker 内嵌 Web 的云远控方法导出、DTO、事件/快照字段、下载页远控行与指令路由、云派发目标与重连提示已移除；保留 link 配对/批准/撤销/授权设备、本地任务和队列；已包含在提交 `7eeb9314993f5a4a74d4277df0994b2fbe8ad801` 的 Local Check #203 累计验证中。
- **D2 当前状态**：GPUI 下载页/新建下载已移除云远控目标、云任务行投影与远控命令派发，账号设备刷新不再调用 `agent.remote.reconnect`；保留已配对 LAN 目标、配对/批准/撤销、本地任务与离线下载路径；提交 `7eeb9314993f5a4a74d4277df0994b2fbe8ad801` 的 Local Check #203 成功，包含 Windows GPUI 精确测试；Local Build 未见同 SHA 结果，**待 CI 验证**。
- **D3 当前状态**：云任务远控生产路径已拆除：`remote` 模块、`RemoteTaskService` 启动/回收、Gateway remote 分发与能力、cloud remote HTTP/WS 端点、协议 `agent.remote.*` 方法与能力已移除；旧 5 个远控方法列入凭据拒绝回归，LAN/本地快照正例保留；已包含在提交 `405f6ad0402132219f09cdfcd6a67c51bb1244a7` 的 Local Check #208 累计验证中。
- **D4 当前状态**：协议 `AgentSnapshot.remote_tasks`/`RemoteTasksChanged`/远控 DTO/命令、`AgentState`/`AccountRuntimeData` 的 remote 元数据、GPUI 远控行/模型/Store 残留已移除；旧快照/旧状态含历史字段可读且不恢复远控；R1 observer 增加远控 REST/WS/SSE 零请求断言与可命中反向探测；提交 `405f6ad0402132219f09cdfcd6a67c51bb1244a7` 的 Local Check #208 成功；Local Build 未见同 SHA 结果，**待 CI 验证**。
- **E1 当前状态**：GPUI 云离线下载页、导航/活动栏/命令面板/快捷键、`agent.offline.*` 调用与 visibility 后台轮询、新建下载云离线混合入口、旧布局/旧账号缓存消费与 `fluxdown_ui_offline` 依赖已移除；本地任务、配对 LAN 下发与 Web 原有无离线功能保留；提交 `1cc1cbfe550f7e61d46dc5d969ecc137b910543e` 的 Local Check #211 成功；Local Build 未见同 SHA 结果，**待 CI 验证**。
- **E2 当前状态**：Agent `OfflineService`/`offline_task`/`with_offline`、`agent.offline.*` 七个方法、云离线 DTO/能力/错误原因、`native/agent/src/offline/**`、`native/protocol/src/cloud_offline.rs`、`native/offline_worker/**` 与账号离线绑定缓存已移除；旧离线状态/地址不再续签或删除；本地任务与普通下载链路保留；已包含在提交 `d24ef7c3676f896dee7135f69b0b6db1d046b702` 的 Local Check #216 累计验证中。
- **E3 当前状态**：已补构建作用域断言（Windows 三入口、Docker 仅 agent/daemon、拒绝 Worker/额外 CLI/移动端/扩展/NMH）与旧云绑定可重复原子本地迁移；历史无账号/旧配置/完成暂停失败/残缺记录/两次重启/保存失败均覆盖；提交 `d24ef7c3676f896dee7135f69b0b6db1d046b702` 的 Local Check #216 成功；Local Build 未见同 SHA 结果。
- **E4 当前状态**：06-1 第④⑤组已完成证据复核；Local Check #216（`d24ef7c36`）六项 job 成功；Local Build #26（`c26c1c5f2`）为历史失败（amd64 因 Cargo 1.101 默认 git CLI 抓取 `zerx-lab/rqbit` 锁定 rev 失败，Windows/arm64 成功）；修复提交 `2faf505252039583bfcefe86d56789ea77eb622e` 的 Local Build #27 成功（Reuse Local Check 六项、三目标、Final acceptance；run https://github.com/Gated0/FluxDown-Local/actions/runs/53103789559）；#218 对 `2faf505` 被并发取消，不写 #218 成功；G12/G13/G14 保留。
- **06-2 A1 当前状态**：Web 云账号入口（登录/注册、资料、云设备、会员/订单/推荐、账号活动栏与头像菜单）及独占包装器/类型已移除；保留本地访问密钥登录、设置、LAN 配对/批准/撤销、下载与本地通知；新代码待 CI。
- **06-2 A2 当前状态**：Windows GPUI 云账号入口（登录/注册/验证码、资料、云设备、套餐/订单/推荐、云主题入口、账号活动栏/头像菜单/命令面板/设置页/弹窗）已移除；保留本地配对码/发现/SAS/批准/重命名/撤销、本地设置、gateway、任务与主题；提交 `773867d3bc19961324f2e108d88cb269878e6a16` 的 Local Check #224 六项 job 成功（含新增 `GPUI pairing and local entry regressions` 步骤）；当前 SHA 未运行 Local Build。
- **06-2 B1 当前状态**：`agent.device.list/rename/delete/disconnect` 四个云设备 RPC、后台云设备刷新、`CloudDevicesChanged`、`AgentSnapshot.cloudDevices`、`CloudDevice` DTO、agent 云设备 HTTP 方法与 GPUI/Web 云设备消费已拆除；保留 `SessionDeviceDto` 最小登录设备字段、设备标识、LAN 配对/控制凭据与真实已配对设备；已随提交 `e3fd951b39792d9c47d64705563430ba9f87ba68` 的 Local Check #235 累计验证通过。
- **06-2 B2 当前状态**：`agent.plan.list`、`agent.order.create/get/list`、`agent.referral.summary/listCodes/createCode/deleteCode/listRecords/validate` 十个云套餐/订单/推荐 RPC、`CloudApi` 对应方法、`CloudOrder`/`CloudReferral*` DTO、`CAPABILITY_AGENT_BILLING/REFERRALS`、支付/套餐/推荐错误映射与 Web 错误表已拆除；保留登录会话的 `CloudPlan`/`CloudSubscription`、本地下载计划/调度器、LAN 与本地功能；已随提交 `e3fd951b39792d9c47d64705563430ba9f87ba68` 的 Local Check #235 累计验证通过。
- **06-2 B3 当前状态**：`agent.profile.*` 十三个云资料 RPC、`profile_request`/头像上传与清除/删除云账号、`CloudProfile`/`ProfileAvatarSetParams`/`AvatarCrop`/`AVATAR_SOURCE_MAX_BYTES`、`avatar.rs` 头像规范化与远程 URL 解析、`profile_refreshes` 代次和 Origin ID/存储错误映射已拆除；保留 `CloudUser`/`AgentSessionDto`/`CloudPlan` 登录共享字段、本地登录密码/访问密钥、LAN 配对与本地设置；已随提交 `e3fd951b39792d9c47d64705563430ba9f87ba68` 的 Local Check #235 累计验证通过。
- **06-2 C1 当前状态**：移除 `AGENT_CLOUD_ENDPOINT_GET/SET`、`CloudEndpointDto/SetParams`、`cloudBaseUrlOverride`/`issuer` 地址覆盖与 `CloudApi` 模块、更新包会员凭据（`MemberCredentials`/`member.rs`）、NMH/embedded 的云 API 注入；更新保持匿名官网检查与本地统一出口，云认证 `CloudClient`/`CloudAuthService` 留待 C2；提交 `e3fd951b39792d9c47d64705563430ba9f87ba68` 的 Local Check #235 六项 job 成功（含四个已移除云 RPC 正向对照、legacy 栈、Web clean/legacy）；当前 SHA 未运行 Local Build。
- **06-2 C2 当前状态**：FluxCloud 登录、注册、设备验证、验证码、资料刷新、密码重置、注销、令牌刷新与开机凭据恢复已拆除；删除 `native/agent/src/cloud/`、`CloudAuthService`/`CloudClient`、`AGENT_AUTH_*` 十方法、`AGENT_SESSION_GET`、`CAPABILITY_AGENT_AUTH`、`AgentSessionDto`/`CloudUser`/`CloudPlan`/`CloudSubscription`/`CloudConnection*`/`SessionChanged`/`SessionRevoked` 与云认证错误原因；保留本地 `session_auth`、`AuthThrottle`、`RpcCredential`、`gateway_user_token`、本地 setup/login、LAN 凭据与 `/rpc` 鉴权；旧 `credentials`/`session` 状态由迁移清理；提交 `24d7aa222103fe5912c130cd15370fc59fea84dd` 的 Local Check #237 六项 job 成功（含 `cargo fmt --all --check`、合同静态检查与 Cloud auth 回归）；当前 SHA 未运行 Local Build。
- **06-2 C3 当前状态**：云客户端装配已随 C2 清空，本轮补齐清理与旧状态闭环：删除 `Lane::Cloud`/`CLOUD_PREFIXES`/`RequestLanes.cloud` 云命名残留（改为 `Lane::Plugin`/`PLUGIN_PREFIXES`/`plugin`），`LEGACY_CLOUD_BINDING_KEYS` 增加 `cloudBaseUrlOverride`，旧账号/会话/endpoint/云设备字段只做本地迁移清理；新增空配置、合成旧配置、迁移失败与第二次启动测试；合同静态检查确认无云装配回退、旧路径只验证缺失/禁止恢复；提交 `6d54068fee2b9cf95112b5b95f20ef945b46cacb` 的 Local Check #238 六项 job 成功（含 `cargo fmt --all --check`、合同静态检查与 Agent 测试）；当前 SHA 未运行 Local Build。
- **06-2 V1 当前状态**：联验 06-1/06-2 的 G12 云账号、AI 助手与剩余外联；补齐历史 wire 清单计数（13 通知、14 同步、5 远控、7 离线、4 设备、2 endpoint、4 cloudTheme，共 49；另有 auth 11、billing 10、profile 13、assistant 15）、`ALL_METHODS` 前缀缺席、能力缺席与 legacy 过期会话夹具；G12 仍因独立更新、BT 云上报/配置、插件宿主与 G14 UI/资源余项未关闭；新代码待 CI。
- **06-2 U1 当前状态**：核对官方应用内更新入口：Windows GPUI 与 Web 当前均无检查/下载/安装/跳转入口，GPUI 更新窗口 ID `WindowKey::UpdatePrompt` 与引擎旧 `auto_check_update=true` 默认已删除，旧配置启动迁移清理该键；`general.update_channel`/`general.auto_check_update` 仅作为旧客户端兼容设置保留且无 UI/消费者；`UpdateStatusDto`/`UpdateChanged`/`AgentSnapshot.update` 仍由快照/初始化引用暂留；浏览器 clean/legacy 补关于页版本、旧更新偏好忽略与零 `agent.update.*` 验证；新代码待 CI。
- **06-2 U2 当前状态**：拆除官方更新状态、服务与协议依赖：删除 `native/agent/src/update/**` 的检查/下载/安装/发布/便携更新 worker，保留最小本地重启模块 `native/agent/src/restart.rs`；删除协议 `UpdateStatusDto`/`UpdateChanged`/`UpdatePhase`/`UpdateFailure`/`UpdateInstallKind`/`UpdateManualReason`/`ReleaseNoteDto`、`AgentSnapshot.update` 及运行时/嵌入初始状态；`bundle_watch` 使用本地 `current_exe_path`；新增 `agent.update.{check,download,install,cancel}` 固定字符串负例与注册表缺席，保留本地队列/下载属性更新；旧 `update` 快照字段仅兼容忽略；新代码待 CI。
- **上下文恢复顺序**：`PROGRESS.md` → `UPSTREAM.json` → `POLICY.md` → `BASELINE.md` → `WINDOWS-FILES.md` → `UPDATE.md` → `CI.md` → `CONTRACTS.md`。

## S1 三目标范围与共享测试迁移（历史；S2/S3 已完成，S4 已实施待 CI）

- **当前产品范围**：只支持 Windows x64 原生便携 ZIP、Debian 13 Docker `linux/amd64` / `linux/arm64`；Docker 内嵌 Web 保留。其余源码保留、不作产品或必测平台；详见 `POLICY.md` §0。旧的移动端/扩展/其他平台记录保留为历史。
- **测试迁移**：`native/mobile/tests/mobile/cloud_notify_e2e.rs` 的旧 `cloudNotify` 兼容行为迁移到平台中立的 `native/agent/tests/local_stack_recovery.rs::legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart`：真实 agent + 真实 daemon、服务端临时观察器（无固定端口）、无账号旧状态、修改默认保存目录、回环下载、重启保留、重连/退出，且通知端点与 `/api/v1/devices/current` PATCH 零请求。移动端专用 `embedded_host`、`local_e2e` 与库测试不再作为 CI 门禁，源码与历史保留。
- **已有等效测试复用**：`native/agent/src/gateway.rs::removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged` 继续覆盖有效凭据/未授权/局域网会话拒绝旧通知 RPC、状态不变与无外联；`native/agent/src/runtime.rs::run_agent_startup_serves_legacy_state_without_cloud_notify_requests` 已改为临时端口观察器并区分对照/产品计数；`daemon_projection_covers_idle_success_failure_reconnect_exit_and_ui_privacy` 保留。
- **CI**：`.github/workflows/local-check.yml` 移除 Mobile core compile、Mobile library tests、Mobile embedded host integration tests 及全部 `fluxdown_mobile` 调用；保留 C2/C3/C4、Web/GPUI/Rust 共用验证，并新增 `Agent legacy cloud notify stack regression` 精确运行迁移后的集成测试。
- **静态合同**：`verify_contracts.py` 停止 Kotlin/Swift 移动端方法表校验与 `check_mobile_sync_removed`；`check_mcp_removed` 仅精确跳过 `mobile/`、`native/mobile/`，仍扫描其余 `native/`、Web、Rust、GPUI 与通配检查；保留 `check_gpui_sync_removed`，并补休眠 Path 排除与旧 GPUI 标记回归自检。`test_evidence.json` 移除 mobile 目标并登记迁移后的 agent 集成测试。
- **验证状态**：`c4f5abaa57f95041499b43da138d611fb43d7792` 的 Local Check 全部 job `success`，其中迁移后的 `Agent legacy cloud notify stack regression` 已执行成功；S1 实施完成并通过 CI 验证。S2 随后由 `65e2442418e4857da09b4025956489f37d4bf5a8` 验证通过；S3、S4 尚未实施。
- **CI 修复**：`24181f553` 的 Actions 暴露 `native/agent/tests/local_stack_recovery.rs` 新集成测试引用未定义的 `STEP`（改为既有 `TOKEN_WAIT`），以及 `cargo fmt --all --check` 对 `runtime.rs` 调用换行和 `CloudObserver` listener 链式调用的两处差异；`c4f5abaa` 修正后 Local Check 成功。

## S2 Local Check 与 Local Maintenance 收窄（历史；S3 已完成，S4 已实施待 CI）

- **GPUI Windows 检查**：`.github/workflows/local-check.yml` 的 `gpui-check` 改为 `windows-latest`，显式安装/使用 `x86_64-pc-windows-msvc`，所有 run 保持 `shell: bash`；删除 Linux apt 安装；编译 `fluxdown_ui_app`、`fluxdown_agent`、`fluxdown_daemon` 的 `--features fluxdown_agent/desktop --bins` 组合；保留 assistant 移除回归，并以完整路径 `store::tests::local_settings_writes_do_not_route_through_cloud_sync` 的 `--lib --exact` 校验恰好 1 个测试且通过。
- **Local Check 收窄**：删除独立 `extension` 作业、`Native Messaging relay tests`、`fluxdown_nmh`/`fluxdown_cli` 的编译与测试目标、`mobile` 遗留门禁；保留 Rust 共享库/协议/合同、下载媒体、鉴权/设置/外联、Web SPA 与 clean/legacy 浏览器检查。Ubuntu 仅保留服务、容器及共享组件任务。
- **Local Maintenance**：`maint.py` 移除 `fluxDown` npm lock 操作与 `fluxDown/package-lock.json` 允许路径，删除 workflow 的 `actions/setup-node@v4`；保留 Cargo、`web/`、`scripts/` 的真实锁文件，以及手动 `format`/`generated`。
- **静态检查与合同**：`check_locks.py`/`check_build_scripts.py`/`check_local_rules.py` 移除 `fluxDown` 锁/package、`native/nmh/build.rs`、`build_extension.py` 等本版外专项检查；`check_workflows.py` 增加禁用平台/旧 job 与显式 `-p` 目标校验，并加入合法 Web 与非法 extension 对照自检；`test_evidence.json` 移除 `native-messaging` 目标，保留 `verify_contracts.py` 的共享合同检查与 `check_gpui_sync_removed`。
- **验证状态**：`65e2442418e4857da09b4025956489f37d4bf5a8` 的 Local Check（run `52546578676`）全部 job `success`，Windows `gpui-check`（含 Strawberry Perl PATH、assistant 与 C4 回归）已通过；S2 实施完成并通过 CI 验证。S3、S4 尚未实施。
- **未覆盖（须单列）**：Windows 托管 runner 无交互桌面会话，不能验证真实托盘图标、声音播放/设备切换或人工窗口交互；本卡只验证 Windows 编译、测试与非交互启动断言，不宣称 GUI 交互已验证。
- **CI 修复**：Windows `gpui-check` 首次运行因 `openssl-src` 调用 Git Bash 自带 `perl` 缺少 `Locale::Maketext::Simple` 失败；`GITHUB_PATH` 方案未改变 Git Bash 的 `perl` 解析，改为在每个 Windows cargo 步骤内显式前置 `/c/Strawberry/perl/bin:/c/Strawberry/c/bin` 到 `PATH`，并在准备步骤验证 `Locale::Maketext::Simple` 可加载；随后 `check_workflows.py` 又把多行 `cargo check ... \` 误判为缺少 `-p`，现先合并 shell 反斜杠续行再校验，并补正反自检；`65e2442418e4857da09b4025956489f37d4bf5a8` 的 Local Check 已通过。

## S3 Windows 便携包与扩展专用入口收窄（历史；S4 已实施待 CI）

- **Windows 包内容**：`build_windows_portable.py` 的 Cargo 包列表改为 `fluxdown_ui_app`/`fluxdown_agent`/`fluxdown_daemon`（启用 `desktop` 与 `local-portable` feature），`MAIN_EXES` 删除扩展 Native Messaging Host，复制/PE/版本资源/报告/解压校验同步去除；`verify_acceptance.py` 删除旧 Host 必选项并增加 `_nmh.exe` 注入负例自检；`check_local_rules.py` 增加包脚本与清单防回归检查。
- **运行时/界面禁用**：新增 `local-portable` feature：agent 不启动 NMH IPC、不自动注册、不执行 NMH/ComSpec 诊断修复，Windows shell-open 与 Gateway 的扩展安装/状态入口返回 Unsupported；GPUI 设置隐藏扩展引导区，Web 关于页移除扩展商店安装卡片；共享下载接管、通用捕获、任务、RPC、鉴权、端口与本地通知保留。
- **启动验证**：旧 `fluxdown_nmh --version` 冒烟替换为 `fluxdown-agent --server` 临时目录、无真实凭据、127.0.0.1 临时端口、60 秒超时并回收整个进程树的启动验证；FFmpeg/ffprobe/yt-dlp 既有校验和媒体测试保留。
- **文档/路径**：`WINDOWS-FILES.md` 移除包内 Host 与 NMH 文件/注册表项，标明本地版移除项，补充便携启动失败临时日志；核实便携数据根仍以主程序 EXE 所在目录的 `portable_data` 为准，未引入调用者工作目录依赖。
- **验证状态**：`88ae4a4f95df71bce67c7a70f2f1ebd3a70b0e8c` 的 Local Check（run `52640361549`）全部 job `success`；S3 实施完成并通过 CI 验证。S4 已实施待 CI 验证。
- **CI 修复**：`15ba77e5f` 的 Agent 编译暴露 `diagnostics.rs` 中 `local-portable` 的 NMH 拉起分支返回 `Vec` 而普通分支为 `Option<DiagnosticCheckDto>`；已将本地便携分支改为 `None` 以匹配既有 `checks.extend(Option)` 语义；`88ae4a4f9` 修正后 Local Check 成功。

## S4 Local Build 三产品收窄与工件集合验收（本轮；Local Check 通过，Local Build 待 CI）

- **Local Build 工作流**：`.github/workflows/local-build.yml` 删除 `source`/`extension` 生产作业、下载、上传、路径与条件；删除 `mode` 输入与 baseline 分支，正式构建固定 `full`；保留 `resolve`/`preflight`/复用 Local Check/Windows x64 便携/Docker amd64+arm64/最终验收；所有保留任务绑定同一 `github.sha`（同仓 PR 为 merge ref）；所有原生 Runner、只读权限和失败传播保留。
- **工件与摘要**：只上传 `local-build-full-windows-x64-portable`、`local-build-full-docker-amd64`、`local-build-full-docker-arm64`；删除 `local-build-meta` 与 `acceptance-report` 额外上传，refs/version 与验收报告写入步骤摘要；验收失败仍写报告、保留非零返回码。
- **平台入口/预检**：`platform_build.py` 只允许 `windows`/`docker` 与 `full`，preflight 只要求保留脚本与 `verify_acceptance.py`，不再要求 `build_extension.py`/`make_source_bundle.py`；旧脚本保留在树中但不由本版执行。
- **验收与静态合同**：`verify_acceptance.py` 移除 `check_extension`/`check_source` 调用，增加严格产品集合检查（三项目录、恰好 amd64/arm64、拒绝额外目录/架构），新增 self-test 正常三包与额外扩展/架构负例；保留 `expected_source_sha`/`source_sha` 与媒体工具 `source` 校验；`check_workflows.py` 新增上传/下载名称与路径、矩阵展开、保留 job/needs/runner、步骤摘要与失败处理静态检查及自检；`check_build_scripts.py`/`check_local_rules.py` 更新预检与旧入口防回归。
- **文档**：同步 `POLICY.md`、`CI.md`、`PROGRESS.md`、`CONTRACTS.md`（如涉及）；保留 LICENSE、对应源码获取入口、同 SHA 构建脚本、第三方说明，不因只交付三项而取消源码可获得性。
- **验证状态**：`bcd6583989de8933d9d4d2e15b7d11faa02e9d46` 的 `Local Check`（run `52653127307`）成功；本机未运行构建、测试、格式化或容器；完整 `Local Build`（三项真实工件与最终验收）尚未见同 SHA 结果，**待 CI 验证**。

## C5 配置同步服务与 `agent.sync.*` 移除（历史；Local Check 已通过）

- **同步服务移除**：删除 `native/agent/src/sync/**`（含 pull/push、SSE、pending、冲突、集合对账与历史）与 `lib.rs::pub mod sync`；`runtime.rs::start_cloud_services`/`CloudServices` 不再构造、启动或回收 `SyncService`/`sync_task`；`embedded.rs` 同步移除装配与任务；`cloud/api.rs` 删除 `sync_events`/`sync_pull`/`sync_push`；`remote.rs` 旧测试不再调用同步 SSE。
- **Gateway/协议收紧**：`gateway.rs` 删除 `SyncService` 字段、构造参数、`sync_value`/`sync_error_data`、全部 `AGENT_SYNC_*` 分发、同步重连与 lane 特判；`AGENT_PREFERENCES_PATCH` 的 `sync` 参数保持兼容但本地写入一律走 `LocalSettings::set_preference`，不再标脏或排队推送；`native/protocol/src/method.rs` 删除 14 个 `AGENT_SYNC_*` 常量、`ALL_METHODS` 条目、`CAPABILITY_AGENT_SYNC` 及能力枚举，更新 `method_literals`。
- **旧 RPC 防回归**：`gateway.rs::removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged` 扩充覆盖全部 `agent.sync.*` 旧方法（有效凭据 Unsupported、状态/任务不变、错误凭据仍 401、本地 RPC 正常）；`test_evidence.json` 登记 `agent-sync-removed-negative`。
- **旧状态不重放**：`runtime.rs::run_agent_startup_serves_legacy_state_without_cloud_notify_requests` 在旧状态夹具中加入带脏标记的旧 `syncEntries`/`syncChoices`，断言启动后无同步/通知外联请求；C2 `LocalSettings` 测试继续断言本地写入不产生同步脏键或待发副作用。
- **合同**：`rpc_surface_contract.json` 将 `agent.sync.` 移入 `forbidden_prefixes`；`outbound_baseline.json` 将 `agent-sync-module` 移入 `removed`，并登记 `sync_events`/`sync_pull`/`sync_push`/`SyncService` 禁止回退 token；`verify_contracts.py` 对 Rust/Web 方法表统一拒绝 `agent.sync.`，补充自检与移除记录断言。
- **保留**：本地设置、日志级别、图标、revision/回滚/重启持久化、GPUI/Web 本地写入、共享受管功能、远控（`agent.remote.*`）、云认证/账号等非同步云路径与既有通知防回归不变。
- **验证状态**：`01b397eb843590c0687426baf10037f0f9173372` 的 `Local Check`（run `52695545027`）成功；本机未运行构建、测试、格式化或容器；完整 Local Build 仍待 CI 验证。
- **CI 修复**：`1d10cc90d` 的 Web `syncV2.test.ts` 仍断言 Rust `agent.sync.*` 方法定义与 `ALL_METHODS` 保留，导致 1 个 Web 单测失败；已迁移为断言 14 个旧方法在 Rust 方法表/`ALL_METHODS`/Web `METHOD` 中均不存在，并保留 `DAEMON_PLUGIN_REMOVALS` 对照；`01b397eb8` 修正后 Local Check 成功。

## C6 云同步协议、事件与状态清理（本轮；待 CI 验证）

- **协议/事件**：移除 `AgentSnapshot.sync`、`AgentEvent::SyncChanged`、`SyncStatusDto`/`SyncOutdatedDeviceDto`/`SyncScope*`/`SyncCollectionPolicy*`/`SyncPending*`/`SyncBulk*`/`SyncHistory*`/`SyncLocalOnlyParams`/`SyncPrefer`；同步清理 `event.rs` 初始化/投影/apply、`coalesce.rs` touch 分支、`protocol/lib.rs` 导出与 `protocol/agent.rs` 定义。
- **Agent 状态与调用**：`state.rs` 移除旧 sync 条目/水位/脏键/集合/待发/历史/选择字段与投影方法，保留账号级 remote/offline 绑定（`AccountRuntimeData`/`account_stash`）；`runtime.rs`、`embedded.rs`、`cloud/client.rs`、`diagnostics.rs` 删除同步快照/事件/摘要构造；`gateway.rs` 本地偏好写仍走 `LocalSettings`，旧 `sync` 字段无运行时效果。
- **旧状态兼容**：`AgentState` 对新旧 JSON 保持 serde 默认/忽略未知字段；`runtime.rs::run_agent_startup_serves_legacy_state_without_cloud_notify_requests` 注入旧 `syncEntries`/`syncChoices` 并断言无同步/通知外联；C2 本地设置测试迁移为不依赖已移除 sync 结构，保留 revision、默认值、失败回滚、重启与无待发副作用断言。
- **测试/合同**：`web/syncV2.test.ts` 迁移为 Rust/Web 均无同步方法及 DTO；`rpc_surface_contract.json` 新增 `sync_schema_removed`，`verify_contracts.py::check_sync_schema_removed` 与自检/已移除方法防回归同步；`outbound_baseline.json` 保留 `agent-sync-module` removed 与同步网络 token 防回退；`test_evidence.json` 更新 C2 精确测试名与 `agent-sync-removed-negative`。
- **休眠平台**：`native/mobile` 的旧 `SyncChanged`/`SyncStatusDto` 引用按用户要求不重新移植/生成；该目录不在 Windows/Docker 目标构建中，记录为未来上游合并时需同步更新的休眠源码，不计本版编译缺口。
- **验证状态**：本机未运行构建、测试、格式化或容器；C6 修改的 Actions 结果**待 CI 验证**。
- **CI 修复**：`ff8b2aa8b` 的 Local Check（run `52703775812`）中 Web、GPUI、Rust 编译、Rust 测试、合同与静态规则均成功，仅 `static` 的 `cargo fmt --all --check` 报出 `local_settings.rs` 断言换行与 `protocol/src/lib.rs` re-export 换行两处差异；`bba90a91e` 已按 rustfmt 形态修正，该修复提交尚未推送到 origin，待同 SHA CI 验证。

## C7 保留目标有效路径与测试证据补证（本轮；待 CI 验证）

- **真实云出口观察器**：`native/agent/tests/local_stack_recovery.rs` 的 `CloudObserver` 新增 `/api/v1/sync/events`、`/api/v1/sync/items` 独立计数与对照请求，保留通知专属端点与 `PATCH /api/v1/devices/current` 计数；启动、改保存目录、回环下载、重启与退出各阶段断言 product/通知/设备 PATCH/sync events/sync items 均为 0。
- **鉴权/状态回归**：`gateway.rs::removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged` 以真实 `/rpc` 有效凭据覆盖 `agent.cloudNotify.*` 与 `agent.sync.*`，断言 Unsupported、任务/队列/快照不变、错误凭据仍 401、本地 `system.ping` 正常；`run_agent_startup_serves_legacy_state_without_cloud_notify_requests` 保留旧状态零产品请求断言。
- **Web 真实页面**：`scripts/local/web/assistant_browser_check.mjs` 的 cloud API 零请求检查扩展到 `/api/v1/notifications*`、`/api/v1/sync/*`、`/api/v1/devices/current`；`clean`/`legacy` 两场景继续分别执行页面进入、创建任务、原有行保留、一次 `createMany`、关闭对话框与 assistant/cloudNotify 零调用断言。
- **Local Check 真实执行**：`.github/workflows/local-check.yml` 将旧通知/同步移除回归与本地设置写路径回归由 OR 过滤器改为逐测试循环执行（每个测试独立 `cargo nextest ... --no-tests=fail`）；`check_workflows.py` 增加禁止关键测试被 OR 过滤器合并的静态检查。
- **目标边界**：未重新启用扩展、移动端、CLI、其他平台构建；Windows 托管 runner 只提供编译与 GPUI 单测证据，不宣称真实托盘/声音/交互已验证；Docker 的 Debian 13/Web/就绪/无凭证拒绝/卷持久化/媒体/SHA 仍由 Local Build 的真实 Docker 路径验证（当前 SHA 待 CI）；未启动 06-1 第④组。
- **验证状态**：`8557a7bd1704ec8ddede878caf029edbb7bca708` 的 `Local Check`（run `52709930462`）成功；本机未运行构建、测试、格式化或容器；完整 Local Build 仍待 CI 验证。
- **CI 修复**：`check_workflows.py` 新规则发现 `local-check.yml` 的 PAC JS 与 Native download/media 步骤仍使用 OR 过滤器；已一并改为逐测试循环执行，重跑待同 SHA CI 验证。
- **CI 修复**：`a367b3d67` 的 `cargo fmt --all --check` 报出 `local_stack_recovery.rs` 两处 `observer.control(...)` 链式调用换行差异；已按 rustfmt 形态合并，修复提交待同 SHA CI 验证。

## R1 保留目标证据强度补强（本轮；待 CI 验证）

- **独立应用出口对照**：保留 `CloudObserver::control` 的四条控制头检查；`legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart` 通过真实 agent `CloudClient` 的 `agent.plan.list` 只读公开路径请求同一观察器，先用 `AGENT_CLOUD_ENDPOINT_GET` 断言已装载的 `baseUrl` 为回环地址，再等待 `GET /api/v1/plans/catalog` 计数到达且只计一次，证明不是仅检查配置文件或直接 socket。
- **可失败分类对照**：新增 `cloud_observer_counts_only_matching_product_methods_and_paths`，用不带控制头的合成 product 请求逐项验证通知、设备 PATCH、sync events/items、plans 路径、错误方法和无关路径不误计；正式进程阶段在启动时先断言 product=0，再用独立 plan 对照后的基线断言 `product_hits == plan_catalog_hits`，不清零覆盖启动请求。
- **旧状态夹具**：`seed_legacy_cloud_notify_state` 使用脱敏旧 `cloudNotify`、旧同步状态/脏条目/选择/待发/历史/集合策略和偏好 revision；无账号场景继续全零并断言旧 `sync` 不进入快照、偏好保留。新增 `legacy_sync_account_state_preserves_preferences_without_sync_requests` 合成旧账号 fixture，覆盖启动、无损坏/未整库重置、会话保留、偏好本地写入、两次重启、旧同步字段不重放，并按端点区分通知/设备 PATCH/sync events/sync items 为零。
- **调试地址与入口**：`cloud/client.rs` 保持 `ENDPOINT_EDITABLE = cfg!(debug_assertions)`，移除测试进程的 `FLUXCLOUD_BASE_URL` 注入；仅在回环观察器与临时目录使用脱敏虚构凭据。Local Check 保留原 `--exact --ignored` 真实 daemon 入口，新增 observer 对照与旧账号测试的独立名称、`running 1 test` 输出校验，`check_workflows.py` 校验这些入口且禁止 OR 合并关键测试。
- **验证状态**：`125332b3e` 的 Local Check #198 仅因 `cargo fmt` 失败；`1ebea5d3b` 修正后随 `a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb` 的 Local Check #199 累计通过；本机未运行构建、测试、格式化或容器。
- **CI 修复**：`125332b3e` 的 `cargo fmt --all --check` 报出 `local_stack_recovery.rs` 三处断言换行差异；已按 rustfmt 形态修正，修复提交待同 SHA CI 验证。

## R2 Windows 便携默认路径验收（本轮；待 CI 验证）

- **路径优先级核对**：确认 `native/engine/src/data_dir.rs::resolve_data_dir_inner`、`native/agent/src/runtime.rs::resolve_agent_data_dir`/`engine_data_dir`、`crates/app/src/app.rs::DesktopPaths::resolve` 均以便携 `portable` 标记 + 当前 EXE 所在目录的 `portable_data` / `portable_data/agent` 为默认；普通 Agent 与 GUI 使用同一判定，`--server` 不是本验收的推断依据（既有 `verify_agent_server_startup` 保留为独立服务冒烟）。
- **真实 ZIP/进程验收**：`build_windows_portable.py::verify_portable_default_paths` 将最终 ZIP 解压到新中文/空格目录，独立空 cwd、隔离 `USERPROFILE`/`LOCALAPPDATA`/`APPDATA`/`TEMP`/`HOME`，清除全部 `FLUXDOWN_*` 环境变量且不预建 `portable_data`；启动正常桌面 `fluxdown-agent.exe`（不使用 `--server`），通过真实 WebSocket 客户端写入 `desktop.app_icon` 偏好并重启读取。
- **文件与回退断言**：等待并核对 `portable_data/flux_down.db`、`daemon.token`、`daemon-endpoint.json`、`agent/agent-state.json`、`agent/agent.token`、`agent/gateway-endpoint.json`、`agent/logs/agent.log`；确认 cwd 无新建、隔离用户档案无 FluxDown 数据；偏好 revision 与值跨重启保留，快照无旧 sync 字段；每次子进程有超时/退出/进程树清理，验证不修改 ZIP 哈希。
- **验收证据/失败样例**：`media-report.json::portable_default_paths` 绑定实际 ZIP SHA-256、`program_version`、`source_sha`、路径/偏好/重启/无回退布尔项；`verify_acceptance.py::windows_portable_path_issues` 校验缺证据、目录错误、哈希不一致、版本/source 不一致及重启次数不足，并新增 self-test 反例。
- **验证状态**：`a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb` 的 Local Check #199 与 Local Build #25 均成功；Local Build 三个保留工件已产出。真实 GUI 交互、托盘与声音仍未在这个非交互验收中断言，保持明确未覆盖范围。

## D1 Web 云远控依赖清理（本轮；待 CI 验证）

- **方法表与 DTO**：移除 `web/src/lib/rpc/methods/agent.ts` 的 `remote` 导出、`method.ts` 的 `agent.remote.*` 方法与 `agent.remoteTasks`/`agent.remoteBatch` 能力常量、`protocol/agent.ts` 的 `RemoteTaskDto`/`RemoteTaskStatus`、`params.ts` 的远程参数/命令 DTO、`event.ts` 的 `AgentSnapshot.remoteTasks` 与 `remoteTasksChanged`，以及对应远程错误提示映射；Rust 后端远控定义保留。
- **页面与存储**：下载页移除远端任务投影、远端命令规划、远端设备筛选、远端目录/队列分组与远程派发；`NewDownloadDialog` 的「下载到」仅保留已配对 link 设备，旧云目标/解除配对值显示提示并禁止静默回落到本机。`DevicesCard` 不再调用 `agent.remote.reconnect`；普通设备列表、配对、批准、撤销、授权设备、普通队列与任务详情保留。
- **兼容测试**：`apply.test.ts` 新增旧快照含 `remoteTasks`、缺省该字段、旧 `remoteTasksChanged` 事件的正常加载/忽略测试；`target.test.ts` 覆盖 link 目标及旧云目标不解析；`batchPlan.test.ts` 覆盖本地任务规划。`assistant_browser_check.mjs` 增加 `agent.remote.*` RPC 独立计数/对照、远程 HTTP 路径零调用、legacy 快照含旧 `remoteTasks`/clean 缺省字段、legacy 宿主能力存在/clean 缺失时均零调用断言，并保留 clean/legacy 真实点击、登录、分页、一次 createMany 与弹窗关闭。
- **合同**：`verify_contracts.py` 仅对 Web 方法表拒绝 `agent.remote.*` 回归，不要求 Rust 后端旧远控定义提前全删；Rust `removable_prefixes` 过渡条件保留。
- **验证状态**：本机未运行构建、测试、格式化或容器；D1 修改的 GitHub Actions 结果**待 CI 验证**。

## D2 GPUI 云远控入口清理（本轮；待 CI 验证）

- **新建下载与设备选择**：`crates/downloads/src/pages/new_download.rs` 的 `new_download_targets` 改为 `paired_devices`，仅列出未撤销的已配对 LAN 设备；云账号设备不再出现在下载目标中。旧云目标 / 失效非本机选择设置 `target_unavailable`，显示不可用提示并禁止提交，不静默改投本机。`crates/app/src/windows/new_download.rs` 移除云设备名册/连接订阅，保留离线下载登录态。
- **GPUI 命令与任务行**：`crates/downloads/src/controller.rs` 移除远端任务字段与投影；`RemoteTasksChanged` 只清理旧行不重放；`crates/app/src/downloads_port.rs` 删除 `agent.remote.dispatch/command/commandMany` 调用与结果转换；`crates/downloads/src/submission.rs` 的旧云目标不再产生命令、不写云目标偏好、不落本地任务；`crates/downloads/src/components/task_table.rs` 远端行不生成菜单/命令、任务操作仅本地；`crates/downloads/src/batch.rs` 移除远程批量合并。
- **设备与账号**：`crates/downloads/src/model/devices.rs` 新增 `paired_devices`；下载侧栏、设备选择校验与任务代理上下文改用 LAN 配对设备；`crates/account/src/view.rs::refresh_devices` 不再发送 `AGENT_REMOTE_RECONNECT`，仍刷新 `agent.device.list`。
- **保留的 D3/D4 引用**：协议/后端 `RemoteTaskDto`、`RemoteTaskStatus`、`RemoteTasksChanged`、`agent.remote.*` 定义与 `native/agent/src/remote.rs`、`crates/downloads/src/model/mod.rs::DownloadTaskView::remote`/`remote_can`、`model/dispatch.rs::remote_action_applies`、`Store::remote`/`replace_remote` 与远端 UI 防御分支暂保留，供 D3/D4 同批清理；不得把这些旧行变成 LAN 或本机命令。
- **Windows GPUI 测试**：新增 `legacy_cloud_target_is_unavailable_and_never_falls_back_to_local`、`paired_targets_exclude_revoked_and_never_include_cloud_devices`、`legacy_remote_rows_never_generate_local_or_remote_commands`、`legacy_remote_tasks_event_is_ignored_without_surfacing_rows`、`legacy_cloud_target_never_dispatches_or_creates_local_tasks`；在 `gpui-check` 使用 `x86_64-pc-windows-msvc`、`fluxdown_ui_downloads --lib`、完整测试路径与 `--exact` 逐项校验，保留原助手/布局/`store::tests::local_settings_writes_do_not_route_through_cloud_sync` 入口与 Perl 环境。
- **验证状态**：提交 `7eeb9314993f5a4a74d4277df0994b2fbe8ad801` 的 Local Check #203 成功（包含 Windows `gpui-check` 新精确测试、rustfmt、Rust/Web 共用检查）；本机未运行构建、测试、格式化或容器；同 SHA 的 Local Build 尚未见结果，仍**待 CI 验证**。
- **CI 修复**：`5ebd99508` 的编译检查报 `submission.rs` 中 `commands` 先移动后借用；已先记录 `has_commands`，并同步修复 rustfmt 报出的 5 处换行/尾空行差异，修复提交待同 SHA CI 验证。
- **CI 修复**：`fb3d6d2c4` 的 Windows GPUI 编译检查报 `commands` 缺少显式类型；已标注 `Vec<DownloadsCommand>`，修复提交待同 SHA CI 验证。

## D3 云任务远控生产路径拆除（本轮；待 CI 验证）

- **Agent 装配**：`native/agent/src/runtime.rs` 的 `CloudServices`/`start_cloud_services` 移除 `RemoteTaskService` 构造与任务 spawn，主入口与 `embedded.rs` 解构/任务表同步；`GatewayService::new` 移除 remote 构造参数；`lib.rs` 移除 `remote` 模块声明；删除 `native/agent/src/remote.rs`、`remote/batch.rs`、`remote/projection.rs`。
- **Gateway 与能力**：移除 `gateway.rs` 的 remote 字段、构造参数、`agent.remote.*` 分发、`agent.remoteTasks`/`agent.remoteBatch` 能力、`lane_for` 特判与 `device_disconnect` 的自动重连触发；保留 `agent.link.*`、`agent.device.*`、账户 API 与本地快照。
- **云 API/传输**：`cloud/api.rs` 移除 `/api/v1/tasks/remote`、`dispatch`、`{id}/command`、`commands`、`{id}/status`、`progress`、`presence`、`events`、`ws` 对应方法；`cloud/client.rs` 移除仅云远控使用的 WebSocket 握手/回退常量与 `send_socket_once`/`authenticated_socket_epoch` 及 socket 测试，保留共用 SSE 流（AI 使用）；`cloud/mod.rs` 移除 `CloudSocket` 导出；`cloud/client.rs` 不再发布 `RemoteTasksChanged`。
- **协议/合同**：`native/protocol/src/method.rs` 移除 5 个 `AGENT_REMOTE_*` 常量、`ALL_METHODS` 条目与 `CAPABILITY_AGENT_REMOTE_TASKS`/`CAPABILITY_AGENT_REMOTE_BATCH`；`method_literals.rs` 更新能力字面量断言；`rpc_surface_contract.json` 将 `agent.remote.` 从 `removable_prefixes` 移至 `forbidden_prefixes`；`verify_contracts.py` 自检新增远程前缀拒绝正反例。
- **防回归与迁移**：`outbound_baseline.json` 将 `remote.rs`/`remote/batch.rs`/`remote/projection.rs` 迁入 `removed`，移除 remote anchor；将 `notify_feed`、`with_notify_feed`、`NotifyFeed`、`notify.delivery` 迁移到 `native/agent/src` 全目录 `.rs` 等强扫描；`verify_contracts.py` 支持目录扫描并新增目录扫描自检，缺失文件不再被跳过。
- **保留的 D4 残留**：协议 DTO `RemoteTaskDto`/`RemoteTaskStatus`/`RemoteDispatchParams`/`RemoteCommand*`、`RemoteTasksChanged`、`AgentSnapshot.remote_tasks`、`AgentState.remote_tasks`/`remote_bindings`、GPUI `DownloadTaskView::remote`/`remote_can`、`Store::remote`/`replace_remote` 与诊断计数暂保留（D2 已使其无生产入口）；后续 D4 同批清理，不得重新接入。
- **验证状态**：本机未运行构建、测试、格式化或容器；D3 修改的 GitHub Actions 结果**待 CI 验证**。
- **CI 修复**：`c81475d21` 的 `cargo fmt --all --check` 报出 `cloud/client.rs` 尾空行、`cloud/mod.rs` 导出行顺序、`embedded.rs`/`runtime.rs` `CloudServices` 解构换行及 `gateway.rs` mock JSON 行宽差异；已按 rustfmt 形态修正，修复提交待同 SHA CI 验证。
- **CI 修复**：`83bc3a4b9` 的 `fluxdown_agent` 测试中 `lan_refresh_and_local_snapshot_remain_available_after_remote_removal` 因测试网关未启动 Link 服务返回 `linkUnavailable`；已在该测试先调用 `start_host_link` 再请求 `agent.link.refresh`，修复提交待同 SHA CI 验证。

## D4 云任务远控残留清理（本轮；待 CI 验证）

- **协议/事件**：删除 `RemoteTaskDto`、`RemoteTaskStatus`、`RemoteDispatchParams/Result`、`RemoteCommandAction/Params/Failure/ManyParams/ManyResult`、`REMOTE_COMMAND_MANY_MAX`；`AgentSnapshot.remote_tasks` 与 `AgentEvent::RemoteTasksChanged` 删除，`coalesce`、快照 paged header、会话清理与 protocol 重导出同步；新增无字段/含 `remoteTasks` 历史字段的快照可读测试。
- **Agent 旧状态**：`AgentState` 与 `AccountRuntimeData` 删除 `remote_tasks`/`remote_bindings`，保留 `offline_bindings`、`offline_bindings` 账号隔离与保存失败不破坏原状态；新增历史状态含 `remoteTasks`/`remoteBindings` 仍可读、序列化不回写、重复读无副作用测试；`cloud/client.rs` 旧会话测试改用离线绑定。
- **GPUI 旧消费点**：删除下载模型/Store/controller/task table 的 `Remote` 行键、来源、`remote_status`/`to_device`、`DownloadTaskView::remote`/`remote_can`、`replace_remote`/`Store::remote`、旧 `RemoteTasksChanged` 分支及旧远控行测试；保留配对 LAN 目标、`paired_devices`、本地任务与旧云目标不回落行为。
- **验收/R1**：真实 `/rpc` 拒绝测试保留全部 27 个旧 cloudNotify/sync 用例并扩展 5 个 `agent.remote.*`，请求 ID 按实际列表长度递增，比较任务/队列/偏好/会话/序列/LAN 绑定/出站计数；observer 新增远控 REST 7 路径、SSE `/api/v1/tasks/events`、WS `/api/v1/tasks/ws` 计数与可命中反向探测，并在新配置/合成旧账号/重启/关闭断言为零；LAN 正例保留真实配对/授权/撤销/设备下发链路。
- **合同与工作流**：`outbound_baseline.json` 新增协议/状态/GPUI 远控残留 forbidden tokens；`test_evidence.json` 更新已删除 GPUI 远控测试并登记新协议/状态/observer 证据；Local Check GPUI 精确测试列表移除已删除的旧远控行/事件测试。
- **验证状态**：提交 `405f6ad0402132219f09cdfcd6a67c51bb1244a7` 的 Local Check #208 成功（覆盖 Rust 格式、合同/工作流、Rust 编译、protocol/API/Agent/Engine/Daemon/Web/Local stack/GPUI 测试）；本机未运行构建、测试、格式化或容器；同 SHA 的 Local Build 尚未见结果，仍**待 CI 验证**。
- **CI 修复**：`19894834e` 的 `cargo fmt --all --check` 报出 D4 修改中的 `selection_bar.rs`、`task_table_groups.rs`、`controller.rs`、`model/dispatch.rs`、`cloud/client.rs`、`gateway.rs`、`state.rs` 与 `native/mobile/src/sections.rs` 换行/尾空行差异；已按 rustfmt 形态修正，修复提交待同 SHA CI 验证。

## E1 GPUI 云离线客户端入口移除（本轮；待 CI 验证）

- **应用壳与依赖**：删除 `crates/offline/**` 与 `fluxdown_ui_offline` 依赖；移除 `crates/app/src/offline_visibility.rs`、`AgentOfflinePort`、`SessionConsumer for OfflineView`、`Desktop.main_offline`/`offline_supported`；活动栏 `ActivityEntry::Offline`/`OFFLINE_ROUTE`、命令面板条目、快捷键附属绑定、主窗口离线页路由与布局条目同步删除；旧 layout 中的 `offline` 条目测试确认被丢弃。
- **新建下载混合 UI**：`crates/downloads/src/pages/new_download.rs` 移除云离线模式、离线提交回调/草稿/链接校验、云端离线保存卡片与模式切换、`OfflineDraft`/`build_offline_items`/`OfflineItem`；保留本机目标与已配对 LAN 目标、`start_paused`、队列、分类和媒体解析；`crates/app/src/windows/new_download.rs` 移除离线提交/账号云离线缓存。
- **云入口与轮询**：取消 GPUI 对 `agent.offline.visibility` 的登录态后台轮询和旧账号离线可用性缓存；`local_stack_recovery` observer 新增 `/api/v1/offline/` 零请求计数与 `/api/v1/offline/visibility` 可命中反向探测，并在新配置/历史账号/重启/退出路径断言零请求。
- **本地正例**：`legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart` 保留真实 daemon 创建/重启恢复，并增加 `startPaused` 创建、暂停、恢复、落盘与重启后文件保留；Web 无离线下载页，不新增入口，clean/legacy 断言保持。
- **合同**：`verify_contracts.py` 新增 GPUI 云离线移除检查（缺失文件、依赖、代码标记）；`test_evidence.json` 新增 `cloud-offline-gui-removed` 并登记旧布局与 observer/local stack 证据。
- **锁文件**：已移除 `crates/app/Cargo.toml` 的依赖与 `crates/offline/**`；`Cargo.lock` 无差异，`Local Check #211` 的 `cargo metadata --locked --no-deps` 与编译通过，未触发锁文件维护。
- **验证状态**：提交 `1cc1cbfe550f7e61d46dc5d969ecc137b910543e` 的 Local Check #211 成功（覆盖静态/合同/格式、Rust 编译、协议/Agent/Engine/Daemon/Web/Local stack/GPUI）；本机未运行构建、测试、格式化或容器；同 SHA 的 Local Build 尚未见结果，仍**待 CI 验证**。
- **CI 修复**：`745b9750e` 的 `cargo fmt --all --check` 报出 `chrome_layout.rs`、`command_palette.rs`、`windows/new_download.rs`、`new_download/advanced.rs` 与 `pages/new_download.rs` 格式差异；`legacy_cloud_notify_state_downloads_after_save_dir_patch_and_restart` 因新增暂停/恢复任务请求了测试回环服务器不提供的 `/paused.bin` 而失败；已改为复用 `/local.bin`（文件名仍为 `paused.bin`）并按 rustfmt 修正，修复提交待同 SHA CI 验证。

## E2 Windows/Docker 云离线服务移除（本轮；待 CI 验证）

- **Agent 装配**：`runtime.rs` 删除 `OfflineService::new`、`offline_task` spawn/退出回收与 `with_offline`；`gateway.rs` 删除 offline 字段、构造装配、能力宣告、`agent.offline.*` 七个分发分支与 `lane_for` 特殊通道；删除 `native/agent/src/offline/**`（cloud/mod/renew/request/resolve/paths 与测试）。
- **云端请求与旧数据**：`cloud/api.rs` 删除 `offline_visibility` 与 `/api/v1/offline/*` 的 `offline_request`；`capture.rs` 删除云端离线接管/结算/请求合并；`AgentState`/`AccountRuntimeData` 删除 `offline_bindings`/`OfflineBinding`/账号暂存；旧状态含 `offlineBindings`/`accountUid`/`accountStash` 可读但被忽略；`cloud/client.rs` 删除离线错误映射与 visibility 测试。
- **协议/节点**：删除 `native/protocol/src/cloud_offline.rs`、DTO 重导出、七个 `AGENT_OFFLINE_*` 方法、`CAPABILITY_AGENT_OFFLINE`、离线 `ErrorReason` 与设置键 `ui.show_activity_offline`；`native/offline_worker/**` 云离线节点实现删除；`rpc_surface_contract.json` 将 `agent.offline.` 从 `removable_prefixes` 移至 `forbidden_prefixes`。
- **防回归/测试**：`gateway.rs` 有效凭据拒绝列表扩展 7 个 `agent.offline.*` 方法（含直接 `agent.offline.visibility` 路径），按实际列表长度生成请求 ID，继续比较队列/任务/偏好/会话/序列/LAN 绑定/出站；hello 能力断言不含 `agent.offline`；`state.rs` 旧字段忽略测试；`local_stack_recovery.rs` 合成旧账号加入旧 `offlineBindings`，observer 的 `/api/v1/offline/*` 计数在启动/重启/退出路径为零；真实本地创建/暂停/恢复/重启正例保留。
- **合同/文档**：`outbound_baseline.json` 迁入 offline 模块/协议/节点 removed 与 offline 代码标记；`verify_contracts.py` 新增 `check_cloud_offline_backend_removed`；`test_evidence.json` 新增 `cloud-offline-backend-removed`。
- **验证状态**：本机未运行构建、测试、格式化或容器；E2 修改的 GitHub Actions 结果**待 CI 验证**。
- **CI 修复**：`e2da6377a` 的 `cargo fmt --all --check` 报出 `capture.rs`、`cloud/api.rs`、`gateway.rs` 与 `protocol/src/method.rs` 换行/尾空行差异；已按 rustfmt 形态修正，修复提交待同 SHA CI 验证。

## E3 作用域阻断与旧云绑定本地迁移（本轮；待 CI 验证）

- **作用域断言**：`verify_contracts.py::check_product_build_scope` 检查 Cargo workspace 成员/default-members、Windows 便携构建脚本、Dockerfile 与 Docker 构建脚本，拒绝 `fluxdown_offline_worker`/`fluxdown_ui_offline` 及额外 CLI/移动端/NMH 进入工作区成员或产品构建；Windows 仅允许 desktop/agent/daemon 三个主 EXE；Docker 构建包仅允许 `fluxdown_agent`/`fluxdown_daemon`。
- **构建产物断言**：`build_windows_portable.py` 拒绝 Worker/额外 CLI/NMH 可执行文件进入 ZIP；`build_docker.py` 检查最终镜像 `/app` 不存在 `/app/fluxdown`、`/app/fluxdown-cli`、`/app/fluxdown-nmh`、`/app/fluxdown_offline_worker`。
- **本地迁移**：`AgentState` 读入历史 `offlineBindings`/`accountStash`/`accountUid`/`remoteTasks`/`remoteBindings` 时仅置内存迁移标记；`StateStore::migrate_legacy_cloud_bindings` 原子保存规范化状态，保存失败保留原文件并在下次启动重试；`runtime.rs` 与 `embedded.rs` 启动均执行；不调用远端、不重放、不删本地文件。
- **迁移测试**：`legacy_cloud_bindings_migrate_once_and_preserve_user_files` 覆盖无账号/旧配置/历史完成、暂停、失败与残缺绑定、重复两次重启/读取、用户文件保留；`legacy_cloud_migration_save_failure_keeps_original_file` 覆盖保存失败保留原状态；`local_stack_recovery` 合成旧账号与无账号场景断言迁移后不再含旧字段且 observer `/api/v1/offline/*` 零请求。
- **验证状态**：本机未运行构建、测试、格式化或容器；E3 修改的 GitHub Actions 结果**待 CI 验证**。
- **CI 修复**：E3 新增的构建脚本负向断言最初把 `fluxdown-offline-worker`/`fluxdown_offline_worker` 字面写入 Windows/Docker 脚本，触发了 `verify_contracts.py::check_product_build_scope` 的自身 token 检查；已改为后缀拒绝与最终镜像 `/app` 文件清单精确断言，不再在构建脚本中写入禁止名称。
- **CI 修复**：`fdf0e6e0b` 的合同检查把 Docker `EXPOSE 17800`/说明中的 `-p 17800` 误识别为 Cargo package；已将 package 扫描限定到含 `cargo ` 的构建行，修复提交待同 SHA CI 验证。

## E4 06-1 第④⑤组证据复核（本轮；仅缺当前 SHA Local Build）

- **当前提交**：`d24ef7c3676f896dee7135f69b0b6db1d046b702`；Local Check #216 六项 job 全部成功（Static、Rust compile、Rust tests、contract-tests、GPUI Windows、Web）。
- **第④组（云任务远控，D1–D4）**：`removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged` 以有效 `/rpc` 凭据覆盖 13 cloudNotify + 14 sync + 5 `agent.remote.*` + 7 `agent.offline.*`，错误密钥仍拒绝，前后任务/队列/偏好/会话/序列/LAN 绑定/出站计数不变；LAN 已批准控制与撤销测试、本地下载/暂停/恢复/重启、旧云状态迁移与 observer REST/SSE/WS 零请求证据均在 Local Check #216 或既有 D 组 CI 中通过。GPUI/Web 断言与合同见 D1–D4 记录。
- **第⑤组（云离线，E1–E3）**：GPUI `fluxdown_ui_offline` 页面/导航/快捷键/混合模式/visibility 轮询已移除；Agent `OfflineService`、`agent.offline.*`、离线 DTO/能力/错误原因与 `offline_worker` 已移除；旧 `offlineBindings`/`accountStash`/`accountUid` 原子本地迁移、保存失败保留原文件、重复启动幂等与用户文件保留由 `legacy_cloud_bindings_migrate_once_and_preserve_user_files` 等覆盖；Windows/Docker 作用域断言拒绝 Worker、额外 CLI、移动端、扩展、NMH。上述通过 Local Check #216。
- **正向保留证据**：Local stack 真实本地创建/暂停/恢复/重启与断网恢复、LAN 配对/批准/撤销、Web clean/legacy 真实点击/登录/分页/创建任务、设置持久化、自建 Webhook、媒体工具和本地通知断言继续由既有 Local Check 步骤执行；不把历史测试通过当作当前 SHA 新结果。
- **缺失的构建证据**：Local Build #26 仅 Windows 与 Docker arm64 成功，amd64 失败，三工件 acceptance 未完成；最近成功 Local Build #25 属历史提交 `a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb`，不套用。需在修复提交上重新手动触发 `Local Build`（`full`），核对同一提交产出的三工件：`local-build-full-windows-x64-portable`、`local-build-full-docker-amd64`、`local-build-full-docker-arm64`；Windows ZIP 路径/PE/媒体 SHA、Docker Debian 13 双架构/Web/无凭证拒绝/真实认证/挂载持久化/`image.tar` 摘要/媒体检测及最终 acceptance 全部通过后再补构建证据。
- **Local Build #26 失败修复**：提交 `c26c1c5f2` 的 amd64 Docker 构建在 `cargo build --release --locked` 时失败：`failed to clone into /usr/local/cargo/git/db/rqbit-... / revision 7910c145... not found / git fetch failed for https://github.com/zerx-lab/rqbit`。该提交在 Windows 与 Docker arm64 均构建成功，确认不是源码编译错误；Cargo 1.101 起默认使用系统 git CLI 的锁定 rev 抓取在新鲜 Docker 缓存下不稳定。`.cargo/config.toml` 固定 `[net] git-fetch-with-cli = false`（回到此前成功的内置 git 抓取），`check_build_scripts.py` 仅允许该项；修复提交待 CI，Local Build 需重跑。
- **转入后续复核**：未清理的账号、设备云 API、云配置/主题/套餐/推荐、插件宿主、更新、资源与品牌问题继续归 G12/G13/G14 后续复核；E4 当时未启动 06-2（历史；本轮已授权 06-2 A1），G12/G13/G14 未关闭，未批量标记历史条目完成。

## 06-2 A1 Web 云账号入口移除（本轮；待 CI 验证）

- **入口与页面**：删除 `web/src/shell/{AccountMenu,AccountAvatar,accountAvatarState}.tsx|ts` 与活动栏 `account` 入口；`activity.ts`、`chromeCatalog.ts`、`useVisibleActivityEntries.ts`、`BottomTabBar.tsx`、`ActivityItem.tsx`、`ChromeItem.tsx` 移除账户头像/菜单与旧 `account` 布局项；旧布局里的 `account` 被丢弃，`/settings/account` 保留为本地已配对设备页（分类标题改用 `linkedDevicesTitle`）。
- **混合页面拆分**：`AccountSettings.tsx` 只保留 `PairedDevicesCard`（LAN 已配对设备）；`PairedDevicesCard.tsx` 移除 `cloudDevices` 同账号标签依赖；`AddDeviceDialog.tsx` 移除账号方式页签/邮箱登录态，只保留局域网直连配对；`AccountGuards.tsx` 移除云账号 `sessionRevoked` 提示，保留入站配对确认与 BT 重复提示。
- **独占云账号 UI/类型/包装器**：删除 `AuthDialogs`、`ProfileCard`、`SecurityCard`、`DevicesCard`、`PlanDialog`、`PlanBadge`、`CloudFeaturesCard`、`AvatarCropDialog`、`PasswordDialogs`、头像/密码/套餐/设备/资料编辑/验证码/会话提示等独占模块及测试；`web/src/lib/rpc/methods/agent.ts` 移除 `session/auth/profile/device/plan/order/referral` 包装器；`method.ts` 移除对应方法、`CAPABILITY_AGENT_AUTH/BILLING/REFERRALS` 与云端点常量；`params.ts`/`protocol/agent.ts` 清除无引用的云账号 DTO；`apply.ts`/事件类型保留仍用于快照镜像的字段，但 Web UI 不再读取 `snapshot.session`/`cloudDevices`/`cloudConnection`。
- **插件/本地功能保留**：插件页保留 `pluginFavorite`/`privatePlugin` 依赖，移除 `LoginDialog` 与云账号登录按钮，收藏登录态改由插件 RPC 返回；BT guard 不再读取云账号 session；保留 `gateway`、`preferences`、`link`、`media`、本地设置、下载和 `lib/access` 本地登录。
- **浏览器与合同断言**：`scripts/local/web/assistant_browser_check.mjs` 增加移除账号 RPC 计数器与对照、clean/legacy 旧账号快照字段（旧 `session`/`cloudDevices`/`cloudConnection`）、旧账号不显示/不误判为本地登录、无效本地访问密钥拒绝后正常登录、`/settings/account` 本地配对页真实渲染、`removed_account_rpc == 0`；`chromeCatalog.test.ts` 断言旧 `account` 布局项被丢弃且本地入口保留；`verify_contracts.py` 新增 Web 方法表移除账号前缀与 `check_web_cloud_account_removed` 静态防回归。
- **上一轮证据**：`2faf505252039583bfcefe86d56789ea77eb622e` 的独立 Local Check #218 被并发取消（不作为成功）；Local Build #27 的 Reuse Local Check 六项、三个保留目标和 Final acceptance 成功，运行链接 https://github.com/Gated0/FluxDown-Local/actions/runs/53103789559 ；Local Build #26 为历史失败。A1 新代码仍**待 CI**。

## 06-2 A2 Windows GPUI 云账号入口移除（本轮；待 CI 验证）

- **账号入口/导航**：删除 `crates/account/src/rail.rs`（`AccountRailButton`）与 `crates/app/src/activity.rs` 的 `ActivityEntry::Account`；主窗口不再注册账户头像按钮，命令面板移除 `cmd.open_account`，chrome 布局目录移除 `account`，旧布局里的 `account` 被丢弃。设置窗口 `account` 槽位改名为本地「配对设备」页（`linkedDevicesTitle`/`linkedDevicesDesc`，`FluxIcon::Link`），`/settings/account` 语义保留给本地配对设备；`crates/settings` 的 `SectionContext.open_account` 与跳转已移除。
- **页面与弹窗**：删除 `crates/account` 的登录/注册/验证码/资料/安全/云功能/服务器地址页与头像、密码、邮箱、套餐购买、云设备管理对话框及 `avatar*`、`billing`、`device_list`（云设备部分）、`profile_edit`、`rpc`、`assets` 等独占实现；`AccountHost` 只保留配对事件、已配对设备确认与快照状态；`AccountController` 只保留 `linked_devices`/`link_discovered`/`link_pairing_requests`/LAN 标志；`AccountView` 只渲染 `PairedDevicesCard` 等价的本地配对设备列表与刷新。`add_device` 对话框移除账号页签、邮箱登录态与登录按钮，仅保留直连配对（发现、配对码、SAS、批准/拒绝、本机码、LAN 设置入口）；`device` 对话框仅保留已配对设备重命名与解除配对。
- **本地能力保留**：`agent.link.*` 配对/发现/批准/重命名/撤销/控制凭据路径未改；本地 gateway、访问密钥、偏好、下载/队列/任务、本地主题、本地通知与 Webhook 保持；`crates/extensions` 的私有插件登录按钮与 `ExtensionsEvent::OpenAccount` 已移除（插件主体后续处理）。
- **测试**：`crates/account/src/controller.rs` 新增/迁移配对请求一次通知、设备/发现事件、LAN 事件与非配对事件不刷新测试；`device_list.rs` 保留名称校验/平台文案；`errors.rs` 保留配对错误上下文；`link.rs` 原有配对输入/流程正例保留；`crates/app/src/chrome_layout.rs` 新增旧 `account` 布局项丢弃测试；`crates/app/src/activity.rs` 新增活动入口/开关不含云账号且本地入口保留测试；`verify_contracts.py` 新增 `check_gpui_cloud_account_removed` 静态防回归。
- **未验证/后续**：本机未运行编译、测试或格式化；GPUI 图形点击/真实 Windows 交互未在本机验证（以 GitHub Actions 的 `gpui-check` 编译与现有测试为准）；云账号协议/agent 后端与插件宿主仍按 G12/G13/G14 后续复核，未批量关闭。
- **验证状态**：`773867d3bc19961324f2e108d88cb269878e6a16` 的 Local Check #224 成功：`static`（含 `cargo fmt --all --check` 与合同静态检查）、`rust-core`、`rust-tests`、`contract-tests`、`gpui-check`（Windows 编译组合 + `GPUI pairing and local entry regressions`）、`web` 全部通过。当前 SHA 未运行 Local Build，三工件构建证据仍待后续触发。

## 06-2 B1 拆除云设备 API、保留 LAN 控制（本轮；待 CI 验证）

- **协议**：删除 `AGENT_DEVICE_LIST`、`AGENT_DEVICE_RENAME`、`AGENT_DEVICE_DELETE`、`AGENT_DEVICE_DISCONNECT` 与 `ALL_METHODS` 注册；删除 `AgentEvent::CloudDevicesChanged`、`AgentSnapshot.cloud_devices`、`apply_agent_event` 与 `coalesce` 对应分支；`CloudDevice` 收敛为登录会话最小 `SessionDeviceDto`（`id`/`deviceId`/`name`），保留 `PathStyle` 与 `CAPABILITY_AGENT_DEVICE_LINK`。
- **agent**：删除 `gateway.rs` 四个 `device_*` 分发与处理函数、`cloud_devices_from_value`、`lane_for` 的 `agent.device.` 通道前缀；删除 `cloud/api.rs` 的 `devices`/`rename_device`/`delete_device`/`disconnect_device` 与 `cloud/client.rs` 的 `CloudDevicesChanged` 发布；`link/service.rs` 的 identity 事件只保留 `SessionChanged`。`agent.link.*` 配对/发现/批准/重命名/撤销/控制凭据路径、错误凭据拒绝与已批准 LAN 设备会话保留。
- **客户端/存储**：`crates/settings/src/store.rs` 移除 `cloud_devices` 字段与事件；`crates/downloads` 移除云设备名册、`other_devices`/`local_device_id` 与 `CloudDevicesChanged` 过滤，保留 `paired_devices`、旧 `cloud:` 目标不可用语义与 LAN 目标；Web 移除 `CloudDevice`、`cloudDevices` 快照字段、`cloudDevicesChanged` 事件与 apply 分支；`assistant_browser_check.mjs` 移除旧快照的 `cloudDevices` 字段。
- **合同与测试**：`rpc_surface_contract.json` 将 `agent.device.` 移入 `forbidden_prefixes`；`outbound_baseline.json` 增加云设备 API 与事件/字段的防回归 token；`verify_contracts.py` 新增 `check_cloud_device_api_removed` 与 `restored_device` 自检；`gateway.rs` 新增真实 `/rpc` 负向测试 `removed_cloud_device_rpcs_over_authenticated_rpc_leave_state_unchanged`（有效凭据、错误凭据拒绝、LAN `Device` 会话 ping 成功、任务/队列/快照/出站零副作用），并加入 Local Check 的 `Cloud notify and sync removal regressions` 循环；`test_evidence.json` 新增 `cloud-device-api-removed`。
- **保留与未验证**：`native/mobile` 上游源码仍保留旧 `CloudDevice`/`CloudDevicesChanged` 引用，按本轮约束不构建、不专项测试；G12/G13/G14 未关闭；本机未运行编译/测试/格式化，B1 新代码待 CI。

## 06-2 B2 移除套餐、订单和推荐（本轮；待 CI 验证）

- **协议**：删除 `AGENT_PLAN_LIST`、`AGENT_ORDER_CREATE`、`AGENT_ORDER_GET`、`AGENT_ORDER_LIST`、`AGENT_REFERRAL_SUMMARY`、`AGENT_REFERRAL_LIST_CODES`、`AGENT_REFERRAL_CREATE_CODE`、`AGENT_REFERRAL_DELETE_CODE`、`AGENT_REFERRAL_LIST_RECORDS`、`AGENT_REFERRAL_VALIDATE` 与 `ALL_METHODS` 注册；删除 `CAPABILITY_AGENT_BILLING`/`CAPABILITY_AGENT_REFERRALS`；删除 `CloudOrder`、`CloudReferral*` DTO、`default_order_status` 与支付/套餐/推荐 `ErrorReason` 变体；保留 `CloudPlan`/`CloudPlanCampaign`/`CloudSubscription`（登录会话元数据）与本地下载计划/调度器。
- **agent**：删除 `gateway.rs` 十个云套餐/订单/推荐分发与 `order_get`/`referral_*` 处理函数、`pagination`、`lane_for` 的 `agent.plan.`/`agent.order.`/`agent.referral.` 通道前缀及 hello 的 BILLING/REFERRALS 能力；删除 `cloud/api.rs` 的 `plans`/`create_order`/`order`/`orders`/`referral`/`referral_codes`/`delete_referral_code`/`referral_records`/`validate_referral` 与 `cloud/client.rs` 的支付/套餐/推荐错误映射。
- **Web/测试**：Web `error.ts` 与 `account/errorText.ts` 移除支付/套餐/推荐 reason；`assistant_browser_check.mjs` 的 clean/legacy 流程保留；`local_stack_recovery.rs` 的 legacy 控制改用保留的 `agent.pluginFavorite.list` 公共计数端点，观察器新增 `plugin_favorites` 计数并继续断言旧 `/api/v1/plans/catalog` 命中为 0。
- **合同与测试**：`rpc_surface_contract.json` 将 `agent.plan.`/`agent.order.`/`agent.referral.` 移入 `forbidden_prefixes`；`outbound_baseline.json` 增加套餐/订单/推荐 API、能力、错误与 DTO 防回归 token；`verify_contracts.py` 新增 `check_cloud_billing_removed` 与 10 个旧 wire 名 self-test 反例；`gateway.rs` 新增真实 `/rpc` 负向测试 `removed_cloud_billing_rpcs_over_authenticated_rpc_leave_state_unchanged`（有效/无效凭据、10 个旧 wire 名、零出站、零任务/队列/快照变化），并加入 Local Check 的 `Cloud notify and sync removal regressions` 循环；`cloud/client.rs` 新增 `removed_billing_error_codes_are_not_mapped`；`test_evidence.json` 新增 `cloud-billing-api-removed`。
- **保留与未验证**：本地下载、计划任务、队列、LAN 配对/批准/撤销与普通 Web clean/legacy 场景未改；`assets/i18n` 中旧套餐/推荐文案暂留待后续文案清理；G12/G13/G14 未关闭；本机未运行编译/测试/格式化，B2 新代码待 CI。

## 06-2 B3 移除云资料编辑和头像请求（本轮；待 CI 验证）

- **协议**：删除 `AGENT_PROFILE_SEND_EMAIL_CODE`、`AGENT_PROFILE_SEND_NEW_EMAIL_CODE`、`AGENT_PROFILE_CHANGE_EMAIL`、`AGENT_PROFILE_RANDOM_ORIGIN_ID`、`AGENT_PROFILE_CHECK_ORIGIN_ID`、`AGENT_PROFILE_CHANGE_ORIGIN_ID`、`AGENT_PROFILE_CHANGE_NICKNAME`、`AGENT_PROFILE_SET_AVATAR`、`AGENT_PROFILE_CLEAR_AVATAR`、`AGENT_PROFILE_SEND_PASSWORD_CODE`、`AGENT_PROFILE_CHANGE_PASSWORD`、`AGENT_PROFILE_SEND_DELETE_CODE`、`AGENT_PROFILE_DELETE_ACCOUNT` 与 `ALL_METHODS` 注册；删除 `CloudProfile`、`ProfileAvatarSetParams`、`AvatarCrop`、`AVATAR_SOURCE_MAX_BYTES`、`CloudUser.avatar_url` 及 Origin ID/存储错误变体；保留登录会话的 `CloudUser`/`AgentSessionDto`/`CloudPlan`/`CloudSubscription`。
- **agent**：删除 `gateway.rs` 资料分发、`delete_account`、`profile_request`、`set_avatar`、`clear_avatar`、`lane_for` 的 `agent.profile.` 前缀与对应 epoch 测试；删除 `cloud/api.rs` 的 `profile`/`profile_call`/`upload_avatar`/`persist_profile`/`refresh_profile`/`profile_refreshes`、`cloud/client.rs` 的 `profile_refreshes`/`persist_profile`、`cloud/models.rs` 的头像解析与 `cloud/avatar.rs` 整个模块；`AuthResponse::session()` 不再解析头像 URL；保留 `persist_refreshed` 的令牌轮换 `SessionChanged` 投影。
- **客户端与测试**：Web 移除 `CloudUser.avatarUrl`、Origin ID/存储错误类型与映射；`assistant_browser_check.mjs` 给 legacy 合成资料加旧 `avatarUrl`，断言 `/api/v1/avatars/` 请求为 0 并保留 clean/legacy 全流程；`local_stack_recovery.rs` 给 legacy 账号资料加旧 `avatarUrl`，观察器新增 avatar 计数并断言 0；`protocol` 新增 `legacy_avatar_field_is_ignored`；`gateway.rs` 新增 `removed_cloud_profile_rpcs_over_authenticated_rpc_leave_state_unchanged` 覆盖 13 个旧 wire 名、有效/无效凭据、零出站与任务/队列/快照不变。
- **合同与 CI**：`rpc_surface_contract.json` 将 `agent.profile.` 移入 `forbidden_prefixes`；`outbound_baseline.json` 增加资料/头像 API、错误与 DTO 防回归 token；`verify_contracts.py` 新增 `check_cloud_profile_api_removed` 与 `restored_profile` 自检；`test_evidence.json` 新增 `cloud-profile-api-removed`；Local Check 的 `Cloud notify and sync removal regressions` 循环加入新网关测试。
- **保留与未验证**：Docker 本地登录密码、访问密钥、Web 会话、本地用户名、配对记录、设置和队列未改；旧 `avatarUrl` 只作为未知字段被忽略；`assets/i18n` 旧资料/头像文案暂留；G12/G13/G14 未关闭；本机未运行编译/测试/格式化，B3 新代码待 CI。

## 06-2 C1 解除云配置、更新会员凭据和其他非认证依赖（本轮；已通过 Local Check #235）

- **云地址/配置**：删除 `AGENT_CLOUD_ENDPOINT_GET/SET`、`CloudEndpointDto`、`CloudEndpointSetParams`、`CloudClient::restore_endpoint_override`/`endpoint`/`set_endpoint`、`ENDPOINT_EDITABLE`、`AgentState.cloud_base_url_override`、`CloudCredentials.issuer` 及 `issued_elsewhere` 调试分支；旧 `cloudBaseUrlOverride`/`issuer` 状态只作为未知旧字段被本地忽略，不读写、不发起 URL 请求。
- **CloudApi/非认证消费者**：删除 `native/agent/src/cloud/api.rs`（含插件收藏、AI 调用、会员令牌、云端点与资料/会话包装器）；`GatewayService` 移除 `cloud` 字段/参数及 `cloud_value`/`cloud_error_data`；`runtime.rs`/`embedded.rs` 只装配认证服务，`nmh.rs` 移除未使用的 `with_cloud`。
- **更新**：删除 `update/member.rs`、`MemberCredentials`/`MemberTokenSource`、更新包 `Authorization` 注入与 `downloadUnlimited` 依赖；更新检查/下载仍走官方站点与本地统一出口，但不再附带云账号会员令牌；`embedded.rs` 移除 `member_tokens`。
- **传输观察注入**：负向 `/rpc` 测试不再用生产云端点覆盖；`CloudClient` 增加仅 `cfg(test)` 的 `set_test_base_url`，`CloudAuthService` 暴露测试注入，四个已移除 RPC 测试先用 `auth.login` 对观察器做正向计数对照，再断言零出站、零任务/队列/快照变化。
- **合同与测试**：`rpc_surface_contract.json` 将 `agent.cloud.` 移入 `forbidden_prefixes`；`outbound_baseline.json` 将 `cloud/api.rs`、`update/member.rs` 列为已移除并新增地址/会员/CloudApi 防回归 token；`verify_contracts.py` 新增 `check_cloud_runtime_dependencies_removed` 与 `restored_cloud_endpoint` self-test；`test_evidence.json` 新增 `cloud-runtime-dependencies-removed`；Local Check 循环已含四个已移除云 RPC 测试，更新测试 `tampered_plugin_route_falls_back_to_the_official_package` 断言更新请求无 `Authorization`。
- **剩余非认证/认证调用**：`CloudClient`/`CloudAuthService` 仍由 `runtime.rs::start_cloud_services` 构造并注入 `GatewayService.auth`（当前字段无实际调用），`fluxcloud_base_url()` 固定本地地址仅服务旧云认证；旧 `AGENT_AUTH_*` 常量与认证结构留待 C2 清理；更新仍按官方站点检查版本（非云账号依赖）。G12/G13/G14 未关闭；本机未运行编译/测试/格式化，C1 新代码待 CI。
- **验证状态**：`e3fd951b39792d9c47d64705563430ba9f87ba68` 的 Local Check #235 成功：`static`（含 `cargo fmt --all --check`、合同静态检查与 `check_cloud_runtime_dependencies_removed`）、`rust-core`、`rust-tests`、`contract-tests`、`gpui-check`、`web` 全部通过；当前 SHA 未运行 Local Build。

## 06-2 C2 拆除 FluxCloud 登录、注册和令牌刷新（已通过 Local Check #237）

- **云认证移除**：删除 `native/agent/src/cloud/{mod,auth,client,models}.rs`、`CloudAuthService`、`CloudClient`、`CloudError`、`CloudCredentials`、`fluxcloud_base_url`/`CloudServices`/`start_cloud_services`；`runtime.rs`、`embedded.rs` 不再构造或注入云认证；`finalize_device_identity` 不再校验/恢复旧云凭据；`diagnostics.rs` 移除 `signedIn`。
- **协议与事件**：删除 `AGENT_AUTH_REGISTER/REGISTER_VERIFY/LOGIN/LOGIN_VERIFY/SEND_CODE/VERIFY_CODE/LOGOUT/REFRESH_PROFILE/SEND_PASSWORD_RESET_CODE/RESET_PASSWORD`、`AGENT_SESSION_GET`、`CAPABILITY_AGENT_AUTH`；删除 `AgentSessionDto`、`AgentLoginResult`、`AuthVerificationDto`、`CloudUser`/`CloudPlan`/`CloudSubscription`/`CloudConnection*`/`SessionDeviceDto`/`Entitlements`、`AgentSnapshot.session`/`cloud_connection`、`SessionChanged`/`SessionRevoked`/`CloudConnectionChanged` 及 15 个云认证专属 `ErrorReason`；保留 `AgentPreferencesDto`、`GatewayStatusDto`、LAN/设备/本地错误原因。
- **共享状态与 UI**：`state.rs` 删除 `credentials`/`session` 字段，并把旧键加入迁移清理（旧账号 JSON 离线兼容、不重放）；`crates/settings` 移除会话投影与 `SessionChanged` 分支；`crates/extensions`/`crates/downloads` 移除会话事件依赖；Web 删除云账号类型、事件与 `apply` 分支，`errorText` 移除云登录/验证码映射；GPUI 云上报保持不可开启（无云账号登录）。
- **测试与合同**：新增 `gateway.rs::removed_cloud_auth_rpcs_over_authenticated_rpc_leave_state_unchanged`（真实 `/rpc`、错误/正确访问密钥、观察器正向计数、零出站、任务/队列/快照不变）；`event.rs::legacy_cloud_session_snapshot_fields_are_ignored`；`local_stack_recovery` 旧账号夹具断言快照无 `session`/`cloudConnection` 且持久化状态已清除 `credentials`/`session`，旧头像仍零请求；`rpc_surface_contract.json` 将 `agent.auth.`/`agent.session.` 移入禁止前缀；`outbound_baseline.json` 将云认证文件列为已移除并新增防回归 token；`verify_contracts.py` 新增 `check_cloud_auth_removed` 与 auth/session self-test；`test_evidence.json` 新增 `cloud-auth-removed` 并清理已删除测试引用。
- **保留与未验证**：本地 `session_auth`、`AuthThrottle`、`RpcCredential`、`gateway_user_token`、本地 setup/login、LAN 配对/批准/撤销与 `/rpc` 鉴权、任务分页和真实下载正向路径保留；BT 防吸血云上报 UI 因无云账号保持关闭，后续云功能清理再处理；G12/G13/G14 未关闭；本机未运行编译/测试/格式化，C2 新代码待 CI。

## 06-2 C3 清理云客户端装配和旧状态（已通过 Local Check #238）

- **装配核对**：`native/agent/src/cloud/**`、`CloudClient`/`CloudApi`/`CloudAuthService`、`CloudServices`/`start_cloud_services`/`fluxcloud_base_url` 已随 C1/C2 从 `runtime.rs`、`embedded.rs`、`gateway.rs`、`lib.rs` 与构建 feature 中清除；本轮核对无生产构造、后台任务、事件、快照或测试工厂残留。
- **云命名残留**：`gateway.rs` 将 `Lane::Cloud` 改为 `Lane::Plugin`、`CLOUD_PREFIXES` 改为 `PLUGIN_PREFIXES`、`RequestLanes.cloud` 改为 `plugin`，仅服务仍保留的插件收藏/私有插件通道；`embedded.rs` 错误说明与 `native/agent/Cargo.toml` 头像/FluxCloud TLS 注释同步改为当前用途。保留的 `session_auth`、`AuthThrottle`、`RpcCredential`、`gateway_user_token`、本地登录/LAN 与 `/rpc` 鉴权未改。
- **旧状态兼容**：`LEGACY_CLOUD_BINDING_KEYS` 覆盖旧 `credentials`/`session`/`cloudBaseUrlOverride`/云同步/远控/离线绑定字段；启动时沿用原子保存清理，保存失败保留原文件并下次重试；`cloudBaseUrlOverride` 与旧 `issuer` 不再读写或联网。新增 `empty_state_does_not_trigger_legacy_cleanup_or_create_file`，并扩充 `legacy_remote_and_offline_state_fields_are_ignored`、`legacy_cloud_bindings_migrate_once_and_preserve_user_files`、`legacy_cloud_migration_save_failure_keeps_original_file` 覆盖空配置、合成旧账号/endpoint、失败保留与第二次启动幂等；`local_stack_recovery` 继续覆盖真实旧账号启动零云请求、旧头像零请求与重启。
- **静态规则**：`verify_contracts.py` 新增 `check_cloud_runtime_assembly_and_state_cleaned`，检查 `Lane::Cloud`/`CLOUD_PREFIXES`/`RequestLanes.cloud`/`CloudServices`/`start_cloud_services`/`fluxcloud_base_url` 不回归，并保留 `Lane::Plugin`、`PLUGIN_PREFIXES`、`migrate_legacy_cloud_bindings` 与 `LEGACY_CLOUD_BINDING_KEYS`；旧云文件仍只按缺失与禁止恢复验证。`outbound_baseline.json` 增加 lane 残留 token；`test_evidence.json` 新增 `cloud-assembly-and-legacy-state-cleaned`。
- **文档与合同**：更新 `POLICY.md`、`UPDATE.md`、`CONTRACTS.md`、`CI.md` 中把 `fluxcloud_base_url`/`cloud/**`/`CloudClient` 当作现存实现或基线锚点的历史表述，改为已移除与禁止恢复；`WINDOWS-FILES.md` 继续说明旧 `cloudBaseUrlOverride`/`issuer` 忽略、旧 `credentials`/`session` 迁移清除。
- **剩余项**：未删除仍被保留功能使用的 `base64`/`image`/`sha2`/`hex`/`reqwest` 等依赖，无锁文件变更；`native/mobile` 休眠源码保留不构建；BT 云上报 UI 保持关闭；G12/G13/G14 未关闭；本机未运行编译/测试/格式化，C3 新代码待 CI。

## 06-2 V1 补齐 G12 验证并准备打包（本轮；待 CI 验证）

### 核对结论与验证补强

- **云账号/AI 协议入口**：`native/protocol/src/method.rs` 的 `ALL_METHODS` 已无 `agent.auth.*`、`agent.session.*`、`agent.cloud.*`、`agent.cloudTheme.*`、`agent.assistant.*`、`agent.cloudNotify.*`、`agent.sync.*`、`agent.remote.*`、`agent.offline.*`、`agent.device.*`、`agent.plan.*`、`agent.order.*`、`agent.referral.*`、`agent.profile.*`；`gateway.rs::every_canonical_agent_method_reaches_a_real_dispatch_branch` 新增独立前缀清单断言，防止常量删除后注册表静默复活。
- **历史 wire 清单与计数**：`removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged` 的独立字符串清单扩为 49 项：13 个云通知、14 个同步、5 个云远控、7 个云离线、4 个云设备、2 个旧云 endpoint、4 个云主题；对每组数量断言非空且精确。`removed_cloud_auth_rpcs...` 固定 11 项（10 auth + session.get）、`removed_cloud_billing...` 固定 10 项、`removed_cloud_profile...` 固定 13 项、`removed_assistant_methods...` 固定 15 项；全部在有效访问密钥 `/rpc` 下要求 `Unsupported`，错误密钥先被 401 拒绝。
- **注册/能力/回退**：`every_canonical_agent_method_reaches_a_real_dispatch_branch` 继续验证保留方法真实分发；`hello_advertises_the_device_link_capability_only_with_a_link_service` 增加 `agent.auth`/`agent.billing`/`agent.referrals`/`agent.offline` 不得宣告的独立清单；`removed_cloud_notify...` 保留 LAN 设备会话 `system.ping` 正例与旧云通知拒绝；`lan_refresh_and_local_snapshot_remain_available_after_remote_removal` 保留本地 LAN/任务/设置正向路径。
- **启动与旧状态**：`local_stack_recovery.rs` 旧账号夹具改为 `expiresAtUnix: 1`（合成过期会话），与旧地址 `cloudBaseUrlOverride`、旧离线绑定、旧头像 URL 一起验证保留启动模式下的空闲/任务/重启零云请求；`state.rs` 已有空配置、合成旧账号/endpoint、迁移失败保留原文件、第二次启动幂等测试；`runtime.rs` 的 `daemon_projection_covers_idle_success_failure_reconnect_exit_and_ui_privacy` 覆盖空闲/成功/失败/重连/退出投影。
- **观察器**：`cloud_observer_counts_only_matching_product_methods_and_paths` 以 18 条产品路径做正控并区分通知/设备/同步/套餐/远控/离线分类；旧栈测试使用控制头正控（`control_hits()==4`）并断言停用云流量零命中；用户指定回环下载继续成功且不访问观察器；无生产云地址或真实凭据。
- **合同/证据**：`test_evidence.json` 新增 `g12-cloud-account-ai-outbound-verification`；本轮未改产品 RPC、快照、Web/GPUI 数据结构或工作流文件，现有 Local Check 的 `Agent tests` 会执行新增计数/能力断言，`Cloud auth, notify and sync removal regressions` 循环执行 49 项历史 wire 与 auth/billing/profile 回归，`Legacy sync account state regression`/`Agent legacy cloud notify stack regression` 以 `--exact --ignored` 执行旧栈用例。

### G12 证据表

| 状态 | 项目 | 证据/位置 |
|---|---|---|
| 已验证 | 云通知 13、同步 14、云远控 5、云离线 7、云设备 4 旧 wire 拒绝 | `gateway.rs::removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged`（V1 扩为 49 项并加精确计数；此前 C1/C2 Local Check #235/#237 已验证基础清单） |
| 已验证 | 云 auth/session、billing、profile、assistant 旧 wire 拒绝 | `gateway.rs::removed_cloud_auth_rpcs...`、`removed_cloud_billing_rpcs...`、`removed_cloud_profile_rpcs...`、`removed_assistant_methods_are_rejected_for_authenticated_local_sessions`；C2 Local Check #237 |
| 已实现待 CI | 旧 endpoint/cloudTheme wire 纳入 49 项清单、`ALL_METHODS` 前缀缺席、能力缺席、legacy 过期会话夹具、证据表 | 本轮修改；待 Local Check 验证 |
| 已验证 | 云账号/AI 生产代码与 Web 入口移除 | C1–C3 记录；`web/src/lib/rpc/protocol/assistant.test.ts`、`web/src/shell/assistantRemoval.test.ts`；Local Check #235/#237/#238 |
| 已验证 | 旧状态迁移/保留文件/二次启动、真实旧栈重启 | `state.rs` 4 个迁移测试、`local_stack_recovery.rs` 旧账号/旧通知栈；Local Check #237/#238（旧栈 #235/#238） |
| 已验证 | 本地登录、LAN 配对/批准/撤销、/rpc 鉴权、Web clean/legacy、任务分页/下载/媒体、本地通知/Webhook 正例 | 既有 Local Check 六项与 Web 检查；C1–C3 保留回归 |
| 未完成（G12） | 独立官方更新代码/端点/状态仍存在 | `native/agent/src/update/release.rs::DEFAULT_API_BASES`、`UpdateService`、协议 `UpdateStatusDto`/`UpdateChanged`、`main.rs` 更新参数/重启路径；未在本轮删除 |
| 未完成（G12） | BT 防吸血云名单/证据上报与 Web/GPUI 云状态/开关仍存在 | `native/protocol/src/method.rs` 的 `DAEMON_BT_GUARD_CLOUD_REFRESH/APPLY/EVIDENCE_DRAIN`、`native/daemon/src/bt_guard_rpc.rs`、`native/engine/src/bt_guard/cloud.rs`、Web `GuardSettings.tsx`/`ClientRulesSection.tsx`；C2 仅关闭 GPUI 上报开关 |
| 未完成（G12/后续） | 插件宿主/私有插件、资源/品牌/i18n 余项 | 属 G13/G14 已知范围；本轮不据此批量关闭 G12，也不恢复云功能 |
| 明确不在范围 | 真实云账号/生产凭据、真实公网账号/同步/远控/离线、移动端/扩展/NMH/CLI/其他桌面/安装器、真实 GUI 点击与托盘/声音 | 按 POLICY 与用户约束；当前 SHA 未运行 Local Build；仅缺 CI/手动打包时需查看 `Local Check` 六项与 `Local Build` 三工件/验收作业 |

**结论**：G12 的云账号/AI 产品入口已随 06-2 移除并由既有/本轮验证覆盖，但 G12 仍因独立更新与 BT 云上报/配置等活跃代码未完成，**不关闭 G12/G13/G14**；当前仅缺新提交的 Local Check 与 Local Build（三工件验收）证据，不另造空提交刷新 SHA。

## 06-2 U1 核对并移除官方更新入口（本轮；待 CI 验证）

- **查过的入口与结论**：
  - Windows GPUI：`crates/app/src/windows/mod.rs` 无 `WindowKey::UpdatePrompt` 消费者，已删除该孤立窗口 ID；`crates/settings/src/sections/about.rs` 保留关于/版本/诊断/日志/扩展/捐赠，不含检查更新、渠道、自动/静默更新控件；`crates/app` 菜单、命令面板、通知、对话框无 `checkUpdate`/`installUpdate`/`downloadUpdate`/`autoCheckUpdate`/`updateChannel`/`silentAutoUpdate`/`updateAvailableToast`/`updateRestartNow` 入口。
  - Web：`web/src/pages/settings/sections/about/AboutSettings.tsx` 只保留版本、复制诊断、日志与关于链接；无更新页/设置项；`web/src/shell/UpdateStatus.tsx` 的 `UpdateRestartOverlay` 只响应通用 `connection.restarting`（本地服务重启恢复），不触发官方检查/下载/安装/跳转，保留；`scripts/local/web/assistant_browser_check.mjs` 增加 `/settings/about` 正例与旧更新偏好夹具。
  - 设置/默认值：`native/protocol/src/settings.rs` 的 `general.update_channel`/`general.auto_check_update` 是冻结目录中的旧客户端兼容键（无 UI/无消费者，保留以不破坏旧客户端 patch）；`general.silent_auto_update` 不在协议目录；`native/engine/src/db.rs` 删除旧默认 `("auto_check_update", "true")`，并在 `migrate_remove_telemetry_and_official_defaults` 中清理旧键，`migration_clears_legacy_telemetry_and_official_defaults` 覆盖。
  - 后端残留：`native/agent/src/update/mod.rs` 的 `UpdateService` 仅由休眠 `native/mobile` 与测试构造，Windows/headless 启动不构造、不调用 `start`；`runtime.rs`/`embedded.rs` 仅用 `update::initial_status` 构造 `AgentSnapshot.update`；`UpdateStatusDto`/`UpdateChanged` 仍由协议快照/事件引用，按“下一段 Rust 快照引用类型暂留”保持可编译；`update::restart` 仍服务本地托盘重启/重启计划，不删除。
- **测试与合同**：
  - `native/engine/src/db.rs::migration_clears_legacy_telemetry_and_official_defaults` 新增旧 `auto_check_update` 种子与清除断言；Engine tests 运行。
  - `scripts/local/web/assistant_browser_check.mjs`：legacy 场景注入 `general.update_channel=frontier`、`general.auto_check_update=true`、`general.silent_auto_update=true`，clean 不注入；新增 `/settings/about` 页面断言（标题/版本存在、无更新文案）、旧偏好未被改写、`agent.update.*` 零调用（含 2 条控制计数验证）；保留登录、设置保存/刷新、LAN 配对页、新建下载/一次 createMany/旧新行/弹窗关闭正例；clean/legacy 均执行。
  - `verify_contracts.py` 新增 `check_official_update_entry_removed`，扫描 `crates/app/src`、`crates/settings/src`、`web/src` 禁止更新入口标记，并保留关于页版本、Web 重启遮罩与迁移清理正锚点；`test_evidence.json` 新增 `official-update-entry-removed`。
- **工作流**：未改 `.github/workflows/local-check.yml`/`local-build.yml`；Engine tests 执行迁移测试，Web job 执行 clean/legacy 浏览器检查，Static job 执行合同检查；Local Build 仍为 Windows x64 便携 ZIP + Docker amd64/arm64 三工件验收。
- **历史构建证据**：`706a7d0` 的 Local Build #31 六项复用 Local Check 及三工件最终验收通过；独立 Local Check #241 为取消，不作为成功证据；该历史结果不用于证明 U1 新改动。
- **剩余项**：独立官方更新后端模块/端点/快照类型仍在（`UpdateService`、`update/release.rs::DEFAULT_API_BASES`、`UpdateStatusDto`/`UpdateChanged`），待下一段快照清理；`general.update_*` 兼容键与 i18n 旧文案保留；BT 云上报/配置、插件宿主/资源属 G12/G13/G14 其他未完成项，不批量关闭；U1 新代码待 CI。

## 06-2 U2 拆除更新状态、服务和协议依赖（本轮；待 CI 验证）

- **更新服务/网络**：删除 `native/agent/src/update/mod.rs`、`download.rs`、`release.rs`、`windows_portable.rs` 与 `update/install/**`（`UpdateService`、`UpdateParts`/`DelegatedParts`、发布检查/下载/校验/安装/便携更新 worker、`DEFAULT_API_BASES`、`UpdateChanged` 发布）；`runtime.rs` 不再调用 `update::install::detect`/`update::initial_status`，`embedded.rs` 不再写入更新初始状态；`main.rs` 移除便携更新 worker/admit 与 `--background-update` 分支。
- **本地重启保留**：`update/restart.rs` 移为 `native/agent/src/restart.rs`，仅保留本地托盘重启 `desktop_relaunch`、headless 服务器重启 `scheduled_server_restart`、`run_pending`/`schedule`；删除 `AFTER_UPDATE_ARG`/`BACKGROUND_UPDATE_ARG`、安装器/便携更新重启分支及 `windows_portable` 依赖。`shell/mod.rs`、`lifecycle.rs`、`main.rs` 同步改为 `crate::restart`；`bundle_watch.rs` 本地实现 `current_exe_path`（保留 Linux ` (deleted)` 处理）。
- **协议/快照**：删除 `native/protocol/src/agent.rs` 的 `ReleaseNoteDto`、`UpdatePhase`、`UpdateInstallKind`、`UpdateManualReason`、`UpdateFailure`、`UpdateStatusDto`；删除 `AgentSnapshot.update`、`AgentEvent::UpdateChanged`、`apply_agent_event`/`coalesce` 分支与 `lib.rs` 导出；`event.rs` 旧快照兼容测试加入旧 `update` 字段并断言序列化不再回写；Web/GPUI 无这些类型消费，`web/src/lib/rpc/protocol/rpc.ts` 历史说明改为已移除；休眠 `native/mobile/src/update.rs` 上游源码保留不构建。
- **旧更新 RPC 与正向路径**：`gateway.rs` 新增 `removed_update_rpcs_over_authenticated_rpc_are_rejected`：固定字符串 `agent.update.check/download/install/cancel`（4 项）在错误密钥 401 后、合法访问密钥下返回 `Unsupported`，任务/队列/设置/快照/出站零变化且 RPC 存活；`every_canonical_agent_method_reaches_a_real_dispatch_branch` 增加 `agent.update.` 注册表缺席。队列更新与下载属性更新由现有 `native/engine/src/download_manager.rs::raising_queue_limit_starts_blocked_pending_task`、`native/daemon/src/actor.rs::set_task_segments_updates_paused_task_and_rejects_missing_or_completed` 覆盖（本次未改这些路径）。
- **旧配置/合同/测试**：`general.update_channel`/`general.auto_check_update` 仍作为冻结目录兼容键（无 UI/消费者），`auto_check_update` 引擎默认与旧键迁移清理保留；`scripts/local/web/assistant_browser_check.mjs` 的 legacy 快照保留旧 `update` 字段与旧更新偏好，clean 不含，继续验证关于页/旧偏好忽略/零 `agent.update.*`；`verify_contracts.py` 新增 `check_update_runtime_removed`（更新文件缺失、协议/代理/Web 无更新类型/服务标记，保留 restart/bundle_watch/迁移正锚点）；`outbound_baseline.json` 将更新模块列为 removed、anchor 改为 `restart.rs`、新增更新类型 forbidden tokens；`test_evidence.json` 新增 `update-runtime-removed` 并移除已删除 update 测试引用。
- **工作流**：`.github/workflows/local-check.yml` 新增 `Official update runtime removal regression` 步骤，以 `cargo nextest run --locked --no-tests=fail -p fluxdown_agent --lib -E 'test(removed_update_rpcs_over_authenticated_rpc_are_rejected)'` 执行固定旧更新 RPC 负例；Engine tests 执行迁移与队列/下载属性正例，Agent tests 执行 `every_canonical...`，Static 执行合同检查，Web job 执行 clean/legacy 浏览器检查；`local-build.yml` 未改，仍为 Windows x64 便携 ZIP + Docker amd64/arm64 三工件验收。
- **剩余项**：`general.update_*` 旧兼容设置键与 i18n 旧文案保留（G14 文案清理）；`native/mobile` 休眠源码不构建；BT 云上报/配置、插件宿主/资源等属 G12/G13/G14 其他未完成项，不批量关闭；U2 新代码待 CI。历史 `706a7d0` Local Build #31 六项复用检查及三工件最终验收通过、独立 #241 取消的证据见 U1 记录，不用于证明 U2。

## 阶段表（P00–P11）

| 阶段 | 状态 | 说明 |
|---|---|---|
| P00 | 完成（只读） | 核对分支/状态/HEAD 与基准 tag；完成五项只读审计；未改动文件 |
| P01 | 完成（写入） | 建立 `localization/` 维护资料（POLICY、UPSTREAM、BASELINE、WINDOWS-FILES、PROGRESS、UPDATE） |
| P02 | 完成（写入） | 删除 `.github/workflows/` 下 13 个上游工作流；新增 `local-check.yml`、`local-build.yml`、`local-maint.yml` 与 `scripts/local/` 基础脚本；新增 `localization/CI.md` |
| P03 | 完成（写入） | 补齐 P03 平台构建/打包脚本与验收：Windows x64 便携 ZIP、Docker 双架构（原生 runner 逐架构构建/加载/检查/`docker save`）、Chromium/Firefox 扩展 ZIP、完整源码包；更新 `verify_acceptance.py`、`platform_build.py`、`local-build.yml`、`check_workflows.py` 与维护文档。**全部待 CI 验证** |
| P04 | 完成（本次写入） | 建立保留能力的固定夹具与可执行合同测试：aria2 HTTP/WS 夹具测试（`native/api/src/tests.rs`）、`scripts/local/contracts/` 静态合同与受控失败自检、`outbound_guard.py`、`localization/CONTRACTS.md`；Local Check 增加 `static` 合同检查与 `contract-tests`（engine 全测试目标 + NMH relay）；**不删除功能**，全部待 CI 验证 |
| P05 | 完成（本次写入，待 CI 验证） | 删除 MCP Server/路由/协议字段/设置/UI/移动端/文案与推广元数据；补 P05 静态删除断言与有效凭据负向测试；Windows 本地版首次运行默认启用受认证管理 RPC（回环、生成并保存高强度密钥、保存失败拒绝控制）；更新合同与文档。**全部待 CI 验证** |
| P06 | 完成（本次写入，待 CI 验证） | 删除 analytics/CDN 众包采样与云端配置/BT agent 云上报；清空官方默认订阅与旧待发数据迁移；移除 update 后台自动/静默启动；新增 P06 静态合同与迁移测试；**全部待 CI 验证** |
| P07 | 部分完成（本次写入，待 CI 验证） | 已移除 FluxCloud 运行期/构建期地址注入（`FLUXCLOUD_BASE_URL`）与 Docker 构建参数；05/P07 A 已删除助手后端与 gateway 分发；06/P07 B 首批已移除 LAN 直连身份对云账号/云设备 ID 的依赖（`link::service::identity_inputs` 不再读取 credentials），并更新直连回归测试；云通知、同步、远控、任务和账号客户端仍待后续（见 G12） |
| P08 A | 已实施，待 CI 验证（P08 仍部分完成） | 已移除 `fd_list_plugins`/`fd_set_plugin_enabled` AI 工具；FFmpeg/ffprobe 运行与状态解析统一到可信本地路径（绝对手动路径、经固定 SHA-256 校验的随包路径、排除当前工作目录的绝对 PATH 项），拒绝未验证旧托管文件与符号链接逃逸，移除裸 `ffmpeg`/工作目录回退并补路径/缺失工具测试；P08 C 清单接口预留但未填摘要；插件链/媒体工具内建化仍待实施（G13）；既有 P08 审计见 `localization/P08-AUDIT.md` |
| P08 B/C/D/E | 部分完成（P08 E 补充删除 agent.plugin.installFile 路由，待 CI 验证） | 04-2/03 Windows 固定媒体工具、04-4 Debian 13 双架构与服务/媒体实测保留；04-5 为 Windows portable 写入 `media-report.json`；P08 D 已删除插件 remux 输出覆盖分支；P08 E 已删除 gateway 的 `agent.pluginFavorite.*`、`agent.privatePlugin.list`、`agent.privatePlugin.install`、`agent.plugin.installFile` 分发分支与本地插件文件上传转 daemon 安装函数，canonical method 测试迁移为拒绝断言。插件市场/更新/撤回/重载、页面脚本、扩展桥、GPUI/Web/移动端插件视图与插件宿主仍有大量待拆；P08 F 的 engine 插件模块、workspace/SDK/示例与 CI feature 删除未实施；G13 未关闭 |
| 03-04 / 06-2 / 07 / 08-1 / 08-2 / 09 / 10 | 部分完成（10：Web 方法表中已无消费者的 `agent.plugin.installFile` 常量已移除，待 CI 验证） | 10 已移除 Web 插件贡献 `sniffRules` 字段。本轮从 `web/src/lib/rpc/protocol/method.ts` 删除无客户端调用的 `AGENT_PLUGIN_INSTALL_FILE` 常量，并更新 `methods/agent.ts` 注释（该路由仅剩 GPUI 扩展设置页通过 `crates/extensions` 调用；Web 无客户端封装）。保留 Web `pluginFavorite`/`privatePlugin` 客户端（仍被 Web 插件设置页调用，属 G13 后续）；扩展文案键、共享 i18n、`native/agent/src/update` 模块、GPUI 插件页面/动态导航仍待后续；G12/G13/G14 未关闭 |
| 09 | 部分完成（插件专用集成测试与示例已清空，待 CI 验证） | 已删除 `packages/plugin-sdk/**`、`examples/plugins/**`、`native/engine/tests/engine` 的插件专用集成测试（`example_plugins.rs`、`plugin_ytdlp_ffmpeg.rs`、全部 `plugin_*.rs`、`fxplug_install.rs`、`egress_routing.rs`；`main.rs` 同步去模块）、`native/engine/examples/plugin_spike.rs`、`crates/plugin_ui/examples/gen_plugin_typings.rs`。`scripts/local/{check_locks,maint,check_build_scripts}.py` 去掉 SDK 锁文件/脚本清单；`local-check.yml` 的 engine feature 矩阵改为 `components,bt-window`。**阻塞**：`native/engine/src/plugin/**`、`plugins` feature、`crates/plugin_ui` 及 `crates/app`/engine/daemon 插件生产调用仍在；`cargo fmt --check`/测试待 Actions 验证 |
| 11 | 部分完成（自动 NMH 注册已改为仅在显式偏好 `nmh.auto_register=true` 时执行，待 CI 验证） | `native/agent/src/runtime.rs` 的 NMH 启动线程不再无条件调用 `registry::auto_register`；仅当 agent 偏好 `nmh.auto_register` 为 `true` 时才自动登记/自愈，缺省不写注册表/清单（用户可在 Doctor 手动登记）。**阻塞**：`fluxDown/wxt.config.ts` 仍用官方 Chrome `key`（ID `meleenglfggcmcajknpeeeiobnpfmahc`）与官方 Edge/Firefox ID，`native/agent/src/nmh.rs` 允许列表、`native/protocol/src/browser_extension.rs`、`native/agent/src/platform/browser_extension.rs`、Web/GUI 关于页链接仍引用旧官方 ID；独立 Chromium 公钥/扩展 ID 与 Firefox ID 资料需在受控 Actions 生成并人工审查，未完成身份/允许列表与撤销迁移，未补首次启动/移动/撤销/错误 ID 测试 |
| 06-1 第②组 A | 完成（待 CI 验证） | 本地通知分发从旧云通知事件路由拆出到新模块 `native/agent/src/local_notify.rs`：`TaskNotice` 只送托盘 `record_tray_result`（Windows+desktop 条件）、`sound::offer`、`failure_notice::offer` 并返回给调用方（可再交云推送），其余事件走 `apply_daemon_event`；`runtime::spawn_daemon_projection` 改为先本地分发再 `notices.try_send`（临时云适配在本地分发之外）。新增 `local_notify` 单元测试（本地分发、UI 不泄露、无云/无声音消费者、普通事件转发）。后续 B 已删除旧云通知服务与通道；本行仅保留本地通知拆分记录。 |
| 06-1 第②组 B | 完成（本地云端推送已移除，待 CI 验证） | 已删除 agent 云通知模块与 gateway 分发、协议云通知 DTO/方法/事件/快照字段、桌面 GPUI 云端推送页面与 RPC、Web Cloud* 页面与共享 TS 协议、移动端云通知分区与 e2e、未使用 i18n 文案与来源锁条目；保留 `TaskNoticeDto`/`TaskNoticeTaskDto` 本地通知通道与用户自建 Webhook。`659cab551` 的七项 Local Check 已成功；i18n 清理待后续 CI 验证。 |
| 06-1 第②组 B4 | 已实施，待 CI 验证 | 补旧 `agent.cloudNotify.*` 鉴权负向与零副作用测试、固定出口通知端点零请求与旧配置夹具 e2e、真实 `run_agent` 启动与网关/daemon 重连测试、桌面投影空闲/成功/失败/退出及 UI 隐私测试、合同反例与 PROGRESS 记录；G12/G13/G14 仍未关闭。 |
| 06-1 第③组 C1 | 已实施，待 CI 验证 | 删除 `device_meta` 服务、启动/退出任务、`CloudApi::patch_current_device` 与专属测试；保留设备身份/本机目录解析/LAN 设备 API；扩展 e2e 观察器区分测试/产品流量、方法/去查询串路径，验证无账号与旧账号、改目录、完成、重开与退出均不触发设备元数据上报和通知端点请求。 |
| 06-1 第③组 C2 | 已实施，待 CI 验证 | 抽出 `local_settings::LocalSettings` 作为无 CloudApi 依赖的本地设置写入口：按 owner 路由 agent 偏好、daemon 配置、集合拒绝与主题成员；统一校验、并发锁、revision、事件、落盘失败回滚；迁移 gateway 偏好/日志/图标与 AppIconService/SyncService 的本地写入，补真实设置入口与重启/持久化/无同步待发负例测试。 |
| 06-1 第③组 C3 | 已实施并由 `cbb71c2fe` CI 验证 | 移除 Web 的 `agent.sync.*` 客户端、方法表、快照同步状态/事件、同步范围/待处理/历史/覆盖还原入口、设置行云标记、插件/RSS/Webhook 同步徽标与草稿；设置写回改走本地 `daemon.config.patch` / `agent.preferences.patch({sync:false})`；保留后端 Rust 定义、其他客户端和共享 i18n，补旧快照含 `sync` / 新快照无该字段的浏览器检查与零 `agent.sync.*` 回归。 |
| 06-1 第③组 C4 | GPUI/Android/iOS 已实施，待 CI 验证；协议定义留 C5/C6 | 清理 GPUI 设置同步标记/同步页/同步开关/弹窗、账户同步按钮与范围树、Webhook/RSS 同步徽标与凭据补填、插件同步开关与同步授权提示；Android/iOS 删除同步范围模型、行内云标记、同步徽标/草稿、账户同步入口与 `agent.sync.*` 客户端方法；SettingsStore/ConfigEditor 保留本地设置写回；保留本地设置、导入导出、主题/代理/图标、用户自建服务与任务创建。新增 GPUI 本地写回单测与 GPUI/mobile 同步 UI 静态防回归。 |
| P10 | 未开始 | Windows 文件清单与打包在 CI 上核实（`WINDOWS-FILES.md` 的验证状态）；具体阶段范围以用户下发为准 |
| P11 | 未开始 | 正式 ZIP 附带 `WINDOWS-FILES.md` 与产物在 CI 上核实；具体阶段范围以用户下发为准 |

## P03 已改/新增文件（本次）

### 新增
- `scripts/local/platform/_common.py`（报告、校验和、第三方说明、工具版本、git/环境 helper）
- `scripts/local/platform/build_windows_portable.py`（Windows x64 便携 ZIP：release+`--locked` 构建、CRT 收集、`portable`、`WINDOWS-FILES.md`、LICENSE、NOTICES、解压副本校验；不产安装器）
- `scripts/local/platform/build_docker.py`（按 `--arch` 原生构建 `docker/server.Dockerfile`，inspect + 容器检查 + `docker save`，生成无 `build`/无 `latest` 的 `compose.yaml`、部署说明与 `image-info.json`）
- `scripts/local/platform/build_extension.py`（`npm ci` + Chromium/Firefox 构建，manifest 保持官方纯数字版本，输出两 ZIP）
- `scripts/local/platform/make_source_bundle.py`（`git archive HEAD` 源码包 + 子模块/LFS/生成输入检查）
- `localization/CI.md` 已重写为 P03 合同与操作手册

### 修改
- `scripts/local/platform_build.py`（preflight 增加 `make_source_bundle.py`；docker `--arch`/`--emulated`）
- `scripts/local/verify_acceptance.py`（新布局：windows/docker-amd64/docker-arm64/extension/source；校验 PE 架构与版本资源、SHA256SUMS、报告字段、compose 无 build/无 latest、跨架构不同；含源码包）
- `.github/workflows/local-build.yml`（新增 `source` job、`docker` 原生双架构 matrix、按 mode/平台/架构命名的 artifacts；`acceptance` 下载全量并验收）
- `scripts/local/check_workflows.py`（允许 `ubuntu-24.04`/`ubuntu-24.04-arm` 与静态 matrix runner 校验）
- `localization/WINDOWS-FILES.md`（新增 baseline/full 差异章节；确认 `flux_down.exe` 两者保留、包内许可/第三方说明）
- `localization/PROGRESS.md`（本文件）

未改产品业务源码、依赖或锁文件；未改 `UPSTREAM.json`。

## P03 合同与实现要点（详见 `CI.md` §4）

- 版本：全部平台共用 `version.py`（`UPSTREAM.json` 为唯一来源）；full = `0.6.14-local` / `v0.6.14-local`，baseline = `0.6.14` / `v0.6.14`（手动、显著标注「原版对照（UPSTREAM BASELINE）」，不作发布/PR 门槛）。
- Windows：只产 `FluxDown-<program_version>-windows-x64-portable.zip`；ZIP 根包含 `fluxdown-desktop.exe`、`fluxdown-agent.exe`、`fluxdownd.exe`、`fluxdown_nmh.exe`、`flux_down.exe`、`msvcp140*.dll`、`vcruntime140*.dll`、零字节 `portable`、`WINDOWS-FILES.md`、`LICENSE`、`THIRD-PARTY-NOTICES.md`；禁止安装器/卸载器/Setup/MSI/MSIX/APPX 与 `portable_data`/数据库/日志；构建环境删除 `FLUXCLOUD_BASE_URL`/`FLUXDOWN_ANALYTICS_APP_KEY` 等官方云/统计变量；解压副本校验 PE x64、版本资源、`fluxdown_nmh --version`。
- Docker：matrix amd64（ubuntu-24.04）/arm64（ubuntu-24.04-arm）原生构建；镜像 `fluxdown-server:<program_version>`（两架构同标签）；每架构单独输出 `image.tar`、`compose.yaml`（无 `build`、无 `latest`）、`README.md`、`image-info.json`；若改用 Buildx+QEMU 回退须加 `--emulated` 并在报告标注模拟执行与未覆盖项；不推送；目录沿用原版 `/root/Downloads`（非 root 目录由 P10 实现）。
- 扩展：Chrome/Firefox ZIP 根目录有 `manifest.json`，manifest 版本保持官方纯数字（不写 `-local`），ZIP 名含 `program_version`；未签名、不发布商店。
- 源码：`FluxDown-<program_version>-source.zip` 由 `git archive HEAD` 生成，只含已跟踪文件与构建脚本；检查无子模块/LFS；排除 target/node_modules/portable_data/.git/DB。
- 每包均带 `SHA256SUMS.txt`、`BUILD-REPORT.md`（版本/上游 tag/commit/源码提交/工具版本/运行批次/未签名）、`TEST-SUMMARY.txt`、`THIRD-PARTY-NOTICES.md`；保留 14 天；失败运行不得当发布版本。

## P04 已改/新增文件（本次，未删除任何功能）

### 新增
- `scripts/local/contracts/aria2_contract.json`（36 方法/6 通知/版本/enabledFeatures/token/错误与分类的固定夹具）
- `scripts/local/contracts/rpc_surface_contract.json`（`/jsonrpc`、Agent `/rpc`、Daemon `/rpc`、REST/OpenAPI、`/mcp` 原版注册、协议方法保留/允许删除分类规则）
- `scripts/local/contracts/test_evidence.json`（要求的真实测试文件/函数及单元/集成/`e2e_local` 级别）
- `scripts/local/contracts/outbound_baseline.json`（非必要外联源码锚点；删除/拆分目标，不是例外）
- `scripts/local/contracts/verify_contracts.py`（源码常量/路由/OpenAPI/MCP/测试存在/外联锚点静态核对 + `--self-test`）
- `scripts/local/contracts/outbound_guard.py`（Linux strace 轨迹解析；回环允许、非回环/DNS/禁止子进程检出 + `--self-test`）
- `localization/CONTRACTS.md`（P04 合同、测试级别地图、外联观测方法与缺口）

### 修改
- `native/api/src/tests.rs`：新增 `localization_aria2_http_ws_fixture_contract`（读取夹具，真实 TCP HTTP 与 WS `/jsonrpc` 双路径断言 getVersion/listMethods/listNotifications/Unauthorized/unsupported；不含随机 ID/时间/端口）
- `.github/workflows/local-check.yml`：`static` 增加 `verify_contracts.py`（含 `--self-test`）与 `outbound_guard.py --self-test`；新增 `contract-tests` job（ubuntu-22.04 + 上游系统依赖 + nextest）：`cargo nextest run --locked --no-tests=pass -p fluxdown_engine`（全测试目标）与 `-p fluxdown_nmh`（NMH relay）
- `scripts/local/check_local_rules.py`：必需文档/构建文件加入 `CONTRACTS.md` 与合同脚本
- `localization/CI.md`：Local Check job 表补充 P04 合同检查与 `contract-tests`
- `localization/PROGRESS.md`（本文件）

未改产品业务源码/依赖/锁文件；`UPSTREAM.json` 未改；P04 不删除 MCP/云/AI/统计/BT 上报/CDN 等任何功能。

## P04 测试结论与缺口

- 静态合同：`verify_contracts.py` 以夹具核对真实 `ARIA2_VERSION`/`ENABLED_FEATURES`/`METHOD_NAMES`(36)/`NOTIFICATION_NAMES`(6)、方法分类与 dispatch 存在性、`/jsonrpc` HTTP+WS 注册、Agent/Daemon `/rpc` 注册、`/mcp` 原版注册（供 P05 删除）、OpenAPI 11 个保留路径、协议方法保留/允许删除分类、要求测试函数存在、外联基线锚点。
- 实际行为测试：`rust-tests` 已运行 API 的 HTTP/WS `/jsonrpc`、鉴权/来源、REST/OpenAPI、Agent gateway、Daemon mutual-auth 与 engine 的单测；新 `contract-tests` 运行 engine 全测试目标（本地 loopback HTTP/协议夹具）与 NMH relay。
- 协议测试级别与代表测试见 `CONTRACTS.md` §4；纯解析不当作能下载；公网 P2P/真实账号/遥测/真实公网 HLS/DASH 不覆盖。
- 已知缺口（G9）：`/mcp` 负向测试待 P05；无独立 `fluxdown-agent --server`/`fluxdownd` 双进程黑盒；`outbound_guard.py` 尚未包裹全部测试进程且 Windows/macOS 运行时观测只做 mock/静态；ffmpeg remux 用例在无 `FLUXDOWN_TEST_FFMPEG` 时跳过。
- 全部新测试/静态检查**待 CI 验证**；未见对应 SHA 的 Actions 证据前不宣称通过。

## P05 已改/新增/删除文件（本次）

### 删除
- `native/api/src/mcp.rs`（MCP Server 全部实现与内联测试）
- `glama.json`、`promotion/mcp/server.json`、`promotion/lists/mcp-ai.md`

### 修改（产品源码）
- `native/api/src/{lib,routes,server,openapi,jsonrpc,tests}.rs`：移除 `mod mcp`、`routes::MCP`、`/mcp` handler/`RouteGroup::Mcp`/`mcp_enabled`/`ApiRuntimeSwitches` 第 5 参数、OpenAPI path/tag/描述；新增有效凭据 `/mcp` 与别名 404 负向测试、旧 `local_server_mcp_enabled` 配置启动负向测试。
- `native/protocol/src/{agent,daemon,assistant}.rs`：删除 `GatewayStatusDto.mcp_enabled`、`GatewayPatchParams.mcp_enabled`、`GatewayMigrationExport.mcp_enabled`；清理 MCP 注释。
- `native/agent/src/{gateway,runtime,link,server_mode,diagnostics,api_host,assistant/tools/read}.rs`、`native/daemon/src/actor.rs`、`native/engine/src/download_manager.rs`：删除 MCP 字段/迁移/运行时开关/诊断/工具 JSON；`gateway.rs` 新增 `apply_local_management_default`；`runtime.rs` 在 Windows 桌面首次就绪且无既有迁移状态时启用受认证管理 RPC（生成 64 位十六进制密钥、`lan_enabled=false`、保存失败即中止就绪）。
- `crates/settings/src/sections/api.rs`、`web/src/pages/settings/sections/api/ApiSettings.tsx`、`web/src/lib/rpc/protocol/{agent,params,assistant}.ts`、移动端 Android/iOS 的 Gateway DTO/API 服务页/测试：移除 MCP 开关、地址行、字段与断言。

### 修改（合同/文档/元数据）
- `scripts/local/contracts/rpc_surface_contract.json`：`mcp` 原版存在断言改为 `mcp_removed` 负向夹具（禁用路由列表、产品源码后缀扫描、负向测试名）。
- `scripts/local/contracts/verify_contracts.py`：删除 MCP 原版注册断言，新增 `check_mcp_removed()`（产品源码无 MCP、`mcp.rs` 不存在、OpenAPI 无 `/mcp`/tag、负向测试存在）。
- `scripts/local/contracts/test_evidence.json`：登记 P05 两个负向测试。
- `localization/CONTRACTS.md`、`localization/PROGRESS.md`、`README*.md`、`assets/i18n/{en,zh}.json`、`website-v2` 的 en/zh 文档与首页消息、`promotion` 部署说明、`.github/actions/release-notes/action.yml`：清理 MCP 对外说明/UI 文案。

### P05 Windows 本地版默认状态与上游差异（已确认）

- 上游桌面基线（`native/engine/src/db.rs:4512-4517`、`native/daemon/src/actor.rs::gateway_migration_export`）：`local_server_takeover_enabled=true`、`local_server_jsonrpc_enabled=true`、`local_server_api_enabled=false`、`local_server_token=""`；桌面首次迁移后管理 API 默认关闭、空 token。
- 本地 Windows 目标：`native/agent/src/runtime.rs` 在 `server.is_none()` 且 `fresh && cfg!(target_os = "windows")` 时调用 `gateway::apply_local_management_default`：`api_enabled=true`、`lan_enabled=false`（只绑回环，LAN 仍须手动开启）、生成 64 位十六进制随机 `gatewayUserToken` 并 `store.save` 到 `agent-state.json`；`store.save` 失败则就绪任务返回错误，管理面保持关闭（拒绝控制）。已有 `agent.gateway.revealToken` 与 `agent.gateway.patch` 的查看/自定义/重新生成路径保留。
- server/Docker 模式仍走 `server_mode::apply_bootstrap`（fresh 开启 takeover/jsonrpc/api）与 `SetupGate`：首次设置前空密钥拒绝控制，设置后要求有效凭据；不引入硬编码密码。`/jsonrpc` 原有 token 语义、`/rpc` UI 会话/事件、REST/OpenAPI、本地 API、LAN 直连与 NMH 未改。

## 下一步

1. 提交 P05 后由维护者运行 `Local Check`（`static` 的 `verify_contracts.py`/`--self-test`、`rust-tests`、`contract-tests`）与 `Local Build`（复用 `Local Check`），按对应 SHA 回填「最近可核验的 Actions 证据」。
2. 先确认下列缺口（尤其 G2、G7、G10、G11）；再等用户下发 P07。

## P06 已改/删除文件（本次）

### 删除
- `native/agent/src/analytics.rs`、`native/agent/src/cdn_worker.rs`、`native/agent/src/bt_guard/{mod,daemon,evidence,keys,list,sync,tests}.rs`
- `native/engine/src/cdn/{telemetry.rs,hints.rs}`

### 修改
- `native/agent/src/{lib,runtime,embedded,cloud/api}.rs`：移除统计 worker、CDN worker、BT 云上报 worker 的启动/关闭任务与 CloudApi 的 cdn/bt 上报方法；移除 `update.start(...)` 与 `start_silent_updates(...)` 后台启动，保留手动 updater 类型/界面供后续阶段处理。
- `native/engine/src/{cdn/mod.rs,cdn/node_pool.rs,cdn/resolver.rs,cdn/hints.rs,download_manager.rs,db.rs,tracker_subscription.rs,ed2k/server_subscription.rs,lib.rs}`：移除 CDN hints/telemetry 采样与持久化待上报数据；删除 `cdn_crowd_enabled`、`cdn_pending_reports`、`cdn_report_lease`、`analytics_enabled` 与 BT 云/证据开关默认/读取；保留本地多 CDN 解析、健康度、断点调度与代理/TLS；官方 tracker/server.met/Kad nodes.dat 默认订阅改为空，并加入旧默认值迁移清理。
- `native/daemon/src/{actor,service,runtime}.rs`、`native/protocol/src/{daemon,lib,method,daemon_config}.rs`：删除 CDN report/config RPC 与 `cdn_crowd_enabled` 配置字段。
- 设置/Web：`crates/settings/src/sections/{general,download}.rs`、`web/src/pages/settings/sections/{general/GeneralSettings.tsx,download/DownloadSettings.tsx}`、`web/src/lib/rpc/protocol/{config,method}.ts` 移除统计/CDN 众包入口与相关 RPC 名称。
- `scripts/local/contracts/{p06_outbound_contract.json,verify_contracts.py,outbound_baseline.json,test_evidence.json}`：新增 P06 静态外联断言与迁移测试登记；移除已删模块的旧锚点。
- `localization/PROGRESS.md`（本文件）。

### 已确认/未完成边界
- 全新配置启动：移除 analytics/CDN/BT 云 worker 与 update 自动/静默启动后，无激活任务、无订阅时不主动触发这些后台外联；P06 静态合同断言禁止的源码标记不存在。
- 保留：用户下载所需 DNS/代理/TLS/HTTP 重定向、本地多 CDN 解析与调度、本地 BT 防吸血、RSS/Webhook、用户自选 tracker/server.met/filter 订阅、本地回环及按需 LAN。
- 缺口 G11：本机禁止运行，内网/外网实际连接尝试观察依赖 CI；`sniff_rules`/`plugin_revocation`/`private_plugin`/云账号/AI/插件链更新器仍待后续阶段；`native/agent/src/update` 的手动检查路径与官方站点常量仍在（后台自动/静默启动已移除），`outbound_baseline` 仍保留该锚点。

## 06-1 第②组 B4 验证记录

- 已经执行：`d0af1cf6b` 的 Local Check #169 七项全部成功（Static、Rust compile、Rust tests、P04 contract、GPUI、Web SPA、Browser extension）；此前 `eb281afd9` 同七项成功，`42e43e314` 的 Rust tests 已实际运行 mobile library 与 `--test mobile` 集成目标。当前 B4 复核提交待 GitHub Actions 验证。
- 本轮新增覆盖：
  - `native/agent/src/gateway.rs::removed_cloud_notify_rpcs_over_authenticated_rpc_leave_state_unchanged`：有效访问密钥经 `/rpc` 验证旧读/写/发送方法明确返回 `Unsupported`，错误凭据 401，本地授权 RPC 与 LAN 设备凭据仍可用，拒绝前后快照字段、队列、任务和出站计数不变。
  - `native/mobile/tests/mobile/cloud_notify_e2e.rs::legacy_cloud_notify_fixture_keeps_local_download_and_blocks_rpc`：旧 `agent-state.json` 原始 `cloudNotify` 夹具（无账号）加载、本地回环下载成功、旧 RPC 拒绝、通知端点零请求、观察器正控命中后清零；账号旧配置阶段验证其他云链应用流量经过固定出口观察器，同时通知端点仍为零请求，并覆盖会话重连与退出。
  - `native/agent/src/runtime.rs::daemon_projection_covers_idle_success_failure_reconnect_exit_and_ui_privacy`：桌面投影空闲、成功/失败本地通知、连接快照/陈旧重连、取消退出，确认任务隐私不进入 UI 事件流且失败原因脱敏。
  - `native/agent/src/runtime.rs::run_agent_startup_serves_legacy_state_without_cloud_notify_requests`：调用真实 `run_agent` 装配与启动（临时数据目录、旧 `cloudNotify` 状态、模拟 daemon、回环 8720 观察器），覆盖无账号、旧设置、空闲、完成/失败事件、daemon 重连和取消退出；同出口对照请求证明观察器可捕获后清零，完整服务启动期间通知专用请求为零，并验证网关端点真实监听。
  - `scripts/local/contracts/rpc_surface_contract.json` 增加 `agent.cloudNotify.` 禁止前缀；`outbound_baseline.json` 增加协议云通知模块删除锚点与 cloud API 通知端点禁止 token；`verify_contracts.py --self-test` 增加协议与四种客户端方法表重新接入旧云通知方法时的反例。
  - 合同检查发现 Kotlin/Swift 协议常量表仍残留旧 `agent.cloudNotify.*` 方法与 `HostSection.agentCloudNotify`；已同步删除并更新 Swift 分区计数为 15，保留旧方法禁止回归反例。
- Local Check 的 `Cloud notify removal regressions` 步骤用 `--no-tests=fail` 精确执行网关旧 RPC、桌面投影和真实 `run_agent` 启动回归；既有 mobile 集成步骤精确执行 `legacy_cloud_notify_fixture_keeps_local_download_and_blocks_rpc`。
- 未覆盖/仍待后续：未用真实 `fluxdownd` 二进制做双进程黑盒（本轮使用协议级模拟 daemon 与真实 `run_agent` 装配）；真实 Windows/macOS 托盘与声音播放未在 Linux CI 执行，列为 Windows 专项；云账号、云同步、远控、离线下载等其他云链仍存在（设备元数据上报已在 C1 移除），观察器只按路径区分并证明通知端点零请求，不宣称全部外联为零；G12/G13/G14 均未关闭。

## 06-1 第③组 C1 验证记录

- 删除 `native/agent/src/device_meta.rs` 的 `DeviceMetaService`（`run` / `current_meta` / `report`、30 秒重试、500ms 防抖、事件触发及旧测试 `reports_on_login_and_again_when_default_save_dir_changes`）。
- `native/agent/src/lib.rs` 移除 `pub mod device_meta;`。
- `native/agent/src/runtime.rs` 移除 `CloudServices.device_meta_task`、`start_cloud_services` 的设备元数据任务构造、`run_agent` 解构和退出列表项；`native/agent/src/embedded.rs` 同步移除解构与任务列表项。
- `native/agent/src/cloud/api.rs` 删除已无调用者的 `patch_current_device`；保留 `devices`、`rename_device`、`delete_device`、`disconnect_device` 等仍有合法用途的设备 API；未改 `initialize_device_identity`、本机设备 ID、LAN 配对或设备批准。
- `native/mobile/tests/mobile/cloud_notify_e2e.rs::legacy_cloud_notify_fixture_keeps_local_download_and_blocks_rpc` 扩展：
  - 观察器分成 `control` / `product` / `notification` 流量桶，记录并分别计数方法（method）与去掉查询串的路径（path）；带标记的主动对照请求命中后清零，证明观测能力而不恢复产品上报。
  - 无账号旧配置：修改 `default_save_dir` 后本地任务下载到新目录、旧 RPC 仍拒绝、通知端点与 `PATCH /api/v1/devices/current` 零请求、关闭后重开再退出。
  - 旧账号配置：修改默认目录、任务完成、会话重连与退出期间 `PATCH /api/v1/devices/current` 与通知端点零请求；不再等待或依赖 `all_hits > 0`，其他非通知云流量仅保留记录。
- `scripts/local/contracts/outbound_baseline.json` 增加已删除模块 `native/agent/src/device_meta.rs` 与 `cloud/api.rs`、`runtime.rs`、`embedded.rs` 的禁止 token；保留 `agent-sync-module`、`agent-remote-module` 锚点。`verify_contracts.py` 抽出 `outbound_baseline_issues` 并在 `--self-test` 增加已存在删除目标与禁止 token 的反例。
- CI 入口仍为 `Mobile embedded host integration tests` 的精确过滤 `cloud_notify_e2e::legacy_cloud_notify_fixture_keeps_local_download_and_blocks_rpc`（`--no-tests=fail`）及既有 agent 回归精确过滤；当前提交待 GitHub Actions 验证。
- 未覆盖：未跑真实 `fluxdownd` 双进程/Windows 托盘专项；其他云链仍存在；本机未执行编译、测试、格式化；C1 源码剩余调用点为无，若 CI 出现新失败再处理。G12/G13/G14 未关闭。

## 06-1 第③组 C2 验证记录

- 新增 `native/agent/src/local_settings.rs`：`LocalSettings::new` / `set_preference` / `project_preference`，内部 `write_preference_value` 先持共享写锁修改并持久化 `AgentState.preferences`，落盘失败恢复原偏好且不发布事件；不修改 `sync_entries` / `sync.dirty_keys`，不发布 `SyncChanged`。按 `SettingOwner` 分流：`Daemon` 走 `daemon.config.patch`（带 revision 冲突重试），`Agent`/`Preferences` 校验后写偏好，`Collection`/集合范围键拒绝，主题成员写本机偏好，目录外/Excluded 作为设备本地偏好。
- `native/agent/src/gateway.rs`：`GatewayService` 注入共享 `Arc<LocalSettings>`；`preferences_patch` 对 `sync=false`、目录外或 `Excluded` 键直接调用本地路径，日志级别写入后通过该路径持久化投影，`platform_set_app_icon` 改用该路径；保留 `platform_set_app_icon` 的 `preference_lock` 与 `gateway_patch_lock`，并新增 `local_settings_error_data` 映射。
- `native/agent/src/sync/mod.rs`：`SyncService` 持有共享 `LocalSettings`；`mark_local` 的目录外/本机专属分支直接调用 `LocalSettings` 且不再先取 CloudApi epoch，移除了 `SyncService::set_local_preference` / `project_local_preference` 本地包装；同步键仍保留真实云同步路径，未宣称同步服务已删除。同步测试构造同步注入 `LocalSettings`。
- `native/agent/src/app_icon/mod.rs`：`AppIconService::new` 参数由 `Arc<SyncService>` 改为 `Arc<LocalSettings>`，`write_preference` 用共享本地写入持久化并保留 `preference_lock`。
- `native/agent/src/runtime.rs`、`native/agent/src/embedded.rs`：装配并传递共享 `LocalSettings` 到 `start_cloud_services`、Gateway 与桌面 `AppIconService`。
- 新增测试：
  - `native/agent/src/local_settings.rs::owner_routing_persists_local_values_without_sync_entries`、`concurrent_local_writes_serialize_and_keep_both_values`、`persist_failure_rolls_back_state_and_emits_no_event`、`local_writes_preserve_old_preferences_and_existing_sync_state`：覆盖 owner 路由、主题/集合/daemon 配置、日志与图标偏好持久化、重启重读、并发 revision、失败回滚、旧配置保留与无同步条目。
  - `native/agent/src/gateway.rs::local_preferences_patch_persists_without_sync_pending_and_restores_default`、`local_preferences_patch_rejects_invalid_value_and_rolls_back_on_save_failure`：经 `agent.preferences.patch` 真实入口覆盖无账号、目录外与目录内键、普通写入、null 恢复默认、非法值、落盘失败回滚、事件 revision 与持久化；`log_level_preference_patch_persists_and_projects` 增加状态文件重读断言。
- Local Check 新增 `Local settings write path regressions` 精确 `--no-tests=fail` 过滤，覆盖两条 gateway 本地偏好测试、`owner_routing_persists_local_values_without_sync_entries`、`concurrent_local_writes_serialize_and_keep_both_values`、`persist_failure_rolls_back_state_and_emits_no_event`、`local_writes_preserve_old_preferences_and_existing_sync_state` 与既有日志级别测试；`test_evidence.json` 登记这些函数；保留现有 `Cloud notify removal regressions` 与 mobile 精确过滤。
- 同时修复托管 CI 的 nextest 并发 flake：`native/engine/src/auto_probe.rs::closed_port` 不再绑定后释放临时端口（并发进程可复用导致直连意外成功），改用保留端口；仅测试夹具变化，不改自动探测产品逻辑。
- 已执行结果：`64e25289f` 与后续清理提交 `49de00836` 的 Local Check 七项均全部成功（Static、Rust compile、Rust tests、P04 contract、GPUI、Web SPA、Browser extension）；C2 与 SyncService 本地包装清理均已验证。
- 未覆盖/仍待后续：真实 Windows/macOS 桌面图标应用、托盘可见可听效果和真实 `fluxdownd` 双进程未在本次本地执行；同步服务仍承担真实云端同步调用（`mark_local` 同步键、`run`/`sync_once` 等，本轮只抽本地写入，不删除同步目录/协议）；本机未执行编译、测试、格式化；G12/G13/G14 未关闭。

## 06-1 第③组 C3 验证记录

- `web/src/lib/rpc/methods/agent.ts` 删除 `sync` 方法对象及 `SYNC_BULK_TIMEOUT_MS`；`web/src/lib/rpc/protocol/method.ts` 删除 14 个 `AGENT_SYNC_*` 常量与 `CAPABILITY_AGENT_SYNC`；`protocol/{agent,event,params}.ts` 删除 `SyncStatusDto` / 范围 / 待处理 / 历史 / 批量操作 DTO、参数与 `syncChanged` 事件，`AgentSnapshot` 不再要求 `sync`；`apply.ts` 删除 `syncChanged` 分支，`normalize.ts` 忽略旧快照的 `sync` 字段。
- 删除 Web 专属同步实现：`web/src/lib/syncData.ts`、`syncMember.ts` 及测试；账户页 `CloudFeaturesCard` 仅保留多设备在线数，`AccountMenu` 移除配置同步开关/状态；`settings/kit/SyncRowMark.tsx`、设置行 `syncKey` 标记、`PluginSyncToggles.tsx`、插件同步待授权置顶/提示、RSS 订阅徽标/草稿行、Webhook 端点徽标/草稿行均移除。
- 设置写回去云同步：`settings/kit/writeStore.ts` 移除 `SYNCED_PREF_KEYS` / `DAEMON_SYNC_KEYS` / `daemonSyncKey` / `prefSyncKey`，daemon 键统一 `daemon.config.patch`，偏好统一 `agent.preferences.patch({ sync: false })`；`lib/configList.ts` 移除 `syncKey` 分叉，代理规则与 BT 规则列表仍保留本地读写；未改用户自建 Webhook、分页、任务刷新、LAN 设备、鉴权和后端 Rust 定义。
- 测试更新：`web/src/lib/rpc/normalize.test.ts` 增加旧快照含 `sync` 字段被忽略、新快照无字段也可归一化；`web/src/lib/rpc/client.test.ts` 改用 `preferencesChanged` 验证事件帧批处理；`web/src/lib/rpc/apply.test.ts`、`btGuard.test.ts` 去除同步字段/事件假设；`web/src/lib/rpc/protocol/syncV2.test.ts` 保留 Rust 方法/DTO 约束并新增 Web 方法表不得含 `agent.sync.*` 断言；`settings/kit/writeStore.test.ts` 仅保留本地覆盖逻辑。
- `scripts/local/web/assistant_browser_check.mjs`：`clean` 新快照不再带 `sync`，`legacy` 旧快照带旧 `sync` 和旧布局；新增 `agent.sync.*` 观察计数与独立 control 2 条；保留 clean/legacy、Ctrl+K/Meta+K、真实新建（仅一次 `createMany`、旧行保留/新行增加、弹窗关闭）及助手/云通知零调用；新增设置页真实切换本地偏好、`preferences.values` 落盘、刷新后保留、返回任务列表并验证行仍在，且同步/云通知零 RPC。
- `scripts/local/contracts/verify_contracts.py` 增加仅 Web 的 `agent.sync.` 客户端方法表禁止项及 `--self-test` 反例，保留 Rust / Kotlin / Swift 的既有方法和 assistant/cloudNotify 约束。
- 已执行结果：`490fd0e44` 的 Web 测试/类型检查先暴露 `syncV2.test.ts` 未使用 helper，随后 `cbb71c2fe` 移除未使用 `rustVariants` 与 `lowerFirst`；`cbb71c2fe` 的 Local Check 七项全部成功（含 `Web SPA lint, test and build` 的 `bun test`、`tsc -b && vite build`、clean/legacy 浏览器检查，以及 `P04 contract fixtures and static checks`）。
- 未覆盖/仍待后续：共享 i18n 的 `sync*` 文案键仍被 GPUI/mobile 使用而保留；后端 Rust `agent.sync.*` 定义与移动端/GPUI 同步客户端保留（G12/G13 后续）；真实浏览器只在 GitHub 托管 Actions 执行；无本地编译/测试/格式化；G12/G13/G14 未关闭。

## 06-1 第③组 C4 验证记录

- `crates/settings/src/store.rs`：移除 `sync_members` / `sync` 字段、`sync_status()`、`mod sync` 与 `catalog_key`；`pending_prefs` / `inflight_prefs` 改为本地 `BTreeMap<String, Value>`；`set_daemon` 统一写 `daemon.config.patch`，`set_pref` 统一写 `agent.preferences.patch({ sync: false })`；删除 `preference_is_synced` / `daemon_string_to_json` 与同步路由分支。删除 `store/sync.rs`、`sections/sync_mark.rs`、`sections/webhook_sync.rs`；`sections/mod.rs`、`appearance.rs`、`proxy.rs` 移除行内云标记包装；`ui.rs` 删除 `SyncMark` / `Control::Synced` / 云标记按钮；`sections/webhook.rs` 移除同步徽标、草稿和范围拉取。
- `crates/account/src`：删除 `sync_scope.rs`、`sync_view.rs`（含 `editor/history/pending`）与 `dialogs/sync.rs`；`AccountController` 移除 `sync` 状态/事件/`sync_status`；`AccountView` 移除范围视图、同步 ticker、`sync_now`；`rail.rs` 移除配置同步开关；`pages/cloud_features.rs` 仅保留多设备在线状态行；`errors.rs` 移除同步专用错误上下文与 `sync_reason_key`；`AccountCommand::Sync` 及 `crates/app/src/account_port.rs` 对应分支删除。
- `crates/extensions/src`：删除 `components/plugin_sync.rs`、`pages/sync_consent.rs`；`components/plugin_detail.rs` 移除插件同步开关/状态字段/加载与请求；`pages/plugins.rs` 移除同步待授权置顶、提示点和 `ensure_sync_consent`；`controller.rs` 移除 `sync` 状态/事件/`sync_status`。
- `crates/rss/src`：删除 `sync.rs` 与 `lib.rs` `mod sync`；`controller.rs` 移除 `SyncProjection`/`SyncChanged`；`view.rs` 移除同步范围拉取、同步徽标、草稿行与凭据补填提交；保留 RSS 订阅、条目与任务动作。
- `mobile/Android/app/src/main`：删除 `SyncRowMarks.kt`、`SyncCollectionMarks.kt`、`SyncScopeModel.kt`、`SyncScopeSection.kt`、`SyncScopeSheets.kt`；`AccountPage.kt` 移除同步状态/开关/范围/版本提示/搜索入口，`AccountApi.kt` 移除全部 `agent.sync.*` 客户端方法，`SettingsRows.kt` 移除行内云标 plumbing，`RssScreen.kt` / `WebhookPage.kt` 移除同步草稿与徽标，`AccountText.kt` 移除同步专用文案函数；保留账户登录/设备/LAN、设置读写、RSS/Webhook 与任务功能。
- `mobile/FluxDown/FluxDown`：删除 `SyncMarks.swift`、`SyncScopeModel.swift`、`SyncScopeViews.swift`；`AppContainer`/`AgentSections`/`AgentAPI` 移除同步范围模型、分区读取与 `agent.sync.*` 方法；`AccountCloudFeatures.swift` 仅保留多设备协同；`AccountPage`、`ExtensionsPage`、`WebhookPage`、`RssScreen`、`RssFeedRow`、`SettingsComponents`、`AppearancePage` 移除同步入口、草稿/徽标/云标；`ConfigEditor`/`ContainerDaemonConfigPort` 不再探测同步范围树，本地设置写入保留。
- 新增/调整验证：`crates/settings/src/store.rs::local_settings_writes_do_not_route_through_cloud_sync` 断言本地 daemon/偏好写回分别调用 `daemon.config.patch` 与 `agent.preferences.patch({sync:false})` 且无 `agent.sync.*` 请求；`.github/workflows/local-check.yml` 的 `GPUI local settings sync removal regression` 精确运行该测试；`scripts/local/contracts/test_evidence.json` 登记该测试；`scripts/local/contracts/verify_contracts.py` 新增 `check_gpui_sync_removed` 与 `check_mobile_sync_removed`，要求 GPUI/mobile 已删同步 UI 文件不存在、应用源码不再含旧同步入口标记，并保留服务器/其他客户端方法表约束。
- 保留：本地设置编辑、导入导出、主题/代理/图标、下载列表、任务创建、用户自建服务；`crates/settings` 的本地配置校验/覆盖回滚/写回泵与 `sync_theme_library` 等与云同步无关逻辑未删。
- 未覆盖/仍留后续：`native/mobile/src/sections.rs` 的 `AGENT_SYNC`/`Section::AgentSync`、Android core `HostMethod.kt`/`HostSections.kt`/`Sync.kt` 与 iOS FluxKit `Methods.swift`/`HostSections.swift`/`Sync.swift`/`SyncScope.swift` 的协议 DTO/方法表/快照字段仍保留给 C5/C6，未删公共类型；Android/iOS 应用未在本机或当前 Actions 中实际编译/交互验证，必须单列；真实 GPUI/mobile UI 交互仍未在 Actions 覆盖。G12/G13/G14 未关闭。
- CI 修复：`ddc9d6476` 的 `cargo fmt --all --check` 暴露 7 个 Rust 文件的排版差异，`crates/account` 编译暴露 `pages/devices.rs::reason_key` 仍传已移除的 `ErrorContext` 参数、`rail.rs` 残留未使用 `Disableable`；`28c54bf04` 修正后新 GPUI 回归步骤因 `--exact` 选择器缺少模块路径导致 0 tests，现改为 `store::tests::local_settings_writes_do_not_route_through_cloud_sync -- --exact`，当前修复提交待同 SHA GitHub Actions 验证。本机未运行编译、测试、格式化。G12/G13/G14 未关闭。

## 缺口

| 编号 | 缺口 | 现状与依据 | 需要的动作 |
|---|---|---|---|
| G1 | `previous_tag` / `previous_commit` 为 `null` | 本克隆 `git tag -l` 仅有 `v0.6.14`；不猜值 | 维护者提供官方上一版 tag/commit 或同步 tags 后回填 |
| G2 | 构建期外部 git 依赖未确认公开/许可/等价来源 | `Cargo.toml:60,62,66`、`Cargo.lock` 中 12 条 `source = "git+…"` 指向 `zerx-lab/rqbit@7910c145…` 与 `zerx-lab/librqbit-utp@f6d50980…`，`.github/scripts/verify_librqbit.py:17` 硬编码该前缀；本机禁网 | 要求公开可校验、许可允许的等价来源或明确登记缺口；禁止用官方成品/预编译二进制替代 |
| G3 | 本地化脚手架此前未建立 | P00 时「未发现」 | P01 已建立 |
| G4 | 上游 `release.yml` 的 `-` 预览版规则曾与 `-local` 冲突 | 上游工作流已删除（原文见官方标签历史）；本地 `version.py` 负责 `-local` 派生与 baseline 原版值 | 后续如新增发布流水线须继续遵守；断言交 CI 验证 |
| G5 | 需拍板范围项 | ① BT 防吸血本地检测保留范围；② 默认社区订阅 URL；③ `flux_down.exe` 已按 P03 要求保留（兼容启动器）；④ PAC 与 `plugins` feature 拆分；⑤ Docker 镜像名/非 root 目录（P10） | 由用户明确后改源码/工作流 |
| G6 | 无 Actions 证据 | 本机不能运行任何工作流 | 维护者启用 Actions 并触发后按对应 SHA 回填；之前一律「待 CI 验证」 |
| G7 | Docker arm64 原生机可用性 | `local-build.yml` 使用 `ubuntu-24.04-arm` 原生 runner；不可用时文档给出 Buildx+QEMU `--emulated` 回退步骤（须审阅后改） | 首次运行 `Local Build` 确认 runner 可用；如不可用按 `CI.md` §3 回退并记录未覆盖项 |
| G8 | baseline 运行时验证有限 | baseline 不在 CI 启动桌面/agent/daemon（原版可能主动联网、无桌面会话）；只做文件/PE/版本资源/`fluxdown_nmh --version` 检查 | 如需真实运行时验证，使用禁外网隔离环境；在报告中列明跳过项 |
| G9 | P04 合同测试缺口 | 公网 P2P/真实账号/遥测/真实公网 HLS/DASH 不覆盖；无独立 `fluxdown-agent --server`/`fluxdownd` 双进程黑盒；`outbound_guard.py` 仅 static 自检、未包裹全部测试进程；Windows/macOS 运行时外联观测仅 mock/静态。`/mcp` 负向测试已由 P05 补齐 | 按 `CONTRACTS.md` §6 补强 |
| G10 | P05 生成翻译与锁文件残留 | `website-v2/src/i18n/locales/*` 的 15 个非 en/zh 翻译 JSON、`assets/i18n` 的非 en/zh 语言与 `i18n/source-lock.json`/`i18n/website-lock.json` 仍保留旧 MCP 文案键（本机禁止运行 i18n 生成器；产品 UI 已无 MCP 开关/地址行，源码消息 en/zh 已清理） | 由维护者在可运行 i18n 工具的环境重生成翻译与锁文件，并补 `i18n` 相关 CI 检查 |
| G11 | P06 剩余后台外联边界 | 本机无法运行实际网络尝试观测；`sniff_rules`/`plugin_revocation`/`private_plugin`/云账号/AI/插件链及 update 手动检查仍待后续阶段；`native/agent/src/update` 官方端点仍在且 `outbound_baseline` 保留 update 锚点 | 由后续阶段删除并在 CI 用 outbound_guard/隔离网络验证；本阶段已移除 analytics/CDN/BT 云 worker、CDN 采样/待发数据与官方自动订阅默认值，并移除 update 自动/静默启动 |
| G12 | P07 云账号/AI 主体移除未完成 | 06-2 A1–C3 已移除云账号登录/注册/设备/资料/套餐/推荐/云主题/云配置与云认证装配，AI 助手产品入口已移除；V1 补齐 49 项历史 wire 计数、注册表/能力缺席与过期旧会话验证；U1 已删除 GPUI 更新窗口 ID、引擎旧 `auto_check_update` 默认并补旧偏好零调用/关于页验证；U2 已删除官方更新服务/网络/安装模块、`UpdateStatusDto`/`UpdateChanged`/`AgentSnapshot.update` 与旧更新 RPC 固定负例，保留本地重启；BT 云名单/证据上报（daemon/engine/Web 云配置）仍在，插件宿主/资源/i18n 余项属 G13/G14；G12 不关闭 | 后续删除 BT 云上报/配置并补 CI 隔离网络证据；G13/G14 余项按各自计划，不据此批量关闭 G12；不恢复已移除云功能 |
| G13 | P08 插件链与媒体工具内建化未实施 | P08 A 已实现可信路径解析、旧托管拒绝、符号链接逃逸拒绝、状态/执行一致性及缺失工具测试，并预留 `BundledToolTrust` 清单接口（当前为空，不伪造摘要）；P08 B 03-2 已实现真实 `create_tasks_batch` 入队；03-3 已新增共享协议与 daemon RPC；03-4 已修复预览解析绕过代理/站点规则的问题并补测试；GPUI/Web 界面、RPC 取消、插件 resolve 全部重试语义和 P08 C 清单仍在；`native/engine/src/plugin/**`、`crates/plugin_ui`、插件 RPC/UI/SDK/示例仍在（P08 审计见 `localization/P08-AUDIT.md`） | 接入 GPUI/Web 界面显式入口与 RPC 取消并补齐重试/出口语义，再完成 P08 C 固定版本/摘要清单与插件链删除 |
| G14 | P09 UI/资源/本地方案未实施 | 本轮只完成只读审计并新增 `localization/P09-AUDIT.md`；云/AI/插件/更新/Cdn 等 UI 入口、共享 i18n、扩展分享、NMH 云嗅探规则、品牌 `FluxDown Local`、本地扩展 ID 与按需注册尚未改造 | 先落本地嗅探规则快照和品牌/ID/注册表清单，再分层删除 UI 入口与文案，补两个扩展 manifest/桥接、Web 无远程静态资源与关键交互验证 |

## 待验证项（交 CI；当前均待 CI 验证）

- Local Check：`static`（含 `check_workflows.py` 解析新矩阵/新脚本、`check_build_scripts.py`、`check_locks.py`、`check_local_rules.py`、`version.py`、`cargo fmt --check`）、`rust-core`、`rust-tests`、`gpui-check`、`web`、`extension`。
- Local Build `full`：`resolve` → `preflight` → `check` → `source` / `windows-portable` / `docker(amd64,arm64)` / `extension` → `acceptance` 全部通过；校验 ZIP/PE/版本资源/解压副本、Docker 架构/镜像/`docker save`/compose、扩展 manifest 版本、源码包内容与各包 SHA256SUMS/报告字段。
- Local Build `baseline`（手动）：同样构建真实原版版本产物，报告/摘要显著标注原版对照；不得当作本地化成品。
- Local Maintenance：`lock`/`format`/`generated` 的允许路径审查、`changes.patch`/`base-sha.txt`/`changes-summary.txt` 与无改动说明。
- 依赖：`cargo check --locked`、`verify_librqbit.py`（按 G2 结论更新后）。

## 已确认的基线事实索引（详见 BASELINE.md）

- 分支 `local`、HEAD `66fb030eeb7bc819a00c0f6ac1a049365d6f1e86`、`v0.6.14` 指向同一提交。
- 数据库 `flux_down.db`（+`-wal`/`-shm`），配置表 `config(key, value)`；`/jsonrpc` 36 方法/6 通知；`PROTOCOL_VERSION=36`、`MIN_PROTOCOL_VERSION=19`、`APP_VERSION` 读 `FLUXDOWN_APP_VERSION`。
- 便携判定：`portable` 标记与 `portable_data`（`native/engine/src/data_dir.rs`）。
