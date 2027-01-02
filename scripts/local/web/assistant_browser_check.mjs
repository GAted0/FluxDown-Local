// Real Chrome + ChromeDriver smoke check for the built Web shell (CI only).
// Only the loopback login, shell, and single-URL create flow are simulated.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { Buffer } from "node:buffer";
import { randomUUID } from "node:crypto";

const root = process.cwd();
const dist = join(root, "web", "dist");
const chrome = process.env.CHROME_BIN
  || ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"].find((p) => existsSync(p))
  || Bun.which("google-chrome") || Bun.which("chromium") || Bun.which("chromium-browser");
const driver = process.env.CHROMEWEBDRIVER
  ? join(process.env.CHROMEWEBDRIVER, "chromedriver")
  : ["/usr/bin/chromedriver", "/usr/local/bin/chromedriver"].find((p) => existsSync(p))
    || Bun.which("chromedriver");
if (!chrome || !driver || !existsSync(join(dist, "index.html"))) {
  throw new Error(`browser prerequisites missing: chrome=${chrome} driver=${driver} dist=${existsSync(join(dist, "index.html"))}`);
}
const version = (bin) => Bun.spawnSync([bin, "--version"], { stdout: "pipe", stderr: "pipe" }).stdout.toString().trim();
console.log(`browser check tools: chrome=${chrome} (${version(chrome)}), driver=${driver}`);

const TEST_KEY = "ci9-" + randomUUID();
const scenario = process.env.SCENARIO;
if (scenario !== "clean" && scenario !== "legacy") throw new Error("expected SCENARIO=clean or legacy");
const labels = await Bun.file(join(root, "assets", "i18n", "en.json")).json();
if (![labels.newTask, labels.startDownload].every((s) => typeof s === "string" && s.trim())) {
  throw new Error("missing newTask or startDownload translation");
}
if (![labels.pushNavTitle, labels.webhookEmptyTitle, labels.webhookAddEndpoint, labels.webhookDeliveryLog]
  .every((s) => typeof s === "string" && s.trim())) {
  throw new Error("missing webhook page translation");
}
if (![labels.showSidebarDevice, labels.settingsCatGeneral]
  .every((s) => typeof s === "string" && s.trim())) {
  throw new Error("missing local settings translation");
}
if (![labels.settingsCatAbout, labels.currentVersion, labels.checkUpdate, labels.autoCheckUpdate,
  labels.updateChannel, labels.silentAutoUpdate, labels.updateRestartNow]
  .every((s) => typeof s === "string" && s.trim())) {
  throw new Error("missing about or removed-update translation");
}
if (![labels.linkedDevicesTitle, labels.addDeviceEntry, labels.webLoginInvalidKey]
  .every((s) => typeof s === "string" && s.trim())) {
  throw new Error("missing local login or paired-device translation");
}
const tokenProtocol = "fluxdown.token." + Buffer.from(TEST_KEY, "utf8").toString("base64url");
let authenticatedUpgrades = 0;
let taskPages = 0;
let createCalls = 0;
const createdTaskId = "fd-ci-new-1";
let sequence = 1;
let previewOk = false;
let createProblem;
let submitted = false;
const preferences = {
  revision: 1,
  values: {
    "general.locale": "en",
    ...(scenario === "legacy" ? {
      "general.update_channel": "frontier",
      "general.auto_check_update": true,
      "general.silent_auto_update": true,
    } : {}),
  },
};
const rpcMethods = [];
const rpcIds = new Set();
const apiPaths = [];
const countCloudNotifyRpc = (methods) => methods.filter((name) => name.startsWith("agent.cloudNotify.")).length;
const cloudNotifyControl = ["system.hello", "agent.cloudNotify.get", "agent.cloudNotify.refresh"];
if (countCloudNotifyRpc(cloudNotifyControl) !== 2) {
  throw new Error("cloud notify RPC counter control failed");
}
const countSyncRpc = (methods) => methods.filter((name) => name.startsWith("agent.sync.")).length;
const syncControl = ["system.hello", "agent.sync.get", "agent.sync.scope"];
if (countSyncRpc(syncControl) !== 2) {
  throw new Error("sync RPC counter control failed");
}
const countRemoteRpc = (methods) => methods.filter((name) => name.startsWith("agent.remote.")).length;
const countRemoteCloudApiPaths = (paths) => paths.filter((path) => path.startsWith("/api/v1/tasks/")).length;
const countAvatarApiPaths = (paths) => paths.filter((path) => path.startsWith("/api/v1/avatars/")).length;
const remoteControl = ["system.hello", "agent.remote.list", "agent.remote.reconnect"];
const countRemovedUpdateRpc = (methods) => methods.filter((name) => name.startsWith("agent.update.")).length;
const removedUpdateControl = ["system.hello", "agent.update.check", "agent.update.install"];
if (countRemovedUpdateRpc(removedUpdateControl) !== 2) {
  throw new Error("removed official update RPC counter control failed");
}
if (countRemoteRpc(remoteControl) !== 2) {
  throw new Error("remote RPC counter control failed");
}
const countRemovedAccountRpc = (methods) => methods.filter((name) =>
  name === "agent.session.get"
  || name.startsWith("agent.auth.")
  || name.startsWith("agent.profile.")
  || name.startsWith("agent.device.")
  || name.startsWith("agent.plan.")
  || name.startsWith("agent.order.")
  || name.startsWith("agent.referral.")
  || name.startsWith("agent.cloud.endpoint")).length;
