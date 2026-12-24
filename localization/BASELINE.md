# FluxDown-Local 基线（BASELINE）

本文件记录上游原版在选定官方标签上的可构建路径、功能、外联、现有测试、真实 RPC 合同与依赖边界。
每条尽量给「路径 / 函数或符号 / 配置键」；未验证内容标「未确认」或「待 CI 验证」。

## 1. 上游来源与基线（已确认）

- `upstream_repo`、`tag`、`commit`、`previous_tag`、`previous_commit`：见 `UPSTREAM.json`。
  - `tag = v0.6.14`；其指向的提交为 `66fb030eeb7bc819a00c0f6ac1a049365d6f1e86`（`git rev-list -n1 v0.6.14`；`v0.6.14` 本身是附注标签对象 `e2d3bb29effd20b122fc603e9d19450feff748ed`，`git cat-file -t v0.6.14` = `tag`）。
  - `previous_tag` / `previous_commit` 为 `null`：本克隆 `git tag -l` 仅有 `v0.6.14`，无法从 Git 得出更早官方标签；不猜值（见 `PROGRESS.md` G1）。
- 本地分支 `local`，基准提交与官方 tag 相同；工作区干净（P00/P01 只读 Git 查询）。
- 仓库根许可证：`LICENSE` = GNU Affero General Public License v3（AGPL-3.0）。上游版权与许可证必须保留；`third_party/*/LICENSE*` 保留各自许可。
- 说明：本标签内未发现「仅文档存在而源码缺失」的功能模块；后续以源码为准，`.omp/knowledge/*` 只作索引。

## 2. 原版可构建路径与命令顺序

### 2.1 Windows 桌面/Agent/Daemon/NMH（`release.yml::build-windows`，已确认）

1. 检出源码（`actions/checkout@v4`，`ref: needs.changes.outputs.source`）；安装 Rust stable 工具链与目标 target（上游 matrix：`x86_64-pc-windows-msvc`、`aarch64-pc-windows-msvc`）。
2. `cargo build --locked --release --target <target> -p fluxdown_ui_app -p fluxdown_agent -p fluxdown_daemon -p fluxdown_nmh --features fluxdown_agent/desktop --bins`
   - 注入：`FLUXDOWN_APP_VERSION`；可选 `FLUXCLOUD_BASE_URL`；`FLUXDOWN_ANALYTICS_APP_KEY`（本地版需移除后两者与统计键）。
   - 该步上游用 `pwsh`（`openssl-src` 需 Strawberry Perl）；本地版工作流改为 bash + Python。
3. 暂存：把 `fluxdown-desktop.exe`、`fluxdown-agent.exe`、`fluxdownd.exe`、`fluxdown_nmh.exe` 复制到 `build\gpui\windows-<arch>`；用 `vswhere.exe` 定位 MSVC CRT，复制 `msvcp140*.dll`、`vcruntime140*.dll` 并断言 `msvcp140.dll`、`vcruntime140.dll` 存在。
4. 安装 Inno Setup（`choco install innosetup`，自动下载），复制 `installer\windows\ChineseSimplified.isl`，`iscc ... installer\windows\setup.iss` 生成安装器（**本地版不制作**）。
5. 便携包：复制暂存目录；在包根创建零字节文件 `portable`；复制 `flux_down.exe`（`crates/app/src/legacy_launcher.rs` 旧 Flutter 更新器转发器，仅便携包）；压缩为 `FluxDown-<version>-windows-<arch>-portable.zip`。
6. 上传 artifact；`upload-app` 再经 `release-upload` 写 `SHA256SUMS-app.txt` 完成哨兵并同步 OSS。

### 2.2 Docker 多架构服务（`docker/server.Dockerfile`，已确认）

- 构建上下文 = 仓库根（`.dockerignore` 白名单）。
- 阶段：`web`（`oven/bun:1`，`bun install --frozen-lockfile` + `bun run build`；复制 `assets/i18n`、`assets/icon-packs`、`assets/flags`、`website-v2/src/lib/gpui-theme`）→ `server-src`（`rust:1-bookworm`，COPY `Cargo.toml`、`Cargo.lock`、`.cargo/`、`native/`、`crates/`、`scripts/desktop-dev/`、`third_party/`、`assets/logo/`；`COPY --from=web /src/web/dist /webroot`；`FLUXDOWN_EMBED_WEBROOT=/webroot`；`ARG FLUXDOWN_ANALYTICS_APP_KEY`、`FLUXDOWN_APP_VERSION`、`FLUXCLOUD_BASE_URL`）→ `server`（按 `TARGETARCH` 交叉编译 `cargo build --release --locked -p fluxdown_agent --features web-ui` 与 `-p fluxdown_daemon`）→ 运行层 `debian:bookworm-slim` + `ca-certificates curl tini xz-utils`。
- 运行层：`/app/fluxdown-agent` 与 `/app/fluxdownd` 同目录；`ENTRYPOINT ["/usr/bin/tini","--","/app/fluxdown-agent","--server"]`；`ENV FLUXDOWN_BIND=[::]:17800 FLUXDOWN_DATA_DIR=/data FLUXDOWN_INSTALL_SOURCE=docker MIMALLOC_PURGE_DELAY=0`；`VOLUME /data`；`HEALTHCHECK` 请求本机 `/ping`。
- 发布：`release.yml::build-server-docker` 使用 `docker/build-push-action@v6`，`platforms: linux/amd64,linux/arm64`，镜像名 `ghcr.io/${{ github.repository_owner }}/fluxdown-server`，tag：`${VERSION}` 与（仅最高稳定版）`latest`；演练按 digest 推送、晋升仅重打 tag。
- 本地版要求：必须由此 Dockerfile 从本仓源码构建，不拉官方镜像改 tag；`-local` 标签规则见 `POLICY.md` §5 与 `PROGRESS.md` G4。

