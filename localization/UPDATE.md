# FluxDown-Local 同步与更新手册（UPDATE）

本文件说明如何按官方正式版标签在本 Fork 的 `sync/` 分支合并上游、做无冲突回归审查、恢复 CI 与回滚数据，以及代码目录变动时如何重新发现构建/打包入口。

前提：遵守 `POLICY.md`——不在本机跑构建/测试/安装；不改官方标签；不在本机推分支/发版；所有验证交 GitHub Actions。

## 1. 选定官方标签与记录来源

1. 从官方仓库（`UPSTREAM.json.upstream_repo`）获取发布标签（`git fetch upstream --tags` 或由维护者在 Actions 中同步）；标签名以原始官方值为准，不改写。
2. 核对标签：`git rev-parse <tag>^{commit}` 得到完整 40 位提交号（若标签是附注标签，`git cat-file -t <tag>` 为 `tag`，`git rev-list -n1 <tag>` 为提交）。同时确认上一个官方发布标签（发布流程的对比基线）。
3. 更新 `localization/UPSTREAM.json`（只在新基线确认后）：
   - `tag` ← 新官方标签（原值）；
   - `commit` ← 新官方标签的完整 40 位提交号；
   - `previous_tag` ← 上一个官方发布标签；
   - `previous_commit` ← 其完整提交号。
   `UPSTREAM.json` 不保存本地修订号，也不另存第二份版本号；本地版本（`<官方版本>-local`）从它推导。

## 2. 在 `sync/` 分支合并（维护者执行，遵循 Git 流程）

1. 从当前本地化基线创建/更新集成分支（命名为 `sync/` 前缀，具体分支名与提交授权由维护者确认）：
   - `git switch -c sync/<官方tag>`（若已有则复用并确保工作区干净）。
2. 把官方标签并入：`git merge <官方tag>`（保留官方提交历史，不重写官方提交）。
3. 冲突处理原则：
   - 官方标签的提交对象与标签本身不动；
   - 本地化专属文件（`localization/**`）以本 Fork 的为准，但需按新官方版本更新其中的基线事实；
   - 产品源码冲突优先接受上游新实现，再重新套用本地化的“删除”改动（不要反向合并旧删除）。
4. 若上游把已删除功能重新放回（例如又出现 MCP/云/插件/更新/统计代码），按 §3 的回归检查重新执行删除。
5. 合并完成后更新：
   - `localization/BASELINE.md`（新版本的可构建路径、RPC 合同、测试地图、依赖变化）；
   - `localization/WINDOWS-FILES.md`（文件/注册表清单是否变化）；
   - `localization/PROGRESS.md`（当前基线、待验证项、缺口是否关闭）；
   - 如入口变化，更新 `UPDATE.md` §5 的记录。
6. 用 `git diff <旧官方tag>..<新官方tag> --stat` 先列出上游改动范围，按目录归类到回归审查清单。

## 3. 无冲突回归审查（合并后、发版前）

逐项确认本地化移除没有被上游回填，且保留能力未受损（每项都给出证据，未见证据一律「待 CI 验证」）：

1. **功能删除复核**（grep 源码与工作流）：
   - MCP：`native/api/src/mcp.rs`、`MCP`、`mcp_enabled`、`local_server_mcp_enabled`、`/mcp`；
   - 云/中转：`fluxcloud_base_url`、`agent/src/cloud`、`agent/src/sync`、`agent/src/remote`、`agent/src/offline`、`private_plugin`、`offline_worker`（06-2 C1–C3 已删除；检查脚本仅验证缺失/禁止恢复，旧状态只做本地迁移）；
   - AI：`agent/src/assistant`、`AGENT_ASSISTANT_`、`ui.show_activity_assistant`；
   - 统计：`analytics.rs`、`analytics_enabled`、`FLUXDOWN_ANALYTICS_APP_KEY`、`ANALYTICS_APP_KEY`；
   - BT 上报：`agent/src/bt_guard`、`bt_guard_cloud_enabled`、`bt_guard_report_enabled`、`evidence.drain`、`cloud.apply`；
   - CDN 众包：`cdn_worker.rs`、`cdn_crowd_enabled`、`cdnReports`、`cdnConfig.apply`、`cdn/telemetry.rs`；
   - 官方更新：`agent/src/update`、`addUpdate`、`general.update_channel`、`silent_auto_update`；
   - 插件链：`engine/src/plugin`、`rquickjs`、`daemon.plugin.`、`agent.plugin.`、`fluxdown_ui_plugin_ui`、`gpui-shell` 的插件用途、`plugin-sdk`、`examples/plugins`、`plugin-sdk-release.yml`。
