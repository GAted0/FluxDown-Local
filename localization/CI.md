# FluxDown-Local CI 与维护流程（CI）

本仓库的 `.github/workflows/` **只允许**三个工作流：`local-check.yml`（Local Check）、
`local-build.yml`（Local Build）、`local-maint.yml`（Local Maintenance）。
上游 13 个工作流（release/ci/商店/移动端/i18n 等）已在 P02 从 `.github/workflows` 删除，
原文可在官方标签的 Git 历史中查看；`.github/actions/` 与 `.github/scripts/` 下的旧文件保留未改但不再被引用，
新工作流只引用 `scripts/local/` 下的脚本。

> **S1–S4 范围说明**：当前产品只保留 Windows x64 原生便携 ZIP 与 Debian 13 Docker
> `linux/amd64` / `linux/arm64`（内嵌 Web）。本文下方关于扩展、移动端及其他平台的旧记录保留为历史；
> S1 已从 `local-check.yml` 移除移动端编译与测试入口；
> S2 已将 `gpui-check` 迁至 Windows x86_64 MSVC、移除 extension/NMH/独立 CLI 检查，并收窄 Local Maintenance；
> S3 已从 Windows 便携包移除扩展 Native Messaging Host，并在本地便携构建/界面路径禁用 NMH 与扩展安装引导；
> S4 已将 Local Build 收窄为 full 的三项保留产品（Windows x64 便携、Docker amd64/arm64），移除 source/extension 生产与上传，并把元数据/验收报告写入步骤摘要。
> C5 已移除 `native/agent/src/sync/**`、同步服务装配与 `agent.sync.*` 协议方法，保留旧 RPC 负向回归及本地设置/远控等独立检查。
> C6 已移除 `AgentSnapshot.sync`、`AgentEvent::SyncChanged` 与云同步 DTO/状态字段，保留本地设置、远控、Web clean/legacy 与旧 RPC 防回归。
> C7 已补强零云出口计数（通知/设备 PATCH/sync events/sync items）、真实鉴权负向回归、Web cloud API 零请求断言，并禁止关键测试依赖 OR 过滤器。
> R1 已补强真实 CloudClient 回环对照、观察器可失败分类计数、旧同步/合成账号夹具与 Local Check 逐测试精确入口；06-2 C2 已删除 CloudClient/云模块，C3 改为缺失/禁止恢复检查并清理云装配与旧状态，不再为测试恢复云客户端。
> R2 已在 Windows 打包验收中增加中文/空格解压根的默认便携路径、隔离 cwd/profile、真实桌面 agent 偏好写入/重启读取证据与失败样例。
> D1 已移除 Web 云远控方法与 DTO、页面远控行/派发路由，并增加 legacy/clean 浏览器零调用与旧快照兼容断言。
> D2 已移除 GPUI 云远控目标/任务行/命令和账号重连调用，保留 LAN 配对入口，并在 Windows gpui-check 增加精确 `fluxdown_ui_downloads --lib` 回归。
> D3 已拆除云任务远控生产装配、Gateway 分发、cloud remote API/WS 握手与协议方法/能力，保留 LAN 与本地下载；合同增加 forbidden 前缀及目录等强扫描。
> D4 已清理云远控剩余协议 DTO/事件/旧状态/GPUI 行模型，R1 observer 增加远控 REST/WS/SSE 零请求与反向探测；Local Check 移除已删除旧测试名。
> E1 已移除 GPUI 云离线页面、导航/快捷键/布局入口、新建下载混合模式及 `agent.offline.visibility` 轮询，Web 无此功能；`1cc1cbfe5` 的 Local Check #211 成功，Cargo.lock 无差异。
> E2 已移除 Agent 云离线服务、七个 `agent.offline.*` 方法/能力/DTO/错误原因与 `native/offline_worker`；由同一套 /rpc 负例（含 visibility 直连路径）与 observer 零 outbound 覆盖。
> E3 增加 Windows/Docker 产品构建作用域断言并覆盖旧云绑定原子本地迁移（保存失败保留原文件）；保留静态元数据与格式检查。

所有工作流：`permissions: contents: read`；`actions/checkout` 一律
`persist-credentials: false`；只使用 GitHub 托管 runner；不使用 `secrets`、`pull_request_target`、
`workflow_run`、`schedule`、自托管 runner、签名密钥或上游 Secrets；不推送、不发布、不回写仓库。