### 2.3 浏览器扩展（`release.yml::build-extension`、`fluxDown/package.json`，已确认）

- `npm ci` → 用 `sed` 把 `fluxDown/package.json` 的 `version` 改成发布版本 → `WXT_HIDE_BUILTIN_RULES=1 npm run build`（`wxt build`）→ `npm run build:firefox`（`wxt build --browser firefox`）→ `zip -r ... chrome-mv3/`。
- 上游稳定版还会：`web-ext sign --channel=listed` / `--channel=unlisted`（AMO，Firefox 版本变为 `X.Y.Z.1`）、Chrome Web Store 上传发布、Edge Add-ons 上传发布（本地版流水线不使用这些发布步骤）。
- 本地检查入口：`fluxDown/package.json` 的 `test`（`bun test`）、`typecheck`（`wxt prepare && tsc --noEmit`）；`ci.yml::extension` 还跑根目录 `bun test scripts/sniff-rules`。
- 扩展协议：`browser.runtime.connectNative`（`fluxDown/background/host.ts`）；`wxt.config.ts` 定义清单与 `gecko.id`。

### 2.4 Web SPA 与内嵌（已确认）

- `cd web && bun install --frozen-lockfile && bun run build`（`tsc -b && vite build`）产出 `web/dist`。
- `fluxdown_agent` 的 `web-ui` feature 在构建期用 `FLUXDOWN_EMBED_WEBROOT`（缺省 `web/dist`）把整个目录 `include_bytes!` 内嵌（`native/agent/src/web_assets.rs`、`native/agent/build.rs`）。
- Vite 别名跨目录引用 `assets/i18n`、`assets/icon-packs`、`assets/flags`、`website-v2/src/lib/gpui-theme`（Docker 上下文已复制）。

### 2.5 资源生成与传统入口（已确认）

- `bun scripts/gen_icons.ts`：由 `assets/logo/fluxdown_logo.svg` 生成 `assets/logo/**`、Android `mipmap-*`、iOS `LaunchMark`、`fluxDown/public/icon`、`website-v2/public`；依赖 `sharp`（`scripts/package.json`）。**流水线不调用，生成物已入库**。
- `bun scripts/gen_icon_packs.ts`：生成/更新 `assets/icon-packs/*.json`，会从上游 npm/GitHub 下载图标集；**流水线不调用，产物已入库**。
- 补丁漂移：`python3 scripts/vendor-patches.py check <name>`（`third_party/patches/*/`）；路径过滤自检 `python3 .github/scripts/check_ci_paths.py`；librqbit 来源校验 `python3 .github/scripts/verify_librqbit.py`；插件桌面类型漂移检查 `cargo run -p fluxdown_ui_plugin_ui --example gen_plugin_typings -- --check packages/plugin-sdk/types/desktop.d.ts`。

### 2.6 CI 入口（`ci.yml`，已确认）

- 触发器：`push[main]`、`pull_request`、`workflow_dispatch`。
- Job：`changes`（paths-filter）、`ci-paths`、`rust-lint`（`cargo fmt --check`、`cargo clippy --workspace --all-targets -- -D warnings`、类型/补丁/librqbit/发布对齐 `cargo check`）、`windows-tls`、`windows-rust`（`windows-latest` clippy + nextest，`--features fluxdown_agent/desktop`）、`rust-test`（矩阵：engine、engine-plugins、core、agent、mobile、gpui）、`web`、`website-v2`、`plugin-sdk`、`extension`、`android`、`ios-core`、`docker-context`（`docker/server.Dockerfile` `target: server-check`）。
- 本地版注意：`changes` 过滤列表当前不含 `localization/**` 等新路径，后续阶段需同步并让 `check_ci_paths.py` 通过。

## 3. 原版功能概览（已确认）

- 引擎 `native/engine`（`fluxdown_engine`）：HTTP/HTTPS 多段、FTP、HLS、DASH、BitTorrent（librqbit fork）、eD2K/Kad、RSS、Webhook、代理规则/PAC、站点凭据/UA/请求头、任务队列/组、分类目录、站点/工具组件管理等。
- 协议层 `native/protocol`：传输无关 wire、`ALL_METHODS`、握手与双向认证、端点在数据目录的文件契约（`local_service.rs`）。
- API `native/api`：`/ping`、`/download`、`/download/batch`、`/jsonrpc`（HTTP POST + WS）、`/api/v1/*`、`/mcp`、`/api/v1/openapi.json`。
- 宿主：`native/daemon`（`fluxdownd`，纯下载核心）、`native/agent`（`fluxdown-agent`，UI Gateway + 云能力，本 Fork 需删云能力）、`native/nmh`（浏览器中继）、`native/cli`（`fluxdown`）、`native/mobile`（Android/iOS 核心）、`native/link`（局域网直连）、`native/logfile`、`native/offline_worker`（FluxCloud 离线节点，属需删除范围）。
- 客户端：`crates/*`（GPUI 桌面，`crates/app` 为入口）、`web/`（React Web SPA）、`fluxDown/`（WXT 扩展）、`mobile/Android`、`mobile/FluxDown`、`userscript/fluxdown.user.js`、`packages/plugin-sdk`、`examples/plugins`。