2. **保留能力复核**：
   - 下载协议/引擎（HTTP、FTP、HLS、DASH、BT、eD2K）、RSS、Webhook、代理（含 PAC 是否仍可用）、站点凭据、本地管理 API；
   - 有认证的局域网直连（`native/link`、`agent.link.*`、`/api/v1/link/*`）；
   - `/jsonrpc` 与 `/rpc` 方法集、协议握手、凭据校验（对照 `BASELINE.md` §7 的真实合同，勿按 aria2 官方清单推断）。
3. **共享依赖拆分复核**：FFmpeg 仍在；yt-dlp 无调用方则已删；`pac_js.rs` 已脱离 `plugins` feature；`cdn::NodePool` 本地调度仍编译；`egress.rs` 统一出口仍可用。
4. **配置/数据库**：`DAEMON_CONFIG_FIELDS` 与默认播种 `init_default_config` 中已删除的键不再出现；`SQLITE_SCHEMA` 与 `POSTGRES_SCHEMA` 同步；旧库启动迁移路径仍可运行。
5. **工作流**：`.github/workflows/` 只允许 `local-check.yml`、`local-build.yml`、`local-maint.yml`（`scripts/local/check_workflows.py` 强制）；Windows 打包只生成 x64 便携 ZIP（bash/Python，无安装器）；Docker 仍由本仓 `docker/server.Dockerfile` 构建；扩展流水线不推商店；`localization/CI.md` 与 `scripts/local/` 的断言不得回退。
6. **版本派生**：`UPSTREAM.json` → `v<官方tag>-local` 贯穿 Release 标签、Docker 标签、Windows 源版本、扩展版本（受限纯数字字段保留官方数字）。
7. **产物**：按 `WINDOWS-FILES.md` 核对实际文件清单；`WINDOWS-FILES.md` 随 ZIP 根分发。

## 4. 恢复 CI 与回滚数据

### 恢复 CI

- 本 Fork 的 Actions 默认可能未启用；**由维护者在 GitHub 仓库设置中启用**（本助手不启用、不发版、不读密钥）。本地工作流不使用任何上游 Secrets。
- 工作流是 `.github/workflows/local-check.yml`、`local-build.yml`、`local-maint.yml`（详见 `localization/CI.md`）：启用后用 GitHub UI 选择 `work/**` 或 `sync/**` 分支手动触发 `Local Check`；同仓 PR 到 `local` 或 push 到 `local` 自动跑 `Local Build`（full），也可手动选择 `mode=baseline`/`full`；`Local Maintenance` 仅手动选择 `lock`/`format`/`generated`，只产出补丁不回溯写入。`local-build` 在 P03 平台脚本落地前会由 `preflight` 明确失败（非假绿）。
- 记录证据：每个结论附对应工作流运行的 SHA；未取得证据前写「待 CI 验证」。
- 若上游工作流包含上游发布目标（OSS、商店、Homebrew、通知、外部发布说明服务），本地化阶段必须删除或替换成本地最小流水线，不得仅依赖 Secrets 缺失来“跳过”。

### 回滚数据