### 从原版工作流提取并保留的准备步骤（摘要）

- 原版 `ci.yml::rust-lint`：Ubuntu 22.04 安装 GPUI 系统依赖（clang/cmake/pkg-config、X11/Wayland/GTK/ALSA 等）
  → `local-check` 的 `gpui-check` 在 Windows x86_64-pc-windows-msvc 上验证
  `-p fluxdown_ui_app -p fluxdown_agent -p fluxdown_daemon --features fluxdown_agent/desktop,fluxdown_agent/local-portable,fluxdown_ui_app/local-portable --bins`。
- 原版 `rust-test` 矩阵：拆成 `rust-core`（多 crate 编译 + engine 特征）与 `rust-tests`
  （api/protocol/logfile/link/engine/daemon/agent 单测）。Windows 专属 clippy/TLS 测试未迁移，Windows 构建由
  `local-build` 的 Windows 打包 job 覆盖。
- 原版 `web`：Bun `install --frozen-lockfile`、lint、test、build；原版 `extension`：Node 22 + `npm ci`、
  `bun test`、`typecheck`、`build`、`build:firefox`、`bun test scripts/sniff-rules`。
- 原版 `release.yml::build-windows` 的 release + MSVC + CRT 收集与 `portable` 约定进入 P03
  `scripts/local/platform/build_windows_portable.py`；**Inno Setup、安装器、MSI/MSIX、商店上传、OSS、
  签名/公证与官方 Secrets 全部不使用**。Strawberry Perl 通过 PATH 前缀由 Python 显式提供给 openssl-src，
  Windows job 的 `run` 仍为 `shell: bash`。
- 原版 `release.yml::build-server-docker` 的 linux/amd64+arm64 目标进入 P03
  `scripts/local/platform/build_docker.py`（改为原生 runner 分别构建、加载、检查与 `docker save`；不推送、
  不用 `latest`，生成无 `build` 项的 `compose.yaml`）。

## 1. 工作流与触发器

| 工作流 | 显示名 | 触发 | 分支/输入 | 说明 |
|---|---|---|---|---|
| `local-check.yml` | Local Check | `push` 到 `work/**`、`sync/**`；`workflow_dispatch`；`workflow_call`（供 Local Build 复用） | 手动触发使用 GitHub UI 的分支选择器（`github.ref`），**没有**输入参数 | 无 `paths` 过滤：推送到这两个分支的任何提交（包括工作流/配置改动）都执行全部检查 |
| `local-build.yml` | Local Build | `push` 到 `local`；`pull_request` 目标为 `local` 且**同仓 PR**；`workflow_dispatch` | 无输入参数；正式构建固定 `full` | 同仓 PR 用实际合并候选（`refs/pull/<N>/merge`）；push 用该提交；手动用所选分支（`github.sha`）。不交付 baseline/原版副本；fork PR 被 `resolve` 的 `if` 跳过 |
| `local-maint.yml` | Local Maintenance | 仅 `workflow_dispatch` | 输入只有 `mode`：choice `lock` / `format` / `generated`，默认 `lock` | 检出所选分支的精确 SHA（`github.sha`）；只在 Actions 工作区内运行工具并产出补丁，不回推 |

所有工作流都**不接受**任意 ref、脚本或命令字符串输入；`workflow_dispatch` 的输入都是固定枚举。

## 2. 各工作流的 Job

### Local Check（`local-check.yml`）

并发 `cancel-in-progress: true`。

