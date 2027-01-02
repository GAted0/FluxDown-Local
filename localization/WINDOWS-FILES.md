# FluxDown-Local Windows 文件说明（WINDOWS-FILES）

本文件随 Windows 便携 ZIP 放在包根目录，面向使用者说明 FluxDown 在本机写入的全部文件、目录与注册表项（下载内容本身除外）。

- 基准：官方 `v0.6.14` 的源码；本地版（`full`）版本号由官方版本加一次 `-local` 推导（例如 `0.6.14-local`）；手动 `baseline` 原版对照保持官方数字版本 `0.6.14`。
- 验证状态：本清单来自基准源码静态核对（`BASELINE.md` §4），**实际生成/缺失/多余情况待 CI 验证（P10/P11）**。
- 标「本地版移除」的条目是上游基线存在、但本地版按 `POLICY.md` 删除对应功能后不应再产生的文件；S3 起 Windows 便携包不再包含或启动扩展专用 Native Messaging Host，也不再引导安装浏览器扩展。

## 0. 包内文件与版本差异（baseline 原版 / full 本地化版）

- 包根文件（两者相同）：`fluxdown-desktop.exe`（主程序）、`fluxdown-agent.exe`、`fluxdownd.exe`、`flux_down.exe`（旧 Flutter 更新器兼容启动器）、MSVC CRT DLL（`msvcp140*.dll`、`vcruntime140*.dll`）、零字节 `portable`、`WINDOWS-FILES.md`、`LICENSE`、`THIRD-PARTY-NOTICES.md`。不包含扩展 Native Messaging Host、安装器/卸载器/MSI/MSIX、数据库、日志、`portable_data` 或运行后配置。
- 文件命名：`full` 为 `FluxDown-0.6.14-local-windows-x64-portable.zip`；`baseline` 为 `FluxDown-0.6.14-windows-x64-portable.zip`。ZIP 外的 `SHA256SUMS.txt`、`BUILD-REPORT.md`、`TEST-SUMMARY.txt` 记录对应版本、提交与构建工具信息。

| 包内文件 | 用途 / 来源 | 源码依据 |
|---|---|---|
| `fluxdown-desktop.exe` | 主程序（GPUI 桌面界面，GUI 子系统） | `crates/app/src/main.rs`、`crates/app/src/legacy_launcher.rs`（转发目标） |
| `fluxdown-agent.exe` | 常驻网关/托盘，拉起并连接同目录 `fluxdownd.exe` | `native/agent/src/main.rs` |
| `fluxdownd.exe` | 下载核心守护进程（必须与 agent 同目录） | `native/daemon/src/main.rs` |
| `flux_down.exe` | 旧 Flutter 更新器兼容启动器：带参拉起同目录 `fluxdown-desktop.exe` 后退出，无网络 | `crates/app/src/legacy_launcher.rs` |
| `msvcp140*.dll`、`vcruntime140*.dll` | MSVC 运行时 DLL（无 VCRedist 的干净系统可运行），从 runner 的 MSVC Redist 目录复制 | `build_windows_portable.py::stage_crt` |
| 内嵌资源（无独立文件） | 应用图标/清单/版本信息资源编译进 EXE（`assets/logo/windows/app_icon.ico`、manifest、`FLUXDOWN_APP_VERSION` 版本块）；包内不需要外部资源目录 | `crates/app/build.rs`、`native/*/build.rs`、`native/protocol/build/windows_version_info.rs` |
| `WINDOWS-FILES.md` | 本文件（文件/注册表/凭据/清理说明） | `localization/WINDOWS-FILES.md` |
| `LICENSE` | 上游 AGPL-3.0 许可证原文（保留版权与许可） | 仓库根 `LICENSE` |
| `THIRD-PARTY-NOTICES.md` | 第三方组件与补丁许可摘要（含 `third_party/*` 许可与补丁清单） | `build_windows_portable.py` / `_common.py::write_third_party_notices` |

