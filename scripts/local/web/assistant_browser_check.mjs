// Real Chrome + ChromeDriver smoke check for the built Web shell (CI only).
// The loopback server implements only the login/API/WS handshake needed by the shell.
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
const scenario = process.env.SCENARIO === "legacy" ? "legacy" : "clean";
const tokenProtocol = "fluxdown.token." + Buffer.from(TEST_KEY, "utf8").toString("base64url");
let authenticatedUpgrades = 0;
let taskPages = 0;
let createCalls = 0;
let lastCreateParams;
let createdTaskId = "fd-ci-new-1";
const rpcMethods = [];
const rpcIds = new Set();
const apiPaths = [];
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
const newTask = () => ({
  ...fixtureTask(),
  taskId: createdTaskId,
  fileName: "fd-ci-after.bin",
  url: `${server.url.origin}/fixture/fd-ci-after.bin`,
});
let tasks = [];
const snapshot = () => ({
  epoch: "ci",
  sequence: 1,
  body: {
    role: "agent",
    snapshot: {
      daemonConnected: true,
      // This is an AppShell fixture. RPC reducer tests alone do not exercise
      // preferences, shell controls, the download table or the status bar.
      preferences: { revision: 1, values: {} },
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
      sync: { enabled: false, revision: 0, dirtyKeys: [], lastError: null, connected: false },
      update: {
        phase: "idle", currentVersion: "0.0.0-local", channel: "stable", latestVersion: "",
        hasUpdate: false, installKind: "docker", assetName: "", assetSize: 0,
        downloadedBytes: 0, installPending: false, downloadUrl: "", releasePageUrl: "",
        notes: [], errorDetail: "", checkedAtMs: 0,
      },
      gateway: {
        takeoverEnabled: false, jsonrpcEnabled: true, apiEnabled: true, corsEnabled: false,
        userTokenConfigured: true, port: server.port, portEditable: false,
        lanEnabled: false, lanActive: false,
      },
      shell: { trayAvailable: false, trayUnavailableReason: null, resident: false },
      power: { armedDelaySecs: null, countdownRemainingSecs: null },
      cloudDevices: [],
      linkedDevices: [],
      remoteTasks: [],
      pendingCaptures: [],
      linkPairingRequests: [],
      linkDiscovered: [],
      session: null,
    },
  },
});
const page = (section) => ({
  epoch: "ci",
  sequence: 1,
  section,
  total: section === "tasks" ? tasks.length : 0,
  ...(section === "tasks" ? { tasks } : { queue: [] }),
});
const json = (value, status = 200) => new Response(JSON.stringify(value), {
  status,
  headers: { "content-type": "application/json" },
});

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
          protocolVersion: 36, instanceId: "ci-agent", capabilities: [],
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
      } else if (method === "daemon.task.createMany") {
        createCalls += 1;
        lastCreateParams = frame?.params;
        if (!tasks.some((item) => item.taskId === createdTaskId)) tasks = [...tasks, newTask()];
        response = rpcFrame(id, { results: [{ taskId: createdTaskId }] });
        if (id !== undefined) {
          ws.send(response);
          ws.send(JSON.stringify({ method: "service.event", params: { epoch: "ci", sequence: 2, event: { service: "agent", event: { type: "daemon", data: { type: "taskChanged", data: newTask() } } } } }));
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
tasks = [fixtureTask()];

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
let stage = "driver";
const countRpc = (name) => rpcMethods.filter((method) => method === name).length;
function diagnostics() {
  return {
    stage, setupRequested: apiPaths.includes("/api/v1/setup/status"),
    rpcRequested: apiPaths.includes("/rpc"), upgrades: authenticatedUpgrades,
    hello: countRpc("system.hello"), snapshot: countRpc("system.snapshot"),
    taskPages, allPages: countRpc("system.taskPage"),
    assistant: rpcMethods.filter((name) => name.startsWith("agent.assistant.")).length,
    ui: lastObserved ?? null,
  };
}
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
  const input = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "#access-key" });
  const elementId = input["element-6066-11e4-a52e-4f735466cecf"];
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
  const rssAt = observed.navOrder.indexOf("/rss");
  const downloadsAt = observed.navOrder.indexOf("/");
  if (scenario === "legacy" && !(rssAt >= 0 && downloadsAt > rssAt)) throw new Error("legacy layout order not restored");
  if (scenario === "clean" && !(downloadsAt >= 0 && rssAt > downloadsAt)) throw new Error("clean layout order unexpected");
  if (observed.trigger || observed.panel) throw new Error("assistant UI present after login");
  if (authenticatedUpgrades < 1 || taskPages < 1) throw new Error("missing authenticated task page");
  stage = "shortcuts";
  await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `window.__assistantKeyEvents = []; window.addEventListener('keydown', (event) => window.__assistantKeyEvents.push({ key: event.key, ctrl: event.ctrlKey, meta: event.metaKey }), true); return true;`,
    args: [],
  });
  const press = async (modifier) => {
    await wd("POST", `/session/${sessionId}/actions`, { actions: [{ type: "key", id: "keyboard", actions: [
      { type: "keyDown", value: modifier }, { type: "keyDown", value: "k" },
      { type: "keyUp", value: "k" }, { type: "keyUp", value: modifier },
    ] }] });
  };
  await press("\uE009");
  await press("\uE03D");
  const result = await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `return {
      events: window.__assistantKeyEvents,
      trigger: !!document.querySelector('[data-assistant-trigger]'),
      panel: !!document.querySelector('#assistant-panel')
    };`,
    args: [],
  });
  const ctrl = result.events.find((event) => event.key.toLowerCase() === "k" && event.ctrl);
  const meta = result.events.find((event) => event.key.toLowerCase() === "k" && event.meta);
  if (!ctrl || !meta) throw new Error(`modified K not delivered: ${JSON.stringify(result.events)}`);
  if (result.trigger || result.panel) throw new Error(`assistant UI present: ${JSON.stringify(result)}`);
  if (rpcMethods.some((method) => method.startsWith("agent.assistant."))) throw new Error("assistant RPC method observed");
  stage = "create-download";
  await wd("POST", `/session/${sessionId}/actions`, { actions: [{ type: "key", id: "keyboard", actions: [
    { type: "keyDown", value: "\uE009" }, { type: "keyDown", value: "n" },
    { type: "keyUp", value: "n" }, { type: "keyUp", value: "\uE009" },
  ] }] });
  const urlInput = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "#new-download-urls" });
  const urlId = urlInput["element-6066-11e4-a52e-4f735466cecf"];
  if (!urlId) throw new Error("NewDownloadDialog did not open");
  const fixtureUrl = `${server.url.origin}/fixture/fd-ci-after.bin`;
  await wd("POST", `/session/${sessionId}/element/${urlId}/value`, { text: fixtureUrl, value: [...fixtureUrl] });
  await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `const form = document.querySelector('#new-download-urls')?.closest('form'); if (!form) return false; form.requestSubmit(); return true;`,
    args: [],
  });
  let createdVisible = false;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    createdVisible = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `return Array.from(document.querySelectorAll('main [role="row"], main [title="fd-ci-after.bin"]')).some(el => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden' && el.innerText.includes('fd-ci-after.bin')) && !document.querySelector('#new-download-urls');`,
      args: [],
    });
    if (createdVisible) break;
    await sleep(250);
  }
  if (!createdVisible) throw new Error("created task row not visible after dialog submit");
  if (createCalls !== 1) throw new Error(`expected exactly one createMany call, got ${createCalls}`);
  const params = lastCreateParams;
  if (!params || typeof params.batchId !== "string" || params.batchId.length === 0 || !Array.isArray(params.items) || params.items.length !== 1 || params.items[0]?.url !== fixtureUrl) {
    throw new Error("createMany params invalid");
  }
  if (!params.common || typeof params.common !== "object") throw new Error("createMany common missing");
  if (createdTaskId === "fd-ci-task-1") throw new Error("created task id must differ from fixture");
  const methodCounts = {};
  for (const method of rpcMethods) methodCounts[method] = (methodCounts[method] ?? 0) + 1;
  const hello = rpcMethods.filter((method) => method === "system.hello").length;
  const snapshots = rpcMethods.filter((method) => method === "system.snapshot").length;
  const pages = rpcMethods.filter((method) => method === "system.taskPage").length;
  if (hello < 1 || snapshots < 1 || pages < 1) throw new Error(`required RPC methods missing: ${JSON.stringify(methodCounts)}`);
  summary.push(`scenario=${scenario} login=passed task_visible=passed nav_order=${JSON.stringify(observed.navOrder)} hello=${hello} snapshot=${snapshots} taskPage=${pages} tasks_pages=${taskPages} create_calls=${createCalls} created_visible=${createdVisible} assistant=0 rpc_ids=${rpcIds.size}`);
  console.log(`web assistant browser check passed: keys=${result.events.length} methods=${JSON.stringify(methodCounts)} assistant=0`);
} catch (error) {
  const info = JSON.stringify(diagnostics());
  summary.push("FAILED " + info);
  console.error("browser check diagnostics: " + info);
  const reason = error instanceof Error ? error.message : "browser check failed";
  const safeReason = reason.replaceAll(TEST_KEY, "[redacted]").replaceAll(tokenProtocol, "[redacted]");
  throw new Error(`D1 ${safeReason}: ${info}`);
} finally {
  if (process.env.GITHUB_STEP_SUMMARY) {
    try {
      const { appendFile } = await import("node:fs/promises");
      await appendFile(process.env.GITHUB_STEP_SUMMARY, `\n## Web assistant browser check\n${summary.join("\n") || "failed before completion"}\n`);
    } catch {}
  }
  if (sessionId) await wd("DELETE", `/session/${sessionId}`).catch(() => {});
  child.kill();
  server.stop(true);
  await rm(profile, { recursive: true, force: true }).catch(() => {});
}