const removedAccountControl = [
  "system.hello", "agent.session.get", "agent.auth.login", "agent.profile.changeNickname",
  "agent.device.list", "agent.plan.list", "agent.order.create", "agent.referral.validate",
  "agent.cloud.endpointGet", "agent.cloud.endpointSet",
];
if (countRemovedAccountRpc(removedAccountControl) !== 9) {
  throw new Error("removed account RPC counter control failed");
}
let server;
const rpcFrame = (id, result) => JSON.stringify({ jsonrpc: "2.0", id, result });
const rpcError = (id, code, message) => JSON.stringify({ jsonrpc: "2.0", id, error: { code, message } });
const fixtureTask = () => ({
  taskId: "fd-ci-task-1",
  url: `${server.url.origin}/fixture/fd-ci-before.bin`,
  fileName: "fd-ci-before.bin",
  saveDir: "/tmp",
  status: 1,
  downloadedBytes: 0,
  totalBytes: 1024,
  createdAt: "1",
});
// Legacy cloud account/snapshot fields are kept only for the legacy scenario:
// they must be ignored by Web and must never trigger removed account RPCs or avatar fetches.
const legacyAccountSession = {
  user: {
    id: "legacy-cloud-account", email: "legacy@example.invalid", nickname: "Legacy Cloud",
    plan: "pro", status: "active", createdAt: "", lastLoginAt: null, originId: null,
    originIdChanged: false, membershipOrdinal: 1, hasPassword: true, avatarUrl: null,
  },
  entitlements: {},
  currentPlan: null,
  device: {
    id: "legacy-cloud-row", deviceId: "legacy-cloud-device", name: "Legacy Cloud Device",
    platform: "linux", createdAt: "", lastSeenAt: "", lastIp: null, appVersion: null,
    isOnline: false, isCurrent: true,
  },
};
const newTask = () => ({
  ...fixtureTask(),
  taskId: createdTaskId,
  fileName: "fd-ci-after.bin",
  url: fixtureUrl,
});
let tasks = [];
const snapshot = () => ({
  epoch: "ci",
  sequence,
  body: {
    role: "agent",
    snapshot: {
      ...(scenario === "legacy" ? {
        cloudNotify: {
          reporting: false, includeUrl: false, includeSaveDir: false,
          catalog: [], overview: null, loading: false, lastErrorReason: null,
          updatedAtUnixMs: null, recentDeliveries: [], recentNextCursor: null,
        },
        sync: { enabled: false, revision: 0, dirtyKeys: [], lastError: null, connected: false },
        remoteTasks: [{
          id: "legacy-remote-task", fromDevice: "old-device", toDevice: "legacy-device",
          url: "http://127.0.0.1/legacy", saveDir: "/tmp", fileName: "legacy.bin",
          status: "downloading", totalBytes: 1, downloadedBytes: 0, speed: 0,
          progress: 0, error: null, createdAt: "1", updatedAt: "1",
        }],
        update: {
          phase: "idle", currentVersion: "0.0.0-local", channel: "stable", latestVersion: "",
          hasUpdate: false, installKind: "docker", assetName: "", assetSize: 0,
          downloadedBytes: 0, installPending: false, downloadUrl: "", releasePageUrl: "",
          notes: [], errorDetail: "", checkedAtMs: 0,
        },
      } : {}),
      daemonConnected: true,
      // This is an AppShell fixture. RPC reducer tests alone do not exercise
      // preferences, shell controls, the download table or the status bar.
      preferences,
      daemon: {
        tasks: [], taskTotal: tasks.length, taskRuntime: {},
        queues: [], queuePositions: [], queueTotal: 0, groups: [],
        config: { revision: 1, values: { default_save_dir: "/tmp" } },
        rssSources: [], rssItemRevisions: {}, plugins: [], components: [],
        webhookDeliveries: [], priority: [], pendingSelections: [],
        runtimeStats: {
          activeTasks: 1, pendingTasks: 0, totalDownloadBps: 0, totalUploadBps: 0,
          diskFreeBytes: null, saveDir: "/tmp", retryPendingTasks: 0, localWorkCount: 0,
        },
      },
      gateway: {
        takeoverEnabled: false, jsonrpcEnabled: true, apiEnabled: true, corsEnabled: false,
        userTokenConfigured: true, port: server.port, portEditable: false,
        lanEnabled: false, lanActive: false,
      },
      shell: { trayAvailable: false, trayUnavailableReason: null, resident: false },
      power: { armedDelaySecs: null, countdownRemainingSecs: null },
      ...(scenario === "legacy" ? {
        cloudConnection: { state: "connected" },
      } : {}),
      linkedDevices: [],
      pendingCaptures: [],
      linkPairingRequests: [],
      linkDiscovered: [],
      session: scenario === "legacy" ? legacyAccountSession : null,
    },
  },
});
const page = (section) => ({
  epoch: "ci",
  sequence,
  section,
  total: section === "tasks" ? tasks.length : 0,
  ...(section === "tasks" ? { tasks } : { queue: [] }),
});
const json = (value, status = 200) => new Response(JSON.stringify(value), {
  status,
  headers: { "content-type": "application/json" },
});

// Only accept the local, non-paused single-item request issued by the primary action.
function invalidCreate(params) {
  if (!submitted) return "create before confirmation";
  if (!previewOk) return "missing single-file preview";
  if (createCalls !== 1) return "duplicate createMany";
  if (typeof params?.batchId !== "string" || !params.batchId.trim()) return "invalid batchId";
  if (!Array.isArray(params.items) || params.items.length !== 1 || params.items[0]?.url !== fixtureUrl) {
    return "invalid createMany items";
  }
  const common = params.common;
  if (typeof common?.saveDir !== "string" || !common.saveDir.trim() || common.startPaused !== false) {
    return "invalid saveDir or startPaused";
  }
  if (tasks.some((t) => t.taskId === createdTaskId || t.url === fixtureUrl)) return "task already exists";
  return null;
}

