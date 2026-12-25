# P08 插件链与媒体工具依赖审计（只读，未删除）

本文件记录本次 P08 的只读审计结果。**本轮未修改产品源码**；插件执行链和媒体工具内建化仍待后续阶段实施（见 `PROGRESS.md` G13）。

## 1. 插件执行链与设置/协议依赖

- 引擎插件执行链：`native/engine/src/plugin/**`（manifest、host/runtime、resolver、market、install、page scripts、view、bridge 等），依赖 `rquickjs` / `quickjs-jit` 与 `plugins` feature；`plugins` 默认关闭，桌面/服务端启用。
- Agent 插件入口：`native/agent/src/private_plugin.rs`、`plugin_revocation.rs`、`gateway.rs` 中的 `agent.plugin.*` / `agent.privatePlugin.*` / `agent.pluginFavorite.*`，以及 `assistant` 工具对插件设置/页面的引用。
- Daemon RPC：`daemon.plugin.*`（含安装、卸载、启停、市场、开发重载、私有安装、撤回等）；协议定义在 `native/protocol/src/method.rs` / `daemon.rs`。
- GPUI：`crates/plugin_ui/**`、`crates/app` 的插件窗口/命令与 `gpui-shell` 插件用途。
- Web / 移动端：`web/src/pages/settings/sections/extensions/**`、插件 RPC protocol；Android/iOS 设置目录与插件相关页面。
- 扩展脚本桥：`fluxDown/background/**` 的 page scripts、`fluxDown/entrypoints/options/**` 的规则分享与插件设置，以及 `native/nmh` 的插件/页面脚本转发路径。
- SDK / 示例：`packages/plugin-sdk/**`、`examples/plugins/**`；`native/engine/src/plugin/manifest.rs` 的 include_bytes 与 `native/engine/tests/engine/example_plugins.rs`、`plugin_ytdlp_ffmpeg.rs` 依赖示例文件。

## 2. 媒体工具与共享能力

- FFmpeg 组件：`native/engine/src/components/{ffmpeg.rs,mod.rs,segmented.rs,windows_path.rs}`、`native/engine/src/media_output.rs`、`dash_downloader.rs`、`download_manager.rs::resolve_ffmpeg`；托管路径为 `<data>/bin/ffmpeg[.exe]` / `ffprobe[.exe]`，下载源常量位于 `components/ffmpeg.rs`，`component_mirror_base` 当前也服务其他组件。
- 插件桥：`native/engine/src/plugin/bridge.rs` 的 `flux.ffmpeg` / `flux.ffprobe` 是 FFmpeg 与插件链唯一耦合点；删除插件链前需将 FFmpeg 调用改为内建调用，并保留 `media_output` 合并、DASH remux 与下载管理器清理路径。
- yt-dlp：`native/engine/src/components/ytdlp.rs` 与插件 yt-dlp 示例/解包路径；当前示例依赖 `packages/plugin-sdk/examples/youtube-down/vendor/yt-dlp-ejs/*`。P08 要求构建阶段固定版本/摘要/许可证并校验，禁止运行时自动下载或加载远程脚本；当前未完成该改造。
- 保留的本地能力：HTTP(S)、FTP、BT/Magnet、eD2K/Kad、HLS/DASH、嗅探、队列、重试、无人值守、选择分支、代理/TLS/重定向，以及 `native/engine/src/egress.rs` 统一出口。

## 3. P08 当前结论与后续阻塞

- **未发现**可在不破坏编译/共享媒体能力的前提下直接整体删除的插件模块；需要先完成 FFmpeg/ffprobe/yt-dlp 内建调用、组件构建期获取与校验、测试迁移，再删除 `native/engine/src/plugin/**`、`crates/plugin_ui`、插件 RPC/UI/SDK/示例。
- 本轮未执行删除，不将 P08 标为完成；`PROGRESS.md` 的 P08 状态与 G13 记录本审计。