| 项目 | baseline（原版对照） | full（本地化改造版） |
|---|---|---|
| 程序/包版本 | 官方 `0.6.14` | `0.6.14-local` |
| 运行后数据根 | `<主程序目录>\portable_data`（含 `agent\` 子目录） | 同左（便携模式不变） |
| 数据库/配置/令牌/日志/图标/注册表 | 与下表一致 | 与下表一致（保留项） |
| `<DATA>\plugins\`、`plugins-work\`、`<DATA>\bin\yt-dlp.exe`、`<AGENT>\bt_guard\cloud.json`、`<AGENT>\sniff-rules\`、`<AGENT>\update\` | 原版会出现（按对应功能触发） | **本地版移除**：P04–P09 删除对应功能链后不应出现；P10/P11 复核 |
| `<AGENT>\agent-state.json` 内云同步/远程/登录字段 | 原版可能出现 | **本地版移除**相应字段后不应出现；旧 `cloudBaseUrlOverride`/`issuer` 只作为未知字段被忽略，不发起请求；旧 `credentials`/`session` 在启动迁移时清除，保留其余本机偏好 |
| `flux_down.exe` | 包含（兼容启动器） | 包含（保留；仅带参拉起同目录主程序，无网络） |

## 1. 默认根目录与便携判定

- **便携模式（本 ZIP）**：包根有零字节标记文件 `portable`（与 `fluxdown-desktop.exe` 主程序同目录）。此时数据根为**主程序实际所在目录**下的 `portable_data\`，即 `<主程序目录>\portable_data\`（`native/engine/src/data_dir.rs::resolve_data_dir_inner`、`is_portable`；`native/agent/src/runtime.rs::portable_data_dir`；`crates/app/src/app.rs::portable_data_dir_for_exe`）。
- Agent 自己的数据目录为 `<主程序目录>\portable_data\agent\`（`native/agent/src/runtime.rs::resolve_agent_data_dir`）。
- 判定使用 `portable` 是否**存在**（零字节文件即可；目录也可被识别，但本 ZIP 使用文件）。每个进程都以自身 EXE 所在目录为基准；请保持 ZIP 内 EXE 同目录，不要单独移动某个 EXE。
- 若缺少 `portable` 标记（例如把 EXE 单独拷走）：不是便携模式，数据写到用户数据目录——引擎/daemon 使用 `%LOCALAPPDATA%\FluxDown`（不可用时 `%APPDATA%\FluxDown`，再不可用则 EXE 目录）；agent 使用 `directories::ProjectDirs::from("dev","zerx","FluxDown").data_dir()` 下的 `agent` 子目录（由该库按系统解析，实机路径以运行结果为准）。
- 以下路径中 `<DATA>` = `<主程序目录>\portable_data`；`<AGENT>` = `<DATA>\agent`。

## 2. 文件与目录清单

| 路径（相对 `<主程序目录>` 或环境变量） | 用途 | 产生时机 | 备份与清理 | 源码依据 | 验证状态 |
|---|---|---|---|---|---|
| `portable` | 便携模式标记（零字节） | 打包时写入 ZIP 根 | 勿删；重解压 ZIP 即恢复 | `engine/src/data_dir.rs::PORTABLE_MARKER`、`is_portable` | 待 CI 验证（P10/P11） |
| `flux_down.exe` | 旧 Flutter 更新器兼容启动器（仅带参拉起同目录 `fluxdown-desktop.exe` 后退出，无网络） | 打包时进入便携 ZIP（baseline 与 full 都保留） | 兼容保留；可删但旧更新器兼容能力会丢失 | `crates/app/src/legacy_launcher.rs` | 待 CI 验证 |
| `<DATA>\flux_down.db`（+ `flux_down.db-wal`、`flux_down.db-shm`） | 主数据库：任务、队列、组、RSS、Webhook 投递、下载设置（表 `config`）、站点凭据、BT 防吸血本地表等 | 首次启动时创建；之后读写 | **停掉所有 FluxDown 进程后**把三件套一起复制备份；要彻底重置设置与任务可删除整个 `portable_data`；只删主库会丢配置/任务 | `engine/src/db.rs`（`SQLITE_SCHEMA`、`open_exclusive`） | 待 CI 验证 |
| `<DATA>\engine.lock` | 引擎独占写租约（防止两个进程同时写库） | 首次打开数据库 | 自动；进程在运行时**不要删** | `engine/src/db.rs`（`engine.lock`） | 待 CI 验证 |
| `<DATA>\daemon.lock` | daemon 进程租约 | daemon/agent 启动 | 自动；勿在运行时删 | `agent/src/lifecycle.rs`、`daemon` 租约逻辑 | 待 CI 验证 |
| `<DATA>\daemon.token` | agent↔daemon 的本地认证密钥（随机生成） | daemon 首次启动或文件不可用时生成 | **敏感**；可删（重启后重建，agent 会重读）；勿外传 | `daemon/src/http.rs::load_or_create_token` | 待 CI 验证 |
| `<DATA>\daemon-endpoint.json` | daemon 监听端点（端口可能回退） | 控制面绑定成功后原子写入；daemon 退出时删除 | 可删（自动重建）；无凭据 | `protocol/src/local_service.rs::DAEMON_ENDPOINT_FILE` | 待 CI 验证 |
| `<AGENT>\agent.token` | 桌面/Web 访问本机 `/rpc` 的本地 Bearer | agent 每次启动写入/生成 | **敏感**；可删（重启后重建，桌面重读） | `agent/src/gateway.rs`（`agent.token`） | 待 CI 验证 |
| `<AGENT>\gateway-endpoint.json` | 本机 `/rpc` 端点（RPC 地址、可能的 Windows 管道名） | agent 启动发布；退出删除 | 可删（自动重建）；无凭据 | `protocol/src/local_service.rs::GATEWAY_ENDPOINT_FILE` | 待 CI 验证 |
| `<AGENT>\agent-startup-failure.json` | agent 启动失败原因（如数据目录不可写、端口绑定失败） | agent 启动失败时写；开始服务后删除 | 可删；无凭据 | `protocol/src/local_service.rs::AGENT_STARTUP_FAILURE_FILE` | 待 CI 验证 |
| `<AGENT>\agent-state.json` | agent 状态：本机偏好、设备身份、同步/远程等状态（上游基线含云登录信息） | agent 启动/状态变更时原子写 | **敏感**；可删（会丢登录与偏好）；解析失败时系统会改名为 `agent-state.corrupt-<时间>.json`（保留最近 3 份） | `agent/src/state.rs`（`StateStore`、`agent-state.json`） | 待 CI 验证 |
| `<AGENT>\agent.lock` | agent 状态文件/实例锁 | agent 启动 | 自动；勿在运行时删 | `agent/src/state.rs`（`agent.lock`） | 待 CI 验证 |
| `<AGENT>\logs\agent.log`、`<AGENT>\logs\desktop.log`（含轮转） | agent 与桌面界面日志（脱敏、有界轮转） | 运行时持续写 | 诊断用；可删；建议按敏感对待（含路径/URL 片段） | `agent/src/logging.rs`、`crates/app/src/logging.rs` | 待 CI 验证 |
| `<DATA>\logs\fluxdown_YYYY-MM-DD.log`（+ `.N.log` 分卷） | 引擎/daemon 日志（单文件约 2MB 分卷，自动清理超过 7 天） | 引擎初始化后 | 自动轮转与清理；可删 | `engine/src/logger.rs`（`LOG_RETENTION_DAYS`） | 待 CI 验证 |
| `<DATA>\diagnostic-logs\agent`、`<DATA>\diagnostic-logs\engine` | 主日志目录不可写时的私有回退日志 | 仅当日志目录不可写 | 可删 | `agent/src/logging.rs`、`engine/src/logger.rs` | 待 CI 验证 |
| `<DATA>\nmh\`（端点/清单） | 上游 NMH 中继端点发现与浏览器 Native Messaging 清单 | 上游 agent 启动/注册时 | **本地版移除**：S3 起不启动 NMH、不写扩展清单，也不打包扩展 Host；上游源码保留 | `agent/src/nmh.rs`、`agent/src/nmh/endpoint_file.rs` | 待 CI 验证 |
| `<DATA>\bt_session\`（`dht.json`、`*.bitv`、`*.torrent`、`session.json` 等） | BitTorrent 会话持久化：DHT 节点、校验位图、种子缓存 | 运行 BT 任务/做种时 | 可删；删除后 BT 任务需重新校验（任务记录仍在数据库） | `engine/src/bt_downloader.rs`（`bt_session`、`dht.json`） | 待 CI 验证 |
| `<DATA>\bin\ffmpeg.exe`、`<DATA>\bin\ffprobe.exe`（+ 版本记录） | 用户主动安装的受管组件（DASH/音视频合并用） | 在设置中手动安装 ffmpeg 时下载；卸载时删除 | 可删（重新安装即可）；不是包内预置文件 | `engine/src/components/ffmpeg.rs`（`managed_ffmpeg_path`） | 待 CI 验证 |
| `<DATA>\bin\yt-dlp.exe` | 上游插件解析用组件 | 上游基线手动安装时 | **本地版移除**（插件链删除后无用途；P10 复核不出现） | `engine/src/components/ytdlp.rs`（`managed_ytdlp_path`） | 待 CI 验证 |
| `<DATA>\plugins\`、`<DATA>\plugins-work\` | 上游插件包与插件工作区 | 上游安装/运行插件时 | **本地版移除**（插件执行链删除后不出现） | `engine/src/plugin/*`、`plugin/bridge.rs` | 待 CI 验证 |
| `<AGENT>\bt_guard\cloud.json` | 上游 BT 云名单缓存 | 上游登录且联网时 | **本地版移除** | `agent/src/bt_guard/sync.rs`（`CACHE_FILE`） | 待 CI 验证 |
| `<AGENT>\sniff-rules\`（`state.json`、`official.json`、`community.json`、`revocations.json`） | 上游嗅探规则云缓存 | 上游联网拉取时 | **本地版移除** | `agent/src/sniff_rules/{mod.rs,doc.rs}` | 待 CI 验证 |
| `<AGENT>\update\`（如 `pending.json`） | 上游官方更新状态 | 上游自更新时 | **本地版移除** | `agent/src/update/mod.rs`（`PENDING_FILE`） | 待 CI 验证 |
| `<AGENT>\icons\custom.png`、`<内置键>.ico`、`custom-<rev>.ico`、`binary-icon.json` | 自定义应用图标母版、派生 ICO 与“已改过图标的 EXE/快捷方式记录” | 用户更换应用图标时 | 可删（回落 default；`binary-icon.json` 记录会随程序对账） | `agent/src/app_icon/store.rs`、`platform/app_icon/binary_record.rs` | 待 CI 验证 |
| `<DATA>\agent\desktop.lock`、`activate.sock`（以及 Windows 实例 IPC） | 桌面单实例锁与“激活已有窗口”通道 | 桌面启动 | 自动；可删（无进程时） | `crates/app/src/launch.rs::InstanceLock`、`instance_ipc.rs` | 待 CI 验证 |
| `<DATA>\themes\*.json` | 旧版 GPUI 主题文件（迁移到偏好后目录会被清理） | 仅旧版遗留 | 可删 | `crates/app/src/legacy_themes.rs` | 待 CI 验证 |
| `<DATA>\settings.json` | 旧版遗留配置 | 仅旧版遗留（**未发现当前代码写入**） | 仅在便携迁移时被移动；新版不依赖 | `engine/src/data_dir.rs::KNOWN_ITEMS`、`agent/src/device_identity.rs`（只读旧值） | 待 CI 验证 |
| `<DATA>\migration_errors.log`、`<DATA>\.db_migration_pending`、`<DATA>\flux_down.db.pre_migration_<时间>` | 旧便携布局迁移失败记录、重试标记与空库备份 | 旧版数据迁移时 | 确认迁移成功后可按需删除 | `engine/src/data_dir.rs`（`migrate_portable_data`、`backup_fresh_db`） | 待 CI 验证 |
| `<DATA>\.acl-inherited` | 便携目录已恢复继承文件夹权限的标记 | 旧版收紧过 ACL 的便携目录首次启动 | 建议保留（删后可能被重新收紧） | `daemon/src/private_fs.rs`、`agent/src/state.rs` | 待 CI 验证 |
| `%TEMP%\FluxDown-<进程名>-portable-startup.log` | 便携启动租约/更新门禁阻止启动时的简短失败原因 | 两次便携进程启动冲突或更新门禁拒绝时 | 可删 | `native/portable_process.rs::log_startup_failure` | 待 CI 验证 |
| `%TEMP%\FluxDown\<目录散列>\...` | 当 `<AGENT>` 目录不可访问（例如旧账户权限）时的回退：启动失败记录、桌面日志、实例锁 | 仅主目录不可用时 | 可删 | `protocol/src/local_service.rs::local_fallback_dir`、`crates/app/src/launch.rs::instance_dir` | 待 CI 验证 |

### 数据库内的配置（不是独立文件）

- 下载设置、代理、站点凭据等存在 `<DATA>\flux_down.db` 的 **`config` 表（`key` / `value` 两列）**；键目录由 `native/protocol/src/daemon_config.rs::DAEMON_CONFIG_FIELDS` 定义，默认值在首次建库时写入（`native/engine/src/db.rs::init_default_config`）。
- 含敏感值的键（本地版同样需要关注）：`proxy_username`、`proxy_password`、`site_auth_credentials`（站点 HTTP Basic 凭据，JSON 文本，**明文**）、`local_server_token`（本机 API 访问密钥）。以及任务/ RSS 行内保存的 URL、Cookie、请求头。
- 备份/清理：与 `flux_down.db` 相同；单独删某个键会回落默认或导致功能重新询问。

## 3. 注册表与目录外写入（Windows）

以下项由程序在用户执行对应操作或启动自愈时写入，不随便携 ZIP 预置：

| 注册表位置 | 用途 | 触发 | 源码依据 |
|---|---|---|---|
| `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 值 `FluxDown` | 开机自启（只读 `StartupApproved\Run` 判断系统开关） | 用户在设置中开启开机自启 | `agent/src/platform/autostart.rs` |
| `HKCU\Software\Classes\.torrent` 与 `FluxDown.TorrentFile`（图标、打开命令指向同级 `fluxdown-desktop.exe`） | `.torrent` 文件关联 | 用户开启文件关联 | `agent/src/platform/file_association.rs` |
| `HKCU\Software\Classes\<协议名>`（`URL Protocol`、图标、命令） | 磁力/自定义链接协议注册 | 用户开启 URL 协议关联 | `agent/src/platform/protocol_registry.rs` |
| `HKCU\Software\Google\Chrome\NativeMessagingHosts\com.fluxdownlocal.nmh`、`HKCU\Software\Mozilla\NativeMessagingHosts\com.fluxdownlocal.nmh` | 上游浏览器 Native Messaging Host 注册 | 上游 agent 启动自愈或注册 | **本地版移除**：S3 起不启动 NMH、不写这些注册项；上游源码保留但不打包 |
| 浏览器“外部扩展”登记项（Chrome/Edge `External Extensions` 下的 JSON；Firefox 扩展注册项） | 联动安装浏览器扩展 | 用户在设置中触发安装扩展 | **本地版移除**：S3 起隐藏扩展引导/安装入口，不调用登记；上游源码保留 |
| `HKCU\Software\Classes\AppUserModelId\<…>`（`DisplayName`、`IconUri`） | Windows 原生通知显示名与图标 | 首次初始化 Windows 通知 | `agent/src/notification.rs` |
| `HKCU\Environment\ComSpec` | 上游 NMH 浏览器启动用的 `ComSpec` 修复 | 用户主动执行诊断修复 | **本地版移除**：S3 起不显示/执行 NMH 修复；上游源码保留 |
| 只读项：`HKCU\Environment\Path`、`HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings`、附件管理器策略键 | 查找可执行文件 / 读取系统代理 / 判断“来自网络的文件”标记 | 运行期只读 | `engine/src/components/windows_path.rs`（读 PATH；插件 PATH 合并属上游插件链，本地版移除）、`engine/src/proxy_config.rs`、`engine/src/mark_of_the_web.rs` |

其他目录外位置：见上表 `%TEMP%\FluxDown\<散列>\` 与便携启动失败日志；程序在用户修改“应用图标”时可能改写桌面/开始菜单中**指向自身**的快捷方式图标与自身 EXE 图标缓存（`agent/src/platform/app_icon/*`，只改指向自身的目标，便携场景可忽略）。

## 4. 凭据与敏感数据

- **不含** Windows 凭据管理器 / DPAPI / keyring 存储（**未发现**；本地版沿用这一事实）。
- 本地令牌：`<DATA>\daemon.token`（agent↔daemon）、`<AGENT>\agent.token`（本机 UI/RPC）。安装模式下会尝试仅授权当前用户、SYSTEM 与 Administrators；**便携模式不收紧 ACL**，继承文件夹权限，并写 `.acl-inherited` 标记（`daemon/src/private_fs.rs`、`agent/src/state.rs`）。便携场景请自行保护所在文件夹。
- 数据库 `config` 表：`proxy_password`、`site_auth_credentials` 为明文；旧版 `local_server_token` 为本机 API 密钥（迁移到 agent 后见 `agent-state.json` 的 `gatewayUserToken`）。Windows 本地版首次桌面运行默认启用受认证管理 RPC（只绑回环），自动生成并原子保存 64 位十六进制 `gatewayUserToken`；可在「设置 → API 服务」查看/自定义/重新生成。`agent-state.json` 也可能含登录/同步信息（本地版应不再产生云凭据字段）。
- 日志（`agent.log`、`desktop.log`、`fluxdown_*.log`）经过脱敏，但仍建议按敏感对待，分享前先检查。
- 浏览器扩展自身的数据（规则、设置等）保存在浏览器扩展存储中，不在此目录；本版不随包分发、也不引导安装该扩展。

## 5. 备份、清理与只读处理

- **备份**：先退出托盘/桌面程序与相关进程，确认无 FluxDown 进程运行；复制整个 `portable_data` 目录（至少三件套 `flux_down.db`、`-wal`、`-shm` 与 `agent` 目录）。数据库在运行中直接复制可能拿到不一致快照。
- **清理**：删除整个 `portable_data` 等于恢复出厂（任务、设置、凭据全部丢失）；只想重置一部分：删 `agent-state.json` 重置 agent 偏好/身份，删 `agent.token`/`daemon.token` 让它们下次启动重新生成，删 `logs/` 释放空间；这些操作都应在进程退出后进行。`engine.lock`、`daemon.lock`、`agent.lock` 不建议在运行期间删除。
- **迁移**：若从更早的便携布局升级，首次启动会把旧位置的数据移到 `portable_data\`（SQLite 三件套原子迁移）；失败会留在原处并写 `migration_errors.log`，下次启动自动重试。
- **不可写/只读**：数据目录或日志目录不可写时，程序会记录启动失败原因（`agent-startup-failure.json`）并回退到私有诊断目录或 `%TEMP%\FluxDown\<散列>\`；请确保 ZIP 解压到的目录对当前用户可写（不要放在只读介质或需要管理员权限的目录）。

## 6. 验证状态

- 以上文件名、路径与注册表位置来自基准源码静态核对（各表已列源码依据）。
- 实际打包产物是否只包含 x64 免安装 ZIP（无安装器）、ZIP 根是否附本文件、运行时实际生成的目录是否与上表一致，**待 CI 验证（P10/P11）**。
- 标「本地版移除」的条目在删除相应功能后的最终清单中不应再出现，**待 CI 验证（P10/P11）**。
- Windows 打包脚本的默认路径验收从实际 ZIP 解压到中文/空格目录，使用独立进程 cwd 与隔离用户档案，启动正常桌面 agent/daemon，写入本地偏好并重启读取；证据（`portable_data`、agent 子目录、数据库、令牌、状态、日志、cwd/隔离 AppData 无回退）绑定 ZIP SHA-256、程序版本与 source SHA 写入 `media-report.json`；提交 `a3679c4a18a1a017988c56f41a6c8ddf0a5a1abb` 的 Local Build #25 已成功并产出三个保留工件。

## 7. 本地媒体工具（P08 C）

- Windows x64 免安装 ZIP **包含** `bin/yt-dlp.exe`，固定版本 `2026.12.12`，来自
  `https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe`；
  SHA-256 为
  `4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6`，尺寸
  `23676803` 字节。构建阶段用隔离 GPG 密钥环核对官方公钥完整指纹、验证
  `SHA2-256SUMS` 签名、签名清单摘要和实际文件摘要，并校验 PE x86_64。
  许可以 yt-dlp 的 `Unlicense` 与独立二进制内第三方组件声明为准，详见上游
  `THIRD_PARTY_LICENSES.txt` 及 `2026.12.12` 源码对应关系；不把主项目许可直接
  套到包含第三方组件的二进制。
- 运行时按“用户绝对路径 → 可执行文件同目录 `bin/yt-dlp.exe`（固定 SHA-256
  校验）→ 数据目录托管路径 → 系统 PATH”解析；不会自动下载、自动更新、读取
  第三方配置、加载外部插件或获取远程组件。
- Windows x64 免安装 ZIP **同时包含** `bin/ffmpeg.exe`、`bin/ffprobe.exe`，来自
  GyanD/codexffmpeg `9.1` 的 `ffmpeg-9.1-essentials_build.zip`；归档固定
  SHA-256 为 `b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd`，
  大小 `119467219` 字节。构建阶段先校验归档大小/摘要和安全成员路径，再只提取
  同一发行目录唯一的 `bin/ffmpeg.exe`、`bin/ffprobe.exe` 和许可资料；两个 EXE
  分别校验 PE x86_64 并计算独立 SHA-256，通过受控构建环境变量注入 Rust
  `option_env!`，不信任运行时环境变量或 EXE 旁可写摘要文件。许可与源码对应关系
  按归档内许可证、Gyan 构建资料和 FFmpeg commit `74e4393595` 记录。
- Linux amd64/arm64 的 yt-dlp、FFmpeg 清单仍为 `pending`，当前未随包提供；
  `localization/media-tools.json` 与
  `scripts/local/media_tools.py` 在未全部 verified 时原子拒绝 staging。
- `bin/yt-dlp.exe` 的最终 ZIP 校验包括解压后文件 SHA-256、大小、PE 架构、
  `--version` 严格等于 `2026.12.12`、隔离配置下的本地 HTTP 解析，以及
  `--ignore-config` / `--no-plugin-dirs` / `--no-js-runtimes` 的受控调用。