server = Bun.serve({
  port: 0,
  hostname: "127.0.0.1",
  fetch(request, srv) {
    const url = new URL(request.url);
    apiPaths.push(url.pathname);
    if (url.pathname === "/rpc") {
      const protocols = (request.headers.get("sec-websocket-protocol") ?? "").split(",").map((v) => v.trim());
      if (!protocols.includes("fluxdown.rpc.v1")) return json({ error: "rpc subprotocol required" }, 400);
      if (!protocols.includes(tokenProtocol)) return json({ error: "unauthorized" }, 401);
      if (srv.upgrade(request, { headers: { "Sec-WebSocket-Protocol": "fluxdown.rpc.v1" } })) {
        authenticatedUpgrades += 1;
        return;
      }
      return json({ error: "upgrade failed" }, 400);
    }
    if (url.pathname === "/api/v1/setup/status") {
      return json({ setupRequired: false, minLength: 8, needsBootstrap: false });
    }
    if (url.pathname === "/ping") return json({ language: "" });
    if (url.pathname === "/api/v1/info") {
      return request.headers.get("authorization") === `Bearer ${TEST_KEY}` ? json({}) : json({ error: "unauthorized" }, 401);
    }
    if (url.pathname === "/api/v1/setup") return json({ error: "already configured" }, 409);
    if (url.pathname.startsWith("/api/")) return json({ error: "unknown test API" }, 404);
    const rel = url.pathname === "/" ? "index.html" : url.pathname.replace(/^\/+/, "");
    if (existsSync(join(dist, rel))) return new Response(Bun.file(join(dist, rel)));
    return new Response(Bun.file(join(dist, "index.html")));
  },
  websocket: {
    message(ws, message) {
      let frame;
      try { frame = JSON.parse(String(message)); } catch { return; }
      const method = frame?.method;
      const id = frame?.id;
      if (typeof method !== "string") return;
      rpcMethods.push(method);
      if (id !== undefined) rpcIds.add(String(id));
      let response;
      if (method === "system.hello") {
        response = rpcFrame(id, {
          role: "agent", serviceName: "fluxdown-agent", serviceVersion: "0.0.0-local",
          protocolVersion: 36, instanceId: "ci-agent",
          capabilities: scenario === "legacy" ? ["agent.remoteTasks", "agent.remoteBatch"] : [],
        });
      } else if (method === "system.snapshot") {
        response = rpcFrame(id, snapshot());
      } else if (method === "system.taskPage") {
        const section = frame?.params?.section;
        if (section !== "tasks" && section !== "queue") {
          response = rpcError(id, -32602, "unknown table section");
        } else {
          if (section === "tasks" && id !== undefined) taskPages += 1;
          response = rpcFrame(id, page(section));
        }
      } else if (method === "system.ping") {
        response = rpcFrame(id, {});
      } else if (method === "daemon.siteAuth.match") {
        response = rpcFrame(id, null);
      } else if (method === "daemon.fs.defaultFileExists") {
        response = rpcFrame(id, false);
      } else if (method === "daemon.link.probe" && frame.params?.url === fixtureUrl) {
        response = rpcFrame(id, {
          verdict: "resource", finalUrl: fixtureUrl, fileName: "fd-ci-after.bin",
          mime: "application/octet-stream", totalBytes: 1024,
        });
      } else if (method === "daemon.group.resolvePreview") {
        // An ordinary URL is not a multi-file manifest. Do not rely on the error fallback.
        if (id === undefined || frame.params?.url !== fixtureUrl) {
          response = rpcError(id, -32602, "unexpected preview");
        } else {
          previewOk = true;
          response = rpcFrame(id, { name: "", sourceUrl: fixtureUrl, error: "", items: [] });
        }
      } else if (method === "agent.preferences.patch" && frame.params?.sync === false) {
        Object.assign(preferences.values, frame.params.values);
        preferences.revision += 1;
        response = rpcFrame(id, { ok: true, revision: preferences.revision });
      } else if (method === "daemon.task.createMany") {
        createCalls += 1;
        createProblem = id === undefined ? "missing request id" : invalidCreate(frame.params);
        if (createProblem) {
          response = rpcError(id, -32602, createProblem);
        } else {
          const task = newTask();
          tasks = [...tasks, task];
          const previous = sequence;
          sequence += 1;
          ws.send(rpcFrame(id, { results: [{ taskId: task.taskId }] }));
          ws.send(JSON.stringify({
            method: "service.event",
            params: {
              epoch: "ci", previous, sequence,
              event: { service: "agent", event: { type: "daemon", data: { type: "taskChanged", data: task } } },
            },
          }));
          return;
        }
      } else if (method.startsWith("daemon.task.list")) {
        response = rpcFrame(id, { tasks, total: tasks.length });
      } else {
        response = rpcError(id, -32601, `unsupported test method: ${method}`);
      }
      if (id !== undefined) ws.send(response);
    },
  },
});
if (scenario === "legacy") {
  legacyAccountSession.user.avatarUrl = `${server.url.origin}/api/v1/avatars/legacy-account.png`;
}
// Anything depending on the ephemeral port must run after Bun.serve.
const fixtureUrl = `${server.url.origin}/fixture/fd-ci-after.bin`;
tasks = [fixtureTask()];
if (("sync" in snapshot().body.snapshot) !== (scenario === "legacy")) {
  throw new Error("snapshot sync field scenario mismatch");
}
if (("remoteTasks" in snapshot().body.snapshot) !== (scenario === "legacy")) {
  throw new Error("snapshot legacy remoteTasks scenario mismatch");
}

