# P09 客户端界面、资源与本地化品牌审计（只读，未实施）

本轮仅完成只读审计；未删除产品 UI/资源，未改品牌或扩展 ID。P09 仍待实施（见 `PROGRESS.md` G14）。

## 1. 已删除功能残留的实际入口

- GPUI：`crates/app/src/{activity,app,command_palette,session,windows/main,menus}.rs` 仍引用 `assistant`、`account`、`update`、`plugin` 等活动入口；`crates/settings/src/sections/**` 仍包含云账号、云同步、云主题、更新、插件等设置页；`crates/downloads`/`crates/rss` 仍引用部分云/助手投影。
- Web：`web/src/pages/assistant/**`、`web/src/pages/account/**`、`web/src/pages/offline/**`、`web/src/pages/settings/sections/{account,extensions,general,about,referral}/**`、`web/src/shell/{activity,AppShell,BottomTabBar,chromeCatalog,useVisibleActivityEntries}.ts(x)` 仍包含助手/账号/云/更新/插件入口；`web/src/pages/webhooks` 需保留但需与其他设置拆分。
- 扩展：`fluxDown/background/{host,sniff-share}.ts`、`fluxDown/entrypoints/options/lib/rule-share.ts`、`fluxDown/entrypoints/options/panels/rules/**` 仍有 FluxCloud 规则分享与查询入口；`fluxDown/utils/locales/*` 保留大量云/助手/更新/插件文案。
- 共享 i18n：`assets/i18n/{en,zh}.json` 及 16 个翻译文件仍有云账号、AI 助手、更新、插件、CDN 众包、统计、MCP 等键；本轮不能仅删除文案键而保留调用方。
- NMH：`native/nmh/src/main.rs` 与 `native/agent/src/nmh.rs` 仍接受 `sniff_rules`、插件分享等动作；`native/agent/src/runtime.rs` 仍将 `SniffRuleStore` 绑定到 FluxCloud `sniff_rules` 路径。
- 嗅探规则：`native/agent/src/sniff_rules/mod.rs` 当前从 `${base}/api/v1/sniff-rules/{official|community|revocations}` 拉取；`doc.rs` 负责解析；没有随包的本地官方/社区规则快照。P09 需加入许可允许的本地快照或内置规则并记录版本，否则不能直接删除云拉取而失去基本接管。
- Userscript：`userscript/` 与扩展规则逻辑主要依赖本地页面与扩展/接管流程；需在 P09 核对是否仍有远程规则/更新下载。

## 2. 本地资源与离线约束

- Web 构建通过 `web/vite.config.ts` 引用 `assets/i18n`、`website-v2/src/lib/gpui-theme` 等仓库内资源；不能删除这两个构建期引用。
- 需要审计（未实测）：Web 内 `https://` 静态资源、CSS `url()`、字体、预连接/预取、service worker、错误页；扩展 `manifest.json` 的主机权限与本地资源；GPUI 图标包/字体/主题。
- 当前尚未检查/固定扩展 ID（Chromium key/`allowed_origins`、Firefox `allowed_extensions`）与 NMH host manifest；`com.fluxdown.nmh` 等标识仍偏官方，需要本地版非官方命名和按需登记/撤销设计。

## 3. 必须补充的 P09 验证

- 两个扩展的 manifest、桥接 host 与 allowed 列表静态检查。
- Web 首次初始化、登录/访问密钥、任务列表、创建任务、UI 事件及无远程静态资源网络记录。
- Windows 无交互桌面时无法实测的 UI 操作需逐项标注，不以文件存在替代界面验证。
- 便携数据目录、单实例标识、NMH 主机名、自启动/协议关联的默认关闭与用户确认后注册/撤销清单。

## 4. 结论

本轮未完成 P09 的 UI/资源/品牌改造；没有宣称无远程资源或桥接可用。后续应先建本地嗅探规则快照与品牌/ID 清单，再分层删除 UI 入口并补 Actions 验证。