## 4. 数据与文件（摘要；逐项见 `WINDOWS-FILES.md`）

- 数据根解析：`native/engine/src/data_dir.rs::resolve_data_dir`（`FLUXDOWN_DATA_DIR` → Windows 便携 `portable` 标记 ⇒ `<exe>/portable_data` → `%LOCALAPPDATA%\FluxDown` → `%APPDATA%\FluxDown` → exe 目录；Linux `$XDG_DATA_HOME/fluxdown`；macOS `~/Library/Application Support/fluxdown`；Android 应用私有目录）。
- Agent 数据目录：`native/agent/src/runtime.rs::resolve_agent_data_dir`（`FLUXDOWN_AGENT_DATA_DIR` → `FLUXDOWN_DATA_DIR/agent` → Windows 便携 `portable_data/agent` → `ProjectDirs::from("dev","zerx","FluxDown").data_dir()/agent`）；daemon/引擎目录由 `runtime.rs::engine_data_dir` 镜像 `data_dir.rs` 的规则。
- 数据库：`<data>/flux_down.db`（+ `-wal`、`-shm`），独占租约 `<data>/engine.lock`（`native/engine/src/db.rs::open_exclusive`）；表清单在 `db.rs` 的 `SQLITE_SCHEMA` / `POSTGRES_SCHEMA`（含 `config`、`tasks`、`queues`、`rss_sources`、`webhook_deliveries`、`plugin_audit`、`bt_guard_*`、`task_activity` 等）；`add_column_if_missing` 幂等迁移。
- 配置表：`config(key TEXT, value TEXT)`；键目录唯一来源 `native/protocol/src/daemon_config.rs::DAEMON_CONFIG_FIELDS`；默认值播种 `native/engine/src/db.rs::init_default_config`。**明文凭据**：`proxy_username`/`proxy_password`、`site_auth_credentials`（`native/engine/src/site_auth.rs::SITE_AUTH_CONFIG_KEY`）、`local_server_token` 等。
- 状态文件：`agent-state.json`、`agent.token`、`gateway-endpoint.json`、`agent-startup-failure.json`、`daemon.token`、`daemon-endpoint.json`、`daemon.lock`、`agent.lock`、`nmh/endpoint.json`、`nmh/com.fluxdown.nmh*.json`、`logs/`、`diagnostic-logs/` 等（见 `WINDOWS-FILES.md`）。
- **未发现**：当前代码写入/读取独立 `settings.json`（仅旧迁移与旧 `cloud_device_id` 读取）；Windows Credential Manager / DPAPI / keyring 存储（全仓未检出）；Git LFS 或子模块（`.gitattributes` 无 `filter=lfs`，无 `.gitmodules`）。

## 5. 共享依赖与拆分要点（已确认）