const freePort = () => {
  const listener = Bun.listen({ hostname: "127.0.0.1", port: 0, socket: { data() {} } });
  const port = listener.port;
  listener.stop(true);
  return port;
};
const driverPort = freePort();
const profile = await mkdtemp(join(tmpdir(), "fluxdown-web-check-"));
const child = Bun.spawn([driver, `--port=${driverPort}`], { stdout: "ignore", stderr: "pipe" });
const base = `http://127.0.0.1:${driverPort}`;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function wd(method, path, body) {
  const response = await fetch(`${base}${path}`, {
    method,
    headers: { "content-type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok || data.value?.error) {
    // WebDriver responses can contain the input value or application text.
    const kind = String(data.value?.error ?? "request failed").replace(/[^a-z ]/gi, "").slice(0, 64);
    throw new Error(`WebDriver ${method} ${path.split("/").at(-1)}: ${response.status} ${kind}`);
  }
  return data.value;
}
const summary = [];
let sessionId;
let lastObserved;
let downloadUi;
let stage = "driver";
const countRpc = (name) => rpcMethods.filter((method) => method === name).length;
function diagnostics() {
  return {
    scenario, stage, setupRequested: apiPaths.includes("/api/v1/setup/status"),
    rpcRequested: apiPaths.includes("/rpc"), upgrades: authenticatedUpgrades,
    hello: countRpc("system.hello"), snapshot: countRpc("system.snapshot"),
    taskPages, allPages: countRpc("system.taskPage"),
    previews: countRpc("daemon.group.resolvePreview"), previewOk, createCalls,
    createProblem: createProblem ?? null, download: downloadUi ?? null,
    assistant: rpcMethods.filter((name) => name.startsWith("agent.assistant.")).length,
    cloudNotify: countCloudNotifyRpc(rpcMethods),
    cloudNotifyControl: countCloudNotifyRpc(cloudNotifyControl),
    sync: countSyncRpc(rpcMethods),
    syncControl: countSyncRpc(syncControl),
    remote: countRemoteRpc(rpcMethods),
    remoteControl: countRemoteRpc(remoteControl),
    removedAccount: countRemovedAccountRpc(rpcMethods),
    removedAccountControl: countRemovedAccountRpc(removedAccountControl),
    remoteCloudApiPaths: countRemoteCloudApiPaths(apiPaths),
    avatarApiPaths: countAvatarApiPaths(apiPaths),
    cloudApiPaths: apiPaths.filter((path) => path.startsWith("/api/v1/notifications")
      || path.startsWith("/api/v1/sync/") || path === "/api/v1/devices/current").length,
    ui: lastObserved ?? null,
  };
}

// Read the real DOM. ChromeDriver returns a W3C element reference for the requested
// control. Never assign a React input value, synthesize a click or submit a form here.
async function readDownloads(target = "") {
  const { control, ...state } = await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `
      const [target, openLabel, startLabel, url] = arguments;
      const visible = el => !!el && el.getClientRects().length > 0 &&
        getComputedStyle(el).visibility !== "hidden" && el.getBoundingClientRect().width > 0;
      const ready = el => visible(el) && !el.disabled && !el.readOnly &&
        el.getAttribute("aria-disabled") !== "true";
      const openings = [...document.querySelectorAll("header button[aria-label]")]
        .filter(b => visible(b) && b.getAttribute("aria-label") === openLabel);
      const input = document.getElementById("new-download-urls");
      const dialog = input?.closest('[role="dialog"]');
      // SplitButton also renders an icon-only menu button with the same aria-label.
      // Only the primary button has the visible single-download label.
      const starts = dialog ? [...dialog.querySelectorAll("button")]
        .filter(b => visible(b) && b.innerText.trim() === startLabel) : [];
      const rows = [...document.querySelectorAll('main [role="row"]')].filter(visible);
      const count = name => rows.filter(row => row.innerText.includes(name)).length;
      const state = {
        onDownloads: location.pathname === "/" && !!document.querySelector('nav[aria-label="Activity"]'),
        openButtons: openings.length, startButtons: starts.length,
        dialogs: [...document.querySelectorAll('[role="dialog"],[role="alertdialog"]')].filter(visible).length,
        input: visible(input), urlMatches: input?.value === url,
        canStart: starts.length === 1 && ready(starts[0]),
        beforeRows: count("fd-ci-before.bin"), afterRows: count("fd-ci-after.bin"),
        assistantUi: !!document.querySelector("[data-assistant-trigger], #assistant-panel"),
        errors: window.__fdErrors ?? [],
      };
      let control = null;
      if (target === "open" && openings.length === 1 && ready(openings[0])) control = openings[0];
      if (target === "input" && visible(dialog) && ready(input)) control = input;
      if (target === "start" && state.urlMatches && state.canStart) control = starts[0];
      return { ...state, control };
    `,
    args: [target, labels.newTask, labels.startDownload, fixtureUrl],
  });
  downloadUi = state;
  if (createProblem) throw new Error(createProblem);
  if (state.errors.length) throw new Error("uncaught browser error");
  if (state.assistantUi || rpcMethods.some((m) => m.startsWith("agent.assistant."))) {
    throw new Error("assistant UI or RPC observed");
  }
  if (countCloudNotifyRpc(rpcMethods) !== 0) throw new Error("cloud notify RPC observed");
  if (countSyncRpc(rpcMethods) !== 0) throw new Error("sync RPC observed");
  if (countRemoteRpc(rpcMethods) !== 0) throw new Error("cloud remote RPC observed");
  if (countRemovedAccountRpc(rpcMethods) !== 0) throw new Error("removed cloud account RPC observed");
  if (countRemoteCloudApiPaths(apiPaths) !== 0) throw new Error("cloud remote HTTP request observed");
  if (countAvatarApiPaths(apiPaths) !== 0) throw new Error("legacy avatar HTTP request observed");
  if (apiPaths.some((path) => path.startsWith("/api/v1/notifications"))) {
    throw new Error("cloud notification HTTP request observed");
  }
  if (state.afterRows > 1 || createCalls > 1) throw new Error("duplicate task or request");
  if (!submitted && (state.afterRows || createCalls)) throw new Error("task created before submit");
  return control?.["element-6066-11e4-a52e-4f735466cecf"];
}