- 升级前备份：退出全部 FluxDown 进程后复制整个 `portable_data`（至少 `flux_down.db`、`-wal`、`-shm` 与 `agent` 目录）；说明见 `WINDOWS-FILES.md` §5。
- 回滚步骤（维护者/使用者操作）：
  1. 退出桌面/托盘程序与浏览器扩展相关进程（确认无 FluxDown/NMH 进程）；
  2. 保留当前 `portable_data` 的一份副本（便于排查），用旧备份替换 `portable_data`；
  3. 回滚后首次启动可能触发迁移逻辑；若残留 `.db_migration_pending` 或 `migration_errors.log`，按 `WINDOWS-FILES.md` 说明处理；
  4. `agent-state.json` 损坏会被自动改名为 `agent-state.corrupt-<时间>.json`，可从旧备份恢复或在程序中重新设置；
  5. 不建议在运行中删除 `engine.lock`/`daemon.lock`/`agent.lock` 或直接手工修改数据库。
- 若新版本改变了 DB 结构或配置键：回滚到旧版前确认旧版能打开旧备份（旧备份有效）；不要只回滚 `flux_down.db` 而保留新的 `-wal`/`-shm`。

## 5. 代码目录变动时重新发现入口

当上游调整目录/包名时，用以下只读方法重新确认入口，并把变化写回 `BASELINE.md`：

1. **工作区成员与二进制**：检索 `Cargo.toml` 的 `[workspace] members` 与各 crate 的 `[[bin]]`（`name = "fluxdown-…"`、`fluxdown-desktop`、`fluxdownd`、`fluxdown_nmh`）；参考 `scripts/desktop-dev`。
2. **打包入口**：当前入口在 `.github/workflows/local-build.yml` 与 `scripts/local/platform_build.py`（P03 平台脚本约定见 `localization/CI.md` §4）；原版参考命令（`cargo build ... -p fluxdown_ui_app -p fluxdown_agent -p fluxdown_daemon -p fluxdown_nmh --features fluxdown_agent/desktop --bins`、Docker `docker/server.Dockerfile`、扩展 `wxt build`）记录在 `BASELINE.md` §2。路径过滤/白名单由 `scripts/local/check_workflows.py`、`check_build_scripts.py` 强制。
3. **Docker**：`docker/server.Dockerfile` 的 `COPY` 清单与 `FLUXDOWN_EMBED_WEBROOT`；`.dockerignore` 白名单。
4. **前端/扩展**：`web/package.json` scripts、`fluxDown/package.json` scripts 与 `wxt.config.ts`、`fluxDown/entrypoints/**`；Vite 别名引用（`assets/**`、`website-v2/src/lib/gpui-theme`）。
5. **数据目录与文件名**：`native/engine/src/data_dir.rs`（`PORTABLE_MARKER`、`PORTABLE_DATA_DIR`、`DB_FILE`、`KNOWN_ITEMS`）、`native/agent/src/runtime.rs`、`native/protocol/src/local_service.rs`、`native/nmh/src/main.rs`；出现新文件名时同步更新 `WINDOWS-FILES.md`。
6. **RPC 合同**：`native/protocol/src/method.rs`（`ALL_METHODS`、`SLOW_DAEMON_METHODS`）、`native/api/src/routes.rs`、`native/api/src/aria2.rs`（`METHOD_NAMES`/`NOTIFICATION_NAMES`）、`native/api/src/server.rs` 路由注册；对应测试文件见 `BASELINE.md` §6。
7. **配置键**：`native/protocol/src/daemon_config.rs`（`DAEMON_CONFIG_FIELDS`）、`native/protocol/src/settings.rs`、`native/engine/src/db.rs::init_default_config`。
8. **依赖与许可**：`Cargo.toml [patch.crates-io]`、`Cargo.lock` 的 `source = "git+…"`、`third_party/patches/*/`、`third_party/*/LICENSE*`、`.github/scripts/verify_librqbit.py`。

发现流程变化后，同步更新：`BASELINE.md`（路径、命令、测试依据）、`WINDOWS-FILES.md`（文件清单）、`PROGRESS.md`（待验证项与缺口）。