- **FFmpeg（保留）**：`native/engine/src/components/{ffmpeg.rs,mod.rs,segmented.rs,windows_path.rs}`、`native/engine/src/media_output.rs`、`native/engine/src/dash_downloader.rs`、`native/engine/src/download_manager.rs`（`resolve_ffmpeg`）；与插件唯一耦合是 `native/engine/src/plugin/bridge.rs` 的 `flux.ffmpeg`/`flux.ffprobe` 桥和 `plugin/dependencies.rs`。托管路径 `<data>/bin/ffmpeg[.exe]`、`ffprobe[.exe]`（`managed_ffmpeg_path` 等），下载源常量在 `components/ffmpeg.rs`（可经 `component_mirror_base` 改写，`components/mod.rs::CONFIG_COMPONENT_MIRROR_BASE`）。注意 `component_mirror_base` 同时被插件市场复用，拆分时归组件专用。
- **yt-dlp（仅插件使用）**：`native/engine/src/components/ytdlp.rs` 的 `resolve_ytdlp` / `ytdlp_status` / `install_ytdlp` 的唯一调用者是 `plugin/bridge.rs` 与 `plugin/dependencies.rs`；下载/媒体合并不使用它（`media_output.rs` 只调用 ffmpeg）。删插件后该组件无调用方；其配置键 `component.ytdlp.path`（`daemon_config.rs`）与托管文件 `<data>/bin/yt-dlp[.exe]` 应一并处理。
- **PAC 与 `plugins` feature 耦合**：`native/engine/src/pac_js.rs` 文件头 `#![cfg(feature = "plugins")]`；`pac.rs`、`pac_route.rs`、`protocol_proxy.rs` 中 PAC 脚本执行受 `plugins` 门控。删插件 feature 前必须先把 PAC 拆为独立 feature/模块（否则会连带删除代理能力）。
- **CDN `NodePool` 与本地多路径**：`native/engine/src/cdn/node_pool.rs` 同时服务本地多路径调度（`segment_coordinator.rs`、`segment_coordinator/multipath.rs`、`multi_nic.rs`、`path_scheduler.rs`、`auto_proxy.rs`）；要删除的是云端配置/节点下发与采样上报（`cdn/telemetry.rs`、`CdnWorker`、`cdn_crowd_enabled`、`cdn_max_nodes`、`daemon.cdnConfig.apply`、`daemon.cdnReports.*`），不是整目录。
- **统一出口**：`native/engine/src/egress.rs`、`native/agent/src/egress.rs`（经 `daemon.egress.plan`）；`egress.rs` 内有 `#[cfg(feature = "plugins")]` 的插件改写分支，拆插件时保留统一出口本体。
- **插件运行时依赖**：`native/engine/Cargo.toml` 的 `plugins = ["dep:rquickjs","dep:zip","dep:ed25519-dalek","dep:file-format"]`；`rquickjs` 为 `quickjs-jit 0.14.1`（与 `third_party/gpui-shell` 的 quickjs 同源）；`native/daemon/Cargo.toml` 默认 `default = ["plugins","components","bt","ed2k"]`。`crates/app` 依赖 `fluxdown_ui_plugin_ui`、`gpui-shell`（插件视图）；`crates/theme` 中的 `register_root_plugin` 是 GPUI 自身 API，不是第三方插件。
- **BT 防吸血**：`native/engine/src/bt_guard/{guard,policy,layers,rules,model,store,bitset,ip,ranges,config,events,host,filter_file,filter_fetch,cloud}.rs` 与表 `bt_guard_entries/strikes/ledger/events/cloud_meta`；`native/agent/src/bt_guard/**` 只做云名单拉取与证据上报（`BtGuardWorker`、ed25519 验签 `keys.rs`、缓存 `bt_guard/cloud.json`）。`bt_guard_filter_urls` 为用户指定过滤源；保留范围待拍板（G5）。
- **数据库/迁移**：便携迁移与 DB 迁移在 `native/engine/src/data_dir.rs`（`migrate_portable_data`、`migrate_db_group`、`backup_fresh_db`）与 `native/engine/src/db.rs`；agent 旧状态迁移在 `native/agent/src/runtime.rs::migrate_legacy_agent_state`、`native/agent/src/link.rs::migrate_legacy_state`。

## 6. 现有测试地图

- **API（`native/api`）**：`native/api/src/tests.rs`（HTTP/WS 集成测试集合）；内联单测在 `native/api/src/aria2.rs`、`jsonrpc.rs`、`jsonrpc_ws.rs`、`mcp.rs`、`auth.rs`、`takeover.rs`、`openapi.rs`、`server.rs`。
  - JSON-RPC/WS 关键用例（`tests.rs`）：`jsonrpc_add_uri_creates_task_and_returns_gid`、`jsonrpc_token_param_prefix_authenticates`、`jsonrpc_wrong_token_param_returns_unauthorized`、`jsonrpc_batch_array_returns_equal_length_results`、`jsonrpc_system_multicall_wraps_success_in_single_element_array`、`jsonrpc_unknown_method_returns_code_1_no_such_method`、`jsonrpc_non_json_body_returns_dash32700`、`jsonrpc_list_methods_returns_all_36_without_token`、`ws_upgrade_rejected_when_jsonrpc_disabled`、`ws_upgrade_succeeds_when_jsonrpc_enabled`、`ws_bidirectional_rpc_matches_http_behavior`、`ws_text_frame_auth_only_trusts_params_token_not_any_header`、`ws_notification_frame_matches_aria2_wire_format_exactly`、`ws_notification_covers_multiple_kinds_with_correct_method_names`、`ws_notification_broadcasts_to_every_connected_session`、`ws_without_task_events_still_allows_bidirectional_rpc`、`ws_close_frame_from_client_does_not_hang_server`、`ws_session_closes_when_jsonrpc_switch_turned_off`、`ws_session_closes_when_token_rotates`、`jsonrpc_post_with_cross_site_origin_is_rejected_by_default`、`jsonrpc_post_allows_extension_same_origin_and_originless`、`cors_allow_all_lets_cross_site_origin_through`、`loopback_listener_rejects_foreign_host_header`、`require_token_rejects_takeover_and_jsonrpc_until_a_token_exists`。
  - 管理 REST 用例：`management_api_returns_403_when_token_unset`、`management_api_accepts_bearer_or_x_fluxdown_token_header`、`list_tasks_returns_camel_case_json_from_host`、`create_task_returns_task_id_from_host`、`delete_task_passes_delete_files_flag_to_host`、`pause_continue_single_task_by_id`、`pause_continue_all_static_route_not_swallowed_by_id_route`、`rename_task_maps_engine_error_codes_to_status_and_passes_message_through`、`change_task_url_*`、`group_*`、`rss_validate_static_route_not_swallowed_by_id_route`、`openapi_spec_served_without_token_when_management_enabled`。
  - 接管/其他：`download_without_client_header_returns_403`、`download_with_client_header_submits_without_token`、`download_wrong_token_returns_401`、`download_batch_joins_urls_and_submits`、`takeover_disabled_returns_404_but_ping_still_ok`、`runtime_switches_hot_toggle_routes_and_cors_without_rebinding`。