async function waitForControl(target) {
  stage = "wait-" + target;
  for (let n = 0; n < 80; n += 1) {
    const id = await readDownloads(target);
    if (id) return id;
    await sleep(125);
  }
  throw new Error("missing or disabled download control");
}

const click = (id) => wd("POST", `/session/${sessionId}/element/${id}/click`, {});
const onTaskList = () => downloadUi.onDownloads && downloadUi.dialogs === 0 &&
  !downloadUi.input && downloadUi.beforeRows === 1;

try {
  for (let attempt = 0; attempt < 50; attempt += 1) {
    try { await fetch(`${base}/status`); break; } catch { await sleep(100); }
  }
  const created = await wd("POST", "/session", {
    capabilities: { alwaysMatch: { browserName: "chrome", "goog:chromeOptions": {
      binary: chrome,
      args: ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", `--user-data-dir=${profile}`, "--window-size=1280,900", "about:blank"],
    } } },
  });
  sessionId = created.sessionId;
  stage = "login-form";
  await wd("POST", `/session/${sessionId}/timeouts`, { implicit: 5000 });
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/` });
  if (scenario === "legacy") {
    await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `localStorage.setItem('fluxdown.chromeLayout', JSON.stringify({ railTop: ['rss', 'assistantPanel', 'assistant', 'downloads', 'webhooks'], railBottom: [], titleLeading: [], titleTrailing: [], statusLeading: [], statusTrailing: [], hidden: [] })); return true;`,
      args: [],
    });
    await wd("POST", `/session/${sessionId}/refresh`, {});
  }
  // Capture runtime errors before the click. Only report a category and
  // allow-listed property names, never page text, raw WS frames or credentials.
  await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `
      window.__fdErrors = [];
      const record = (kind, err) => {
        if (window.__fdErrors.length >= 3) return;
        const message = String(err?.message || "");
        const field = ["general.locale", "values", "saveDir", "length", "filter", "map"]
          .find(key => message.includes("'" + key + "'"));
        window.__fdErrors.push({ kind, typeError: err?.name === "TypeError", field: field || null });
      };
      window.addEventListener("error", e => record("error", e.error));
      window.addEventListener("unhandledrejection", e => record("rejection", e.reason));
      return true;
    `,
    args: [],
  });
  stage = "login-invalid";
  const invalidInput = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "#access-key" });
  const invalidInputId = invalidInput["element-6066-11e4-a52e-4f735466cecf"];
  const invalidKey = "wrong-ci-key-1234";
  await wd("POST", `/session/${sessionId}/element/${invalidInputId}/value`, { text: invalidKey, value: [...invalidKey] });
  const invalidSubmit = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "button[type=submit]" });
  const invalidSubmitId = invalidSubmit["element-6066-11e4-a52e-4f735466cecf"];
  if (!invalidSubmitId) throw new Error("missing login submit button");
  await click(invalidSubmitId);
  let invalidObserved;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    invalidObserved = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `return {
        path: location.pathname,
        rejected: document.body.innerText.includes(arguments[0]),
        errors: window.__fdErrors ?? [],
      };`,
      args: [labels.webLoginInvalidKey],
    });
    if (invalidObserved.path === "/login" && invalidObserved.rejected) break;
    await sleep(250);
  }
  if (!invalidObserved || invalidObserved.path !== "/login" || !invalidObserved.rejected) {
    throw new Error("invalid local access key was not rejected on the login page");
  }
  if (invalidObserved.errors.length) throw new Error("uncaught browser error");
  stage = "login-form";
  const input = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "#access-key" });
  const elementId = input["element-6066-11e4-a52e-4f735466cecf"];
  await wd("POST", `/session/${sessionId}/element/${elementId}/clear`, {});
  await wd("POST", `/session/${sessionId}/element/${elementId}/value`, { text: TEST_KEY, value: [...TEST_KEY] });
  const submit = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "button[type=submit]" });
  const submitId = submit["element-6066-11e4-a52e-4f735466cecf"];
  if (!submitId) throw new Error("missing login submit button");
  stage = "login-submit";
  await wd("POST", `/session/${sessionId}/element/${submitId}/click`, {});
  stage = "wait-for-shell";
  let observed;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    observed = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `return {
        path: ["/login", "/setup", "/"].includes(location.pathname) ? location.pathname : "other",
        nav: !!document.querySelector('nav[aria-label="Activity"]'),
        task: Array.from(document.querySelectorAll('main [role="row"], main [title="fd-ci-before.bin"]'))
          .some(el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden"
            && el.innerText.includes("fd-ci-before.bin")),
        navOrder: [...document.querySelectorAll('nav[aria-label="Activity"] a')].map((link) => new URL(link.href).pathname),
        accountNav: [...document.querySelectorAll('nav[aria-label="Activity"] a')]
          .some((link) => new URL(link.href).pathname === "/settings/account"),
        legacyAccountVisible: /Legacy Cloud|legacy@example\\.invalid/.test(document.body.innerText),
        trigger: !!document.querySelector('[data-assistant-trigger]'),
        panel: !!document.querySelector('#assistant-panel'),
        hasAlert: !!document.querySelector('[role="alert"]'),
        blank: !document.body.innerText.trim(),
        errors: window.__fdErrors ?? []
      };`,
      args: [],
    });
    lastObserved = observed;
    if (observed.path !== "/login" && observed.path !== "/setup" && observed.task && observed.nav) break;
    await sleep(250);
  }
  if (!observed || observed.path === "/login" || observed.path === "/setup") throw new Error("login did not leave /login or /setup");
  if (!observed.nav) throw new Error("Activity navigation missing");
  if (!observed.task) throw new Error("fixture task not visible");
  if (observed.accountNav) throw new Error("cloud account navigation entry present");
  if (observed.legacyAccountVisible) throw new Error("legacy cloud account rendered as local UI");
  stage = "layout";
  const rssAt = observed.navOrder.indexOf("/rss");
  const downloadsAt = observed.navOrder.indexOf("/");
  if (scenario === "legacy" && !(rssAt >= 0 && downloadsAt > rssAt)) throw new Error("legacy layout order not restored");
  if (scenario === "clean" && !(downloadsAt >= 0 && rssAt > downloadsAt)) throw new Error("clean layout order unexpected");
  if (observed.trigger || observed.panel) throw new Error("assistant UI present after login");
  if (authenticatedUpgrades < 1 || taskPages < 1) throw new Error("missing authenticated task page");
  stage = "shortcuts";
  await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `
      window.__assistantKeyEvents = { ctrl: false, meta: false };
      window.addEventListener("keydown", e => {
        if (e.key.toLowerCase() !== "k") return;
        if (e.ctrlKey) window.__assistantKeyEvents.ctrl = true;
        if (e.metaKey) window.__assistantKeyEvents.meta = true;
      }, true);
    `,
    args: [],
  });
  const press = async (modifier) => {
    await wd("POST", `/session/${sessionId}/actions`, { actions: [{ type: "key", id: "keyboard", actions: [
      { type: "keyDown", value: modifier }, { type: "keyDown", value: "k" },
      { type: "keyUp", value: "k" }, { type: "keyUp", value: modifier },
    ] }] });
  };
  for (const [key, modifier] of [["ctrl", "\uE009"], ["meta", "\uE03D"]]) {
    stage = "shortcut-" + key;
    await press(modifier);
    const delivered = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: "return window.__assistantKeyEvents?.[arguments[0]] === true;",
      args: [key],
    });
    if (!delivered) throw new Error("modified K not delivered");
    await readDownloads();
    if (!onTaskList()) throw new Error("shortcut left the task list or opened a dialog");
  }

  // DownloadsTitleBar opens NewDownloadDialog. Ctrl+N is a browser shortcut.
  const openId = await waitForControl("open");
  stage = "click-open";
  await click(openId);
  const urlId = await waitForControl("input");
  stage = "type-url";
  await wd("POST", `/session/${sessionId}/element/${urlId}/value`, { text: fixtureUrl, value: [...fixtureUrl] });
  const startId = await waitForControl("start");
  stage = "click-start";
  submitted = true;
  await click(startId);

  // A successful response alone cannot prove that the application applied taskChanged.
  let createdVisible = false;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    stage = createCalls ? "wait-rows" : previewOk ? "wait-create" : "wait-preview";
    await readDownloads();
    if (createCalls === 1 && onTaskList() && downloadUi.afterRows === 1) {
      createdVisible = true;
      break;
    }
    await sleep(250);
  }
  if (!createdVisible) throw new Error("expected one new row, one old row and a closed dialog");
  stage = "verify-result";
  await readDownloads();
  if (createCalls !== 1 || !previewOk || !onTaskList() || downloadUi.afterRows !== 1) {
    throw new Error("download result changed or request missing");
  }
  stage = "webhooks-page";
  const webhookLink = await wd("POST", `/session/${sessionId}/element`, {
    using: "css selector",
    value: 'nav[aria-label="Activity"] a[href="/webhooks"]',
  });
  const webhookLinkId = webhookLink["element-6066-11e4-a52e-4f735466cecf"];
  if (!webhookLinkId) throw new Error("missing webhooks route link");
  await click(webhookLinkId);
  let webhookUi;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    webhookUi = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `
        const [title, emptyTitle, addLabel, logTitle] = arguments;
        const visible = el => !!el && el.getClientRects().length > 0 &&
          getComputedStyle(el).visibility !== "hidden" && el.getBoundingClientRect().width > 0;
        const text = el => (el.innerText || "").trim();
        return {
          path: location.pathname,
          title: [...document.querySelectorAll("h1")].some(el => visible(el) && text(el) === title),
          empty: document.body.innerText.includes(emptyTitle),
          add: [...document.querySelectorAll("button")].some(el => visible(el) && text(el) === addLabel),
          log: document.body.innerText.includes(logTitle),
          tabs: [...document.querySelectorAll('[role="tab"],[role="tablist"]')].filter(visible).length,
          cloudUi: /fluxcloud|cloud push/i.test(document.body.innerText),
          assistantUi: !!document.querySelector("[data-assistant-trigger], #assistant-panel"),
          errors: window.__fdErrors ?? [],
        };
      `,
      args: [labels.pushNavTitle, labels.webhookEmptyTitle, labels.webhookAddEndpoint, labels.webhookDeliveryLog],
    });
    if (webhookUi.path === "/webhooks" && webhookUi.title && webhookUi.empty && webhookUi.add && webhookUi.log) break;
    await sleep(250);
  }
  if (!webhookUi || webhookUi.path !== "/webhooks" || !webhookUi.title || !webhookUi.empty
    || !webhookUi.add || !webhookUi.log) {
    throw new Error("local webhook page not rendered");
  }
  if (webhookUi.tabs !== 0) throw new Error("legacy cloud tabs still rendered");
  if (webhookUi.cloudUi) throw new Error("cloud push UI observed");
  if (webhookUi.assistantUi) throw new Error("assistant UI present on webhooks page");
  if (webhookUi.errors.length) throw new Error("uncaught browser error");
  if (countCloudNotifyRpc(rpcMethods) !== 0) throw new Error("cloud notify RPC observed");
  if (countSyncRpc(rpcMethods) !== 0) throw new Error("sync RPC observed");
  if (countRemoteRpc(rpcMethods) !== 0) throw new Error("cloud remote RPC observed");
  if (countRemovedAccountRpc(rpcMethods) !== 0) throw new Error("removed cloud account RPC observed");
  if (countRemoteCloudApiPaths(apiPaths) !== 0) throw new Error("cloud remote HTTP request observed");
  if (countAvatarApiPaths(apiPaths) !== 0) throw new Error("legacy avatar HTTP request observed");
  if (apiPaths.some((path) => path.startsWith("/api/v1/notifications"))) {
    throw new Error("cloud notification HTTP request observed");
  }
  const hello = rpcMethods.filter((method) => method === "system.hello").length;
  const snapshots = rpcMethods.filter((method) => method === "system.snapshot").length;
  const pages = rpcMethods.filter((method) => method === "system.taskPage").length;
  if (hello < 1 || snapshots < 1 || pages < 1) throw new Error("required RPC methods missing");
  stage = "settings-save";
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/settings/general` });
  let settingsUi;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    settingsUi = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `
        const [title, label] = arguments;
        const visible = el => !!el && el.getClientRects().length > 0 &&
          getComputedStyle(el).visibility !== "hidden" && el.getBoundingClientRect().width > 0;
        const control = [...document.querySelectorAll('button[role="switch"]')]
          .find(el => visible(el) && el.getAttribute("aria-label") === label);
        return {
          path: location.pathname,
          title: [...document.querySelectorAll("h1")].some(el => visible(el) && (el.innerText || "").trim() === title),
          hasSwitch: !!control,
          checked: control?.getAttribute("aria-checked"),
          disabled: control?.disabled ?? true,
          errors: window.__fdErrors ?? [],
        };
      `,
      args: [labels.settingsCatGeneral, labels.showSidebarDevice],
    });
    if (settingsUi.path === "/settings/general" && settingsUi.title && settingsUi.hasSwitch && !settingsUi.disabled) break;
    await sleep(250);
  }
  if (!settingsUi || settingsUi.path !== "/settings/general" || !settingsUi.title || !settingsUi.hasSwitch || settingsUi.disabled) {
    throw new Error("local settings page not rendered");
  }
  if (settingsUi.errors.length) throw new Error("uncaught browser error");
  if (settingsUi.checked !== "false") throw new Error("local preference fixture unexpected");
  const settingsSwitch = await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `
      const label = arguments[0];
      return [...document.querySelectorAll('button[role="switch"]')]
        .find(el => el.getAttribute("aria-label") === label) ?? null;
    `,
    args: [labels.showSidebarDevice],
  });
  const settingsSwitchId = settingsSwitch?.["element-6066-11e4-a52e-4f735466cecf"];
  if (!settingsSwitchId) throw new Error("missing local preference switch");
  await click(settingsSwitchId);
  for (let attempt = 0; attempt < 80; attempt += 1) {
    if (preferences.values["ui.show_sidebar_devices"] === true) break;
    await sleep(250);
  }
  if (preferences.values["ui.show_sidebar_devices"] !== true) throw new Error("local preference was not saved");
  stage = "settings-reload";
  await wd("POST", `/session/${sessionId}/refresh`, {});
  let reloadedSettings;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    reloadedSettings = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `
        const [title, label] = arguments;
        const visible = el => !!el && el.getClientRects().length > 0 &&
          getComputedStyle(el).visibility !== "hidden" && el.getBoundingClientRect().width > 0;
        const control = [...document.querySelectorAll('button[role="switch"]')]
          .find(el => visible(el) && el.getAttribute("aria-label") === label);
        return {
          path: location.pathname,
          title: [...document.querySelectorAll("h1")].some(el => visible(el) && (el.innerText || "").trim() === title),
          hasSwitch: !!control,
          checked: control?.getAttribute("aria-checked"),
          disabled: control?.disabled ?? true,
          errors: window.__fdErrors ?? [],
        };
      `,
      args: [labels.settingsCatGeneral, labels.showSidebarDevice],
    });
    if (reloadedSettings.path === "/settings/general" && reloadedSettings.title && reloadedSettings.hasSwitch
      && reloadedSettings.checked === "true" && !reloadedSettings.disabled) break;
    await sleep(250);
  }
  if (!reloadedSettings || reloadedSettings.path !== "/settings/general" || !reloadedSettings.title
    || !reloadedSettings.hasSwitch || reloadedSettings.checked !== "true" || reloadedSettings.disabled) {
    throw new Error("local preference did not survive reload");
  }
  if (reloadedSettings.errors.length) throw new Error("uncaught browser error");
  stage = "settings-account-local";
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/settings/account` });
  let accountSettingsUi;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    accountSettingsUi = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `return {
        path: location.pathname,
        title: [...document.querySelectorAll("h1")].some((el) => (el.innerText || "").trim() === arguments[0]),
        addDevice: document.body.innerText.includes(arguments[1]),
        cloudAccountVisible: /Sign in to FluxDown|Legacy Cloud|legacy@example\\.invalid/i.test(document.body.innerText),
        errors: window.__fdErrors ?? [],
      };`,
      args: [labels.linkedDevicesTitle, labels.addDeviceEntry],
    });
    if (accountSettingsUi.path === "/settings/account" && accountSettingsUi.title
      && accountSettingsUi.addDevice) break;
    await sleep(250);
  }
  if (!accountSettingsUi || accountSettingsUi.path !== "/settings/account"
    || !accountSettingsUi.title || !accountSettingsUi.addDevice) {
    throw new Error("local paired-device settings page not rendered");
  }
  if (accountSettingsUi.cloudAccountVisible) throw new Error("cloud account UI still rendered on account route");
  if (accountSettingsUi.errors.length) throw new Error("uncaught browser error");
  stage = "settings-about-local";
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/settings/about` });
  let aboutSettingsUi;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    aboutSettingsUi = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `
        const [title, versionLabel, forbiddenLabels] = arguments;
        const visible = el => !!el && el.getClientRects().length > 0 &&
          getComputedStyle(el).visibility !== "hidden" && el.getBoundingClientRect().width > 0;
        const text = document.body.innerText || "";
        return {
          path: location.pathname,
          title: [...document.querySelectorAll("h1")].some(el => visible(el) && (el.innerText || "").trim() === title),
          version: text.includes(versionLabel),
          updateLabels: forbiddenLabels.filter(label => text.includes(label)),
          errors: window.__fdErrors ?? [],
        };
      `,
      args: [labels.settingsCatAbout, labels.currentVersion, [
        labels.checkUpdate, labels.autoCheckUpdate, labels.updateChannel,
        labels.silentAutoUpdate, labels.updateRestartNow,
      ]],
    });
    if (aboutSettingsUi.path === "/settings/about" && aboutSettingsUi.title && aboutSettingsUi.version) break;
    await sleep(250);
  }
  if (!aboutSettingsUi || aboutSettingsUi.path !== "/settings/about"
    || !aboutSettingsUi.title || !aboutSettingsUi.version) {
    throw new Error("about/version settings page not rendered");
  }
  if (aboutSettingsUi.updateLabels.length > 0) {
    throw new Error(`official update settings still rendered: ${aboutSettingsUi.updateLabels.join(", ")}`);
  }
  if (aboutSettingsUi.errors.length) throw new Error("uncaught browser error");
  if (scenario === "legacy" && preferences.values["general.update_channel"] !== "frontier") {
    throw new Error("legacy update preference was rewritten instead of ignored");
  }
  stage = "settings-return";
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/` });
  let reloadedTask = false;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    await readDownloads();
    if (onTaskList() && downloadUi.afterRows === 1) {
      reloadedTask = true;
      break;
    }
    await sleep(250);
  }
  if (!reloadedTask) throw new Error("task list missing after reload");
  const cloudNotify = countCloudNotifyRpc(rpcMethods);
  if (cloudNotify !== 0) throw new Error("cloud notify RPC observed");
  const syncRpc = countSyncRpc(rpcMethods);
  if (syncRpc !== 0) throw new Error("sync RPC observed");
  const remoteRpc = countRemoteRpc(rpcMethods);
  if (remoteRpc !== 0) throw new Error("cloud remote RPC observed");
  const removedAccountRpc = countRemovedAccountRpc(rpcMethods);
  if (removedAccountRpc !== 0) throw new Error("removed cloud account RPC observed");
  const removedUpdateRpc = countRemovedUpdateRpc(rpcMethods);
  if (removedUpdateRpc !== 0) throw new Error("removed official update RPC observed");
  const remoteCloudApiPaths = countRemoteCloudApiPaths(apiPaths);
  const avatarApiPaths = countAvatarApiPaths(apiPaths);
  if (avatarApiPaths !== 0) throw new Error("legacy avatar HTTP request observed");
  if (remoteCloudApiPaths !== 0) throw new Error("cloud remote HTTP request observed");
  const cloudApiPaths = apiPaths.filter((path) => path.startsWith("/api/v1/notifications")
    || path.startsWith("/api/v1/sync/") || path === "/api/v1/devices/current").length;
  if (cloudApiPaths !== 0) throw new Error("cloud notification/sync HTTP request observed");
  const report = [
    `scenario=${scenario} login=passed task_visible=passed nav_order=${JSON.stringify(observed.navOrder)}`,
    `hello=${hello} snapshot=${snapshots} taskPage=${pages} tasks_pages=${taskPages} ctrl_k=passed meta_k=passed`,
    `preview=${previewOk} create_calls=${createCalls} created_visible=${createdVisible}`,
    `before_rows=${downloadUi.beforeRows} after_rows=${downloadUi.afterRows} dialogs=${downloadUi.dialogs}`,
    `local_settings_save_reload=passed`,
    `webhooks_page=passed cloud_notify_rpc=${cloudNotify} cloud_notify_control=2 sync_rpc=${syncRpc} sync_control=2 remote_rpc=${remoteRpc} remote_control=2 removed_account_rpc=${removedAccountRpc} removed_update_rpc=${removedUpdateRpc} removed_update_control=2 remote_cloud_api_paths=${remoteCloudApiPaths} avatar_api_paths=${avatarApiPaths} cloud_api_paths=${cloudApiPaths}`,
    `assistant=${diagnostics().assistant} rpc_ids=${rpcIds.size}`,
  ].join(" ");
  summary.push(report);
  console.log("web assistant browser check passed: " + report);
} catch (error) {
  const info = JSON.stringify(diagnostics());
  const reason = error instanceof Error ? error.message : "browser check failed";
  const safeReason = reason.replaceAll(TEST_KEY, "[redacted]").replaceAll(tokenProtocol, "[redacted]")
    .replace(/[\r\n]+/g, " ").slice(0, 160);
  summary.push("FAILED " + safeReason, info);
  console.error("browser check diagnostics: " + info);
  throw new Error(`Web browser check [${scenario}/${stage}] ${safeReason}: ${info}`);
} finally {
  if (process.env.GITHUB_STEP_SUMMARY) {
    try {
      const { appendFile } = await import("node:fs/promises");
      await appendFile(process.env.GITHUB_STEP_SUMMARY,
        `\n## Web assistant browser check — ${scenario}\n\n    ${summary.join("\n    ") || "failed before completion"}\n`);
    } catch {}
  }
  if (sessionId) await wd("DELETE", `/session/${sessionId}`).catch(() => {});
  child.kill();
  server.stop(true);
  await rm(profile, { recursive: true, force: true }).catch(() => {});
}