| Job | Runner | 超时 | 内容 |
|---|---|---|---|
| `static` | ubuntu-latest | 20m | `check_workflows.py`（含 Web/禁用扩展对照自检）、`check_build_scripts.py`、`check_locks.py`、`check_local_rules.py`、**P04 `contracts/verify_contracts.py`（含 `--self-test`）与 `contracts/outbound_guard.py --self-test`**、`version.py --mode full`、`cargo fmt --all --check` |
| `rust-core` | ubuntu-latest | 45m | `cargo metadata --locked --no-deps`；保留的 engine/daemon/agent/api/protocol/engine_protocol/link/logfile 编译检查；engine feature 组合 |
| `rust-tests` | ubuntu-latest | 90m | `cargo nextest run --locked --no-tests=pass --lib`（`taiki-e/install-action@nextest`，与上游 `rust-test` 同款；每个测试独立进程）：api、protocol、logfile、link、engine、daemon、agent；构建 `fluxdownd` 并精确运行迁移后的 `Agent legacy cloud notify stack regression`（S1） |
| `contract-tests` | ubuntu-22.04 | 120m | 安装上游 `rust-test` 的 Linux 系统依赖；`cargo nextest run --locked --no-tests=pass -p fluxdown_engine`（全部测试目标，含本地 loopback 协议/下载夹具） |
| `gpui-check` | windows-latest | 60m | 使用 `x86_64-pc-windows-msvc` 编译 `fluxdown_ui_app/agent/daemon` 与 `desktop`、`local-portable` feature；执行 assistant 移除回归及完整路径 `store::tests::local_settings_writes_do_not_route_through_cloud_sync` 的 `--lib --exact` 回归 |
| `web` | ubuntu-latest | 25m | `web/`：`bun install --frozen-lockfile && bun run lint && bun run test && bun run build`；lockfile 未改动 |

### Local Build（`local-build.yml`，P03 已补齐平台脚本）

并发 `cancel-in-progress: true`。正式构建固定 `full`；只保留 Windows x64 便携、Docker amd64、Docker arm64 三个可下载工件。

| Job | Runner | 超时 | 内容 |
|---|---|---|---|
| `resolve` | ubuntu-latest | 20m | 同仓 PR 守卫；checkout 合并候选/提交/所选分支；`record_refs.py` 写入 `github.sha`、PR head SHA、checkout HEAD；`version.py --mode full` 计算版本并核实官方提交；引用与版本写入步骤摘要，不额外上传包 |
| `preflight` | ubuntu-latest | 10m | `platform_build.py --preflight`：只检查 Windows/Docker 平台脚本与 `verify_acceptance.py` 存在 |
| `check` | 复用 `local-check.yml` | 同 Local Check | 强制复用全部 Local Check 检查（静态审计、Rust 编译/测试、GPUI Windows、Web） |
| `windows-portable` | windows-latest | 150m | `build_windows_portable.py`：release+`--locked` 构建 3 个 crate（`fluxdown_ui_app`/`fluxdown_agent`/`fluxdown_daemon`，含 `desktop` 与 `local-portable` feature）；只产 x64 便携 ZIP；解压副本验证（含 agent/daemon 临时目录回环启动与无 NMH 负例）；上传 `local-build-full-windows-x64-portable` |
| `docker`（matrix） | amd64 → `ubuntu-24.04`；arm64 → `ubuntu-24.04-arm` | 180m | `build_docker.py --arch <amd64\|arm64>`：原生架构 `docker build`（`docker/server.Dockerfile`，本仓上下文）→ inspect → 容器内检查 `/app/fluxdown-agent`、`/app/fluxdownd`、`/data` → `docker save` → 每架构 `image.tar` + `compose.yaml` + `README.md` + 报告；上传 `local-build-full-docker-<arch>` |
| `acceptance` | ubuntu-latest | 15m | 只下载三个指定工件到 `dist/{windows,docker/amd64,docker/arm64}`；`verify_acceptance.py` 严格校验产品集合、文件名、PE 架构/版本资源、SHA256SUMS、报告字段、compose（无 build/无 latest）、跨架构不可相同；验收报告写入步骤摘要，不额外上传包；失败保留非零返回码 |

引用报告：`resolve` 与 Windows job 的 step summary（以及工作区内 `build-meta/refs.json`）同时写明
`github.sha`、`github.event.pull_request.head.sha`（PR）与 checkout 实际 HEAD（`git rev-parse HEAD`）；
脚本断言 checkout HEAD 等于 `github.sha`。

### Local Maintenance（`local-maint.yml`）

并发 `cancel-in-progress: false`。`--out-dir` 为 `$RUNNER_TEMP/maint-out`。

| mode | 工具（都在 Actions 内） | 允许变化的路径 |
|---|---|---|
| `lock` | `cargo metadata --format-version 1 --no-deps`；`web/`、`scripts/` 的 `bun install --lockfile-only` | `Cargo.lock`、`web/bun.lock`、`scripts/bun.lock` |
| `format` | `cargo fmt --all` | 仅 `*.rs` |
| `generated` | `cargo run --quiet --locked -p fluxdown_api --example gen_openapi` → `website-v2/public/openapi.json` | 仅 `website-v2/public/openapi.json` |