- **协议（`native/protocol`）**：`native/protocol/tests/protocol/main.rs` + 模块（`method_literals.rs`、`error_literals.rs`、`bt_guard_wire.rs`、`selection_wire.rs`、`legacy_api_dto_wire.rs`、`legacy_server_wire.rs`、`agent_wire_safety.rs`、`private_plugin_wire.rs`、`plugin_view_fixtures.rs`）。
- **Daemon（`native/daemon`）**：`native/daemon/tests/daemon/{main.rs,process_contract.rs,embedded_run.rs}` 与 `native/daemon/src/service.rs`、`actor.rs` 内联单测。
- **Agent（`native/agent`）**：`native/agent/tests/local_stack_recovery.rs`（标记 `#[ignore]` 的本地栈用例，CI `rust-test` 的 agent 组会构建 `fluxdownd` 并运行指定用例）与各模块内联测试（`gateway.rs`、`nmh.rs`、`daemon_client.rs`、`state.rs`、`bt_guard/tests.rs`、`sync/tests.rs`、`assistant/tests.rs` 等）。
- **引擎（`native/engine`）**：唯一集成测试入口 `native/engine/tests/engine/main.rs` + 分模块（`realtest.rs`、`proxy_*`、`bt_*`、`rss_pipeline.rs`、`plugin_*`、`bt_guard/*`、`multi_cdn.rs`、`auto_multipath.rs` 等）。
- **NMH**：`native/nmh/tests/relay/main.rs`；`native/agent/src/nmh.rs` 内联单测。
- **Web**：`web/src/lib/rpc/*.test.ts`、`web/src/pages/**/*.test.ts`（`bun test`，`oxlint`）。
- **扩展**：`fluxDown/**/*.test.ts`（`bun test`）、根目录 `scripts/sniff-rules/*.test.ts`；`npm run typecheck`。
- **移动端 / 插件 SDK / 其他**：`native/mobile/tests/mobile/*`；`packages/plugin-sdk/**/*.test.ts`；`crates/*/src` 内联单测。

## 7. 真实 RPC 合同（API → 实现 → 测试依据）

> 所有方法名以本标签源码为唯一依据，不以 aria2 官方文档或外部清单推断。