`maint.py` 开始时检查工作树干净、写 `base-sha.txt`；工具运行后按允许路径审查全部改动，拒绝无关文件、高置信度
秘密模式与冲突标记，然后用 `git add -A` + `git diff --cached --binary --no-color --full-index` 生成含新增
允许文件的二进制安全补丁 `changes.patch`，并写 `changes-summary.txt`。无改动时明确打印「无改动（no changes）」
并产出空 patch。工作区不回推。

## 3. 工具链、缓存、超时与并发策略

- Runner：`ubuntu-latest`、`ubuntu-22.04`（`contract-tests`）、`ubuntu-24.04`（Docker amd64）、
  `ubuntu-24.04-arm`（Docker arm64，原生 aarch64）、`windows-latest`（GPUI Windows 检查与 Windows 便携 ZIP）。全部 GitHub 托管；
  Windows job 的 `run` 一律 `shell: bash`，文件/压缩由 Python 脚本处理；Windows 构建脚本在子进程 PATH
  前追加 Strawberry Perl 目录（`C:\Strawberry\perl\bin`、`C:\Strawberry\c\bin`），`gpui-check` 也在
  每个 Windows cargo 步骤内显式前置同样目录到 `PATH`，以满足 openssl-src 构建。
- 工具链：Python 3.12（`actions/setup-python@v5`）、Rust stable + rustfmt（`dtolnay/rust-toolchain@stable`）、
  Bun（`oven-sh/setup-bun@v2` 默认最新版）、PyYAML 6.0.2（pip 固定版本）；Node/`setup-node` 仅作为历史记录，
  不再用于 Local Check/Local Build/Local Maintenance。
- Actions 版本：官方可核实 release tag（`actions/checkout@v4`、`setup-python@v5`、`setup-node@v4`、
  `upload-artifact@v4`、`download-artifact@v4`、`dtolnay/rust-toolchain@stable`、`Swatinem/rust-cache@v2`、
  `oven-sh/setup-bun@v2`、`taiki-e/install-action@nextest`（上游同款，仅安装 cargo-nextest）；未伪造 SHA；
  后续可换钉完整提交 SHA。`rust-tests` 用 nextest 隔离每个测试进程，避免 engine 的全局状态单测在
  `cargo test` 的共享进程并行执行下互相污染（上游 engine 单测同样只用 nextest）。
- 缓存：仅 `local-check` 的 `rust-core`/`rust-tests`/`gpui-check` 与 `local-maint` 使用 `Swatinem/rust-cache@v2`
  （key 按 workflow/job/mode 隔离）；`local-build` 不写缓存；fork PR 被 `resolve` 跳过，不产生不可信缓存。
- 并发：`local-check`、`local-build` 取消旧运行；`local-maint` 串行（不取消）。
- 超时：见 §2（check 20/45/90/60/25m；build resolve 20、preflight 10、windows 150、docker 180、
  acceptance 15；maint 60）。
- 预期耗时风险：`gpui-check` 10–20m；`rust-tests` 10–30m；Windows release LTO 构建 20–40m（含 CRT 收集与解压
  验证）；Docker release LTO 每架构 20–50m（原生 runner，避免 QEMU 编译）；Web 3–10m。总时长可能
  60–120m。若 runner 配额或 arm64 runner 不可用：**Docker 的 QEMU 回退**——把 `local-build.yml` 的 docker
  matrix 的 arm64 runner 改为 `ubuntu-24.04`，并把该 job 调用 `platform_build.py` 时加上 `--emulated`；
  报告会标注「模拟执行（emulated, Buildx + QEMU）」与未覆盖项，且验收会检查该标注。此项变更需审阅后合入。

## 4. P03 平台脚本与产物合同（已落地）