| API / 协议 | 实现（路径与符号） | 行为与边界（已确认） | 测试依据 |
|---|---|---|---|
| `POST /jsonrpc`（HTTP） | `native/api/src/server.rs:371` 路由；`native/api/src/jsonrpc.rs::handle_jsonrpc`、`dispatch_rpc_call`、`dispatch_method`、`system_multicall`；映射在 `native/api/src/aria2.rs`（`METHOD_NAMES` 36 个、`NOTIFICATION_NAMES` 6 个） | 顶层数组批量、`system.multicall` 子调用各自鉴权；`system.listMethods`/`listNotifications` 不鉴权；token 可走 `X-FluxDown-Token` 头或 `params[0]="token:xxx"`；协议错误 `-32700`/`-32600`，业务失败统一 `code: 1`；真实映射/退化（`getPeers`、`getServers`、`saveSession`、`changeOption`）/明确拒绝（`addMetalink`、`changePosition`、`changeUri`、`shutdown`、`forceShutdown`）；开关 `local_server_jsonrpc_enabled`（默认 true） | `native/api/src/tests.rs`（见 §6 列表）；`jsonrpc.rs`、`aria2.rs` 内联测试（含 `every_listed_method_name_has_a_dispatch_branch`、`list_methods_and_list_notifications_bypass_token_auth`、`multicall_authorizes_each_sub_call_individually`、`parse_error_and_invalid_request_keep_protocol_codes`） |
| `GET /jsonrpc`（WebSocket 升级） | `native/api/src/server.rs:371` `get(jsonrpc_ws)`；`native/api/src/jsonrpc_ws.rs::run_session`、`respond_to_text` | 与 HTTP 同一处理；WS 无逐帧头，`header_token_ok` 恒 false（只能 `params[0]="token:xxx"`）；收到每个文本帧当作 `/jsonrpc` 请求；事件源 `subscribe_task_events` 有则广播 6 个 `aria2.onDownload*` 通知帧，无则退化为纯双向 RPC；每 1s 复查开关与 token（变更即 Close）；广播 Lagged 不中断；`/jsonrpc` 与 `/download*` 的 `Origin` 仅放行扩展源/同源，回环监听校验 `Host` | `native/api/src/tests.rs` 的 `ws_*` / `cors_*` / `loopback_*` 用例；`jsonrpc_ws.rs` 内联测试；`aria2.rs` 通知单测 |
| Agent UI Gateway `/rpc`（WebSocket，桌面/Web/移动远端） | `native/agent/src/gateway.rs`（`GatewayService::serve`、`rpc_upgrade`、各方法 `match`）；握手与错误 DTO 在 `native/protocol/src/rpc.rs`、`error.rs` | JSON-RPC 2.0，一帧一 `RpcRequest`（**不接受顶层数组**）；首帧 `system.hello`，`system.snapshot` + `system.taskPage` 分页，`service.event` 事件帧（含 `sequence`/`previous`）；方法全集 `native/protocol/src/method.rs::ALL_METHODS`；能力 `CAPABILITY_*`；慢方法由 `SLOW_DAEMON_METHODS` 分通道；鉴权：桌面官方 UI 读 `agent.token` 作 Bearer，Web 用 WS 子协议令牌（`web/src/lib/rpc/client.ts`），server 模式访问密钥/设备凭据；错误体 `RpcErrorData{code, retryable, reason, field}` | `native/agent/src/gateway.rs` 内联测试（大量，含鉴权/Origin/设备/能力用例）；`native/agent/tests/local_stack_recovery.rs`；`crates/app/src/agent_client*_tests.rs` |
| Daemon 控制面 `/rpc`（WebSocket） | `native/daemon/src/http.rs::serve`（`/rpc`、`/files/tasks/{task_id}`、`/blobs/torrents`、`/blobs/plugins`、`/exports/{export_id}`、`/plugin-images/{session}/{id}`）；`native/daemon/src/rpc.rs`（`DaemonAuth`、`RpcSession`）；握手在 `native/protocol/src/{handshake,digest}.rs` | 新版 agent 以 `daemon.token` 为 HMAC 密钥做 `system.auth.challenge`/`system.auth.prove`，认证前仅放行这两方法（10s 超时、16 并发、认证前帧 ≤4KiB）；数据面 HTTP 用 `http_credential(token, clientNonce, serverNonce)` 派生凭据、断开撤销；daemon 仍接受旧 agent 静态 Bearer；普通调用按 FIFO，慢调用每连接最多 16；方法表 `method.rs` 的 `DAEMON_*` | `native/daemon/tests/daemon/process_contract.rs`、`embedded_run.rs`；`native/daemon/src/http.rs` 内联测试；`native/protocol/src/handshake.rs`/`digest.rs` 单测 |
| 管理 REST `/api/v1/*` 与 OpenAPI | `native/api/src/routes.rs`（路径常量，如 `API_TASKS`、`API_TASK`、`API_QUEUES`、`API_PLUGINS`、`API_RSS`、`API_SITE_AUTH`、`API_BT_GUARD_*`、`API_LINK_*`、`API_OPENAPI`）；`native/api/src/server.rs` 的 `api_*` handler；`native/api/src/openapi.rs`（`openapi_spec`） | 强制 token（`Authorization: Bearer` 或 `X-FluxDown-Token`），`local_server_api_enabled`（桌面默认关、server 强制开）；资源 404 与未注册路由 404 由 `UNKNOWN_ENDPOINT_MESSAGE` 区分；OpenAPI 有漂移守卫测试 | `native/api/src/tests.rs`（`management_api_*`、`*_task_*`、`group_*`、`rss_*`、`openapi_spec_*`）；`openapi.rs` 内联测试 |
| 脚本接管 `/download`、`/download/batch` | `native/api/src/takeover.rs`（`parse_batch`）；`native/api/src/server.rs` | 需 `X-FluxDown-Client` 头（常量 `auth::CLIENT_HEADER`）+ 可选 token + Origin 门禁；桌面走外部下载确认/免打扰，headless 直接建任务；开关 `local_server_takeover_enabled` | `native/api/src/tests.rs::download_*`、`takeover.rs` 单测 |
| MCP `POST /mcp` | `native/api/src/mcp.rs::handle_mcp`、`tools_list`、`tools_call`、`call_tool`；`server.rs` 的 `mcp` handler 与 `RouteGroup::Mcp`；开关 `local_server_mcp_enabled`（默认 false，server 模式由 `native/agent/src/server_mode.rs` 打开） | Streamable HTTP 无状态子集（`2025-06-18`）；`initialize`/`ping`/`tools/list`/`tools/call`；12 工具（`download_add/list/get/pause/resume/pause_all/resume_all/remove`、`queue_list`、`rss_list/rss_add/rss_remove`）；通知（无 `id`）回 `202` 空体；鉴权同管理 API；与 `/jsonrpc` **不共享方法集**，仅共享 `ApiHost` | `native/api/src/mcp.rs` 内联测试（`initialize_echoes_version_and_declares_tools`、`tools_list_returns_every_tool`、`tools_call_*`、`notification_yields_no_response`、`unknown_method_returns_error_object`、`parse_error_returns_minus_32700`）；`server.rs` 路由测试 |
| Agent 本机 IPC | `native/protocol/src/local_service.rs`（`GATEWAY_IPC_SOCKET_FILE="gateway.sock"`、`GATEWAY_PIPE_PREFIX="\\\\.\\pipe\\fluxdown-gateway-"`、`is_gateway_pipe_name`、`GATEWAY_ENDPOINT_FILE`）；`native/agent/src/gateway.rs`、`gateway/local.rs`；`crates/app/src/agent_ipc.rs` | Unix socket 0600 + 对端 uid 校验；Windows 随机命名管道，名字写入 `gateway-endpoint.json` 的 `pipe` 字段；桌面首选 IPC，失败回退回环 TCP；端点文件无凭据 | `crates/app/src/agent_client_connect_tests.rs`（`ipc_endpoint_rejecting_the_bearer_falls_back_to_tcp` 等）；`protocol/src/local_service.rs` 单测 |
| Web 文件面 `/api/web/*` | `native/agent/src/server_mode.rs::router`（server 模式）；`native/agent/src/gateway.rs`（桌面模式 `/api/web/plugin-images/{session}/{id}`、`/api/web/rss-images`）；前端 `web/src/lib/rpc/http.ts` | blobs 上传（torrents/plugins）、任务文件下载、导出、日志导出、插件图/RSS 图代理；带 token 查询参数或 Bearer；`authorize_image` 等校验 Origin/Bearer | `native/agent/src/server_mode.rs` 内联测试；`web/src/lib/rpc/http.rss.test.ts` |
| NMH 扩展协议 | `native/nmh/src/main.rs`（中继、发现文件、`NO_LAUNCH_ACTIONS`、`QUIET_EXIT`）；`native/agent/src/nmh.rs`（`EXTENSION_PROTOCOL_VERSION=2`、动作分发） | 标准输入输出 4B LE 长度 + JSON；Windows named pipe `\\.\pipe\fluxdown-nmh-<32hex>` / Unix `<用户目录>/ipc/fluxdown.sock`；「监视连接」判 App 存活；协议 v2 一问一答；未连接除白名单动作外自动拉起 agent | `native/nmh/tests/relay/main.rs`；`native/agent/src/nmh.rs` 内联测试 |
| 数据面契约（DB/schema/迁移） | `native/engine/src/db.rs`（`SQLITE_SCHEMA`、`POSTGRES_SCHEMA`、`add_column_if_missing`、`init_default_config`）；`native/engine/src/data_dir.rs`（便携迁移）；`native/protocol/src/daemon_config.rs`（键目录） | `flux_down.db` 单写者（`engine.lock`）；SQLite/Postgres 表结构并列维护；配置键值在 `config` 表；迁移幂等并写 `migration_*` 标记键 | `native/engine/src/db.rs` 内联测试；`data_dir.rs` 迁移单测；`protocol/src/daemon_config.rs` 键校验测试 |