| 平台 | 脚本 | CLI | 输出/校验 |
|---|---|---|---|
| Windows | `scripts/local/platform/build_windows_portable.py` | `--mode --program-version --release-tag --out-dir [--arch x64]` | `FluxDown-<program_version>-windows-x64-portable.zip`：根目录含 `fluxdown-desktop.exe`、`fluxdown-agent.exe`、`fluxdownd.exe`、`flux_down.exe`、`msvcp140*.dll`、`vcruntime140*.dll`、零字节 `portable`、`WINDOWS-FILES.md`、`LICENSE`、`THIRD-PARTY-NOTICES.md`；**不含扩展 Native Messaging Host**；禁止安装器/卸载器/`setup*`/MSI/MSIX/APPX 与 `portable_data`/DB/日志；另生成 `SHA256SUMS.txt`、`BUILD-REPORT.md`、`TEST-SUMMARY.txt`、`THIRD-PARTY-NOTICES.md` |
| Docker | `scripts/local/platform/build_docker.py` | 同上 + `--arch {amd64,arm64} [--emulated]` | 每架构目录：`image.tar`、`compose.yaml`（`image: fluxdown-server:<program_version>`，无 `build:`、无 `latest`）、`README.md`、`image-info.json`（arch/os/image_id/loaded/saved/verified/pushed=false/emulated）、`BUILD-REPORT.md`、`TEST-SUMMARY.txt`、`THIRD-PARTY-NOTICES.md`、`SHA256SUMS.txt` |

版本与命名：正式构建固定 `full`，`program_version=0.6.14-local`、`release_tag=v0.6.14-local`；上游 tag/commit
仍由 `UPSTREAM.json` 读取并写入引用与报告用于溯源，但不额外交付 baseline 或原版副本。公开文件名只在原版版本
位置追加一次 `-local`；Actions 运行批次/精确 SHA 写入报告，不改包内文件名/镜像标签/程序版本。工作流 artifact
名固定为 `local-build-full-windows-x64-portable`、`local-build-full-docker-amd64`、`local-build-full-docker-arm64`。
所有包均为**未签名（unsigned）**，不推送商店、不推镜像；保留期限 14 天。`acceptance` 仅在所有前置 job 成功
后运行；失败运行不得当作发布版本。Docker 使用原版 `/root/Downloads` 目录约定（非 root 目录由 P10 实现）。

## 5. 失败后去哪里取日志和补丁

- **日志**：GitHub「Actions」→ 对应工作流运行 → 失败 job → step 日志；job 摘要含引用表
  （`github.sha` / PR head SHA / checkout HEAD）与版本/验收报告。
- **Local Build artifacts**（只有三个可下载工件，名称固定为 `full`）：
  - `local-build-full-windows-x64-portable`：便携 ZIP、`SHA256SUMS.txt`、`BUILD-REPORT.md`、`TEST-SUMMARY.txt`、`THIRD-PARTY-NOTICES.md`。
  - `local-build-full-docker-amd64` / `local-build-full-docker-arm64`：`image.tar`、`compose.yaml`、`README.md`、`image-info.json`、报告与校验和。
  - 构建元数据的 refs/version 内容与 `acceptance-report.txt` 写入步骤摘要，不额外上传包。
  - 源码可获得性：同 SHA 的完整源码、构建脚本、`LICENSE` 与第三方说明保留在仓库/官方标签历史；不再额外生成 source ZIP。
- **Local Maintenance**：artifact `local-maint-<mode>-<run_id>` 内含 `changes.patch`、`base-sha.txt`、
  `changes-summary.txt`；查看 summary 的 name-status/stat；本地应用用 `git apply --binary changes.patch`
  （仅维护者操作）。若报告 disallowed change / secret / conflict marker，按日志修正后重跑。
- **Local Check**：无额外 artifact（日志即证据）；静态检查失败先看 `check_*.py` 的 `FAIL:` 行。

## 6. 变更纪律

- 工作流/配置改动会触发 Local Check；`local-build` 的 push/PR 到 `local` 会触发 full。
- 各阶段新增的断言一经启用**不可倒退**：不得删除、注释或默认绕过 `check_*.py`、`verify_acceptance.py`、
  工作流白名单或版本核对；仅在上游新基线有意改事实时（如协议版本升级）审阅后同步更新期望值并记录在
  `PROGRESS.md`。
- 新增工作流必须同步更新 `check_workflows.py` 的允许集合（当前只允许这三个）。
- 本地版本与官方标签的关系以 `UPSTREAM.json` 为唯一来源；正式构建固定 full，保留原版版本读取与溯源，不额外交付 baseline 或原版副本。