补充（已确认，供合同核对）：

- `/jsonrpc` 通知方法名（6）：`aria2.onDownloadStart`、`aria2.onDownloadPause`、`aria2.onDownloadStop`、`aria2.onDownloadComplete`、`aria2.onDownloadError`、`aria2.onBtDownloadComplete`（`native/api/src/aria2.rs::NOTIFICATION_NAMES`）。
- `/jsonrpc` 方法名（36）：见 `native/api/src/aria2.rs::METHOD_NAMES`（`aria2.addUri` … `system.listNotifications`），不要依据 aria2 官方清单增删。
- 本地管理/兼容端点统一依赖 `native/api/src/service.rs::ApiHost`；`native/agent/src/api_host.rs::AgentApiHost` 把操作经 daemon RPC 转发。

## 8. 上游工作流、Secrets 与发布目的地（已确认，路径）

> 说明（P02/P03 更新）：下列是**上游原版基线**记录；P02 已把 `.github/workflows/` 下全部 13 个上游工作流从本 Fork 删除，只保留 `local-check.yml`、`local-build.yml`、`local-maint.yml`（见 `localization/CI.md`）。原文可在官方标签 `v0.6.14` 的 Git 历史中查看；`.github/actions/` 与 `.github/scripts/` 保留未改。P03 的本地打包实现见 `scripts/local/platform/`（Windows x64 便携 ZIP、Docker 双架构、扩展 ZIP、源码包），均从本仓源码构建，不复用上游成品或安装器。

- 工作流文件：`ci.yml`、`release.yml`、`cws-crx.yml`、`plugin-sdk-release.yml`、`ios-testflight.yml`、`ios-sideload.yml`、`android-package.yml`、`test-package.yml`、`gpui-debug-package.yml`、`release-auto-rerun.yml`、`release-notes-backfill.yml`、`website-ci.yml`、`i18n-mt.yml`。
- 触发：`ci.yml` push main / PR / dispatch；`release.yml` `push tags v*` + dispatch（`rehearsal`/`tag`/`component`/`source_ref`）；`cws-crx.yml` 定时；`i18n-mt.yml` 定时 + push（仅上游仓库守卫）；`ios-testflight.yml` 也由 `v*` tag 触发；其余见各文件 `on:`。
- 上游 Secrets（名称）：`FLUXCLOUD_BASE_URL`、`ANALYTICS_APP_KEY`、`AMO_JWT_ISSUER`、`AMO_JWT_SECRET`、`CHROME_CLIENT_ID`、`CHROME_CLIENT_SECRET`、`CHROME_REFRESH_TOKEN`、`EDGE_CLIENT_ID`、`EDGE_API_KEY`、`EDGE_PRODUCT_ID`、`MACOS_CERT_P12_BASE64`、`MACOS_CERT_PASSWORD`、`APPLE_API_KEY_P8_BASE64`、`APPLE_API_KEY_ID`、`APPLE_API_ISSUER_ID`、`ANDROID_NATIVE_KEYSTORE_BASE64`、`ANDROID_NATIVE_KEYSTORE_PASSWORD`、`ANDROID_NATIVE_KEY_ALIAS`、`ANDROID_NATIVE_KEY_PASSWORD`、`IOS_DIST_CERT_P12_BASE64`、`IOS_DIST_CERT_PASSWORD`、`IOS_APPSTORE_PROFILE_BASE64`、`OSS_ACCESS_KEY_ID`、`OSS_ACCESS_KEY_SECRET`、`CLAUDE_CODE_OAUTH_TOKEN`、`TELEGRAM_BOT_TOKEN`、`TELEGRAM_CHAT_ID`、`QQ_RELEASE_WEBHOOK_URL`、`HOMEBREW_TAP_DEPLOY_KEY`（占位符形式出现在 release.yml）、`HOMEBREW_GITHUB_API_TOKEN`、`NPM_TOKEN`、`PLUGIN_INDEX_TOKEN`、`I18N_BOT_TOKEN`、`DASHSCOPE_API_KEY`。
- 发布目的地（上游）：GitHub Release（统一 `vX.Y.Z` 草稿→转正，`SHA256SUMS-<组件>.txt` 完成哨兵）、阿里云 OSS（bucket/prefix/endpoint 默认值见 `.github/actions/oss-upload/action.yml`）、ghcr.io（`ghcr.io/${{ github.repository_owner }}/fluxdown-server`）、Chrome Web Store、Edge Add-ons、AMO（listed + unlisted）、Telegram/QQ 通知、Homebrew tap 与官方 Homebrew cask PR、TestFlight、Android 签名 APK。
- 自动下载（构建期工具）：Inno Setup（`choco`）、`web-ext`（npm）、ossutil（curl）、`appimagetool`（`test-package.yml`）、`fnpack`（NAS job）、QEMU/buildx 镜像、各语言依赖安装（bun/npm/cargo）。
- 本地版要求：不依赖以上发布目的地与上游 Secrets；仅保留源码构建、CI 检查与本地化发布所需的最小流水线（后续阶段改造）。

## 9. 依赖与可复现性（已确认/未确认）

- **已确认（Cargo 源）**：`Cargo.lock` 中除 crates.io registry 外，仅 12 条 `source = "git+…"`，全部来自两个仓库：
  - `Cargo.toml:60,62` 与 `Cargo.lock`：`zerx-lab/rqbit` rev `7910c1453bd6627553a0924337bfcdb19fc2922a`（`librqbit`、`librqbit-upnp` 等）。
  - `Cargo.toml:66` 与 `Cargo.lock`：`zerx-lab/librqbit-utp` rev `f6d50980a637957e0084c6f1a21f86d531c01b76`。
  - `.github/scripts/verify_librqbit.py:17,36` 校验 `librqbit` 必须解析自该前缀且不在 `native/engine/vendor/`。
- **已确认（仓内 path 依赖）**：`third_party/librqbit-dualstack-sockets`、`third_party/reqwest`、`third_party/gpui-{fast,base,component,shell,fast-windows,fast-macos}`；许可字段在各自 `Cargo.toml`：`reqwest` = `MIT OR Apache-2.0`，其余为 `Apache-2.0`；补丁在 `third_party/patches/*/`。
- **未确认（本机禁网）**：上述两个 git 仓库是否公开可读、LICENSE 是否允许修改与再分发、fork 改动能否由上游公开版本 + 仓内补丁等价替代（见 `PROGRESS.md` G2）；npm/bun 依赖源可达性与许可；`crates.io` 依赖完整性（由 `--locked` + CI 验证）。
- **已确认**：无 Git LFS、无子模块；`packages/plugin-sdk/examples/youtube-down/vendor/yt-dlp-ejs/*` 为已入库第三方 JS（保留其 LICENSE）。
- **构建期注入（上游，本地版需移除）**：`FLUXCLOUD_BASE_URL`、`FLUXDOWN_ANALYTICS_APP_KEY`（`release.yml`、`docker/server.Dockerfile` build-arg、`test-package.yml`、`ios-*.yml`、`android-package.yml`、`gpui-debug-package.yml`）。

## 10. 待验证 / 未验证内容

- 所有构建与测试结果（本机禁止执行）→ **待 CI 验证**。
- 两个外部 git 依赖的公开性、许可与等价来源 → **未确认**。
- `v0.6.14-local` 在上游 `release.yml` 规则下的行为（被识别为预发布、分支守卫、`latest`、Firefox 版本）→ **未确认/待设计确认**（G4）。
- Windows x64 便携 ZIP 的内容（P10/P11）：是否只含 x64 免安装 ZIP、是否含 `WINDOWS-FILES.md`、是否无安装器 → **待 CI 验证**。
- Docker amd64/arm64 由本仓构建与内嵌 Web、扩展双包构建 → **待 CI 验证**。
- `WINDOWS-FILES.md` 中的文件名/路径为源码静态核对结果；运行期实际生成情况（是否缺项/多余）由 P10/P11 在 CI 与实机核实 → **待 CI 验证**。
