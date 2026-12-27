// Real Chrome + ChromeDriver smoke check for the built Web shell (CI only).
// The loopback server implements only the login/API/WS handshake needed by the shell.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";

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

const TEST_KEY = "ci-browser-2026";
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
const snapshot = () => ({
  epoch: "ci",
  sequence: 1,
  body: {
    role: "agent",
    snapshot: {
      daemonConnected: true,
      daemon: { tasks: [], taskTotal: 1, taskRuntime: {}, queuePositions: [], queueTotal: 0 },
      preferences: {},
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
  total: section === "tasks" ? 1 : 0,
  ...(section === "tasks" ? { tasks: [fixtureTask()] } : { queue: [] }),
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
      if (srv.upgrade(request, { headers: { "Sec-WebSocket-Protocol": "fluxdown.rpc.v1" } })) return;
      return json({ error: "upgrade failed" }, 400);
    }
    if (url.pathname === "/api/v1/setup/status") {
      return json({ setupRequired: false, minLength: 1, needsBootstrap: false });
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
        response = rpcFrame(id, { protocolVersion: 36, serviceVersion: "ci", minProtocolVersion: 19, maxProtocolVersion: 36, capabilities: [] });
      } else if (method === "system.snapshot") {
        response = rpcFrame(id, snapshot());
      } else if (method === "system.taskPage") {
        const section = frame?.params?.section === "queue" ? "queue" : "tasks";
        response = rpcFrame(id, page(section));
      } else if (method === "system.ping") {
        response = rpcFrame(id, {});
      } else if (method.startsWith("daemon.task.create") || method.startsWith("daemon.task.list")) {
        response = rpcFrame(id, { tasks: [fixtureTask()], total: 1, task: fixtureTask() });
      } else {
        response = rpcError(id, -32601, `unsupported test method: ${method}`);
      }
      if (id !== undefined) ws.send(response);
    },
  },
});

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
  if (!response.ok || data.value?.error) throw new Error(`WebDriver ${method} ${path}: ${JSON.stringify(data)}`);
  return data.value;
}
const summary = [];
let sessionId;
let lastObserved;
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
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/` });
  const input = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "#access-key" });
  const elementId = input["element-6066-11e4-a52e-4f735466cecf"];
  await wd("POST", `/session/${sessionId}/element/${elementId}/value`, { text: TEST_KEY, value: [...TEST_KEY] });
  const submit = await wd("POST", `/session/${sessionId}/element`, { using: "css selector", value: "button[type=submit]" });
  const submitId = submit["element-6066-11e4-a52e-4f735466cecf"];
  if (submitId) await wd("POST", `/session/${sessionId}/element/${submitId}/click`, {});
  let observed;
  for (let attempt = 0; attempt < 80; attempt += 1) {
    observed = await wd("POST", `/session/${sessionId}/execute/sync`, {
      script: `return {
        path: location.pathname,
        nav: !!document.querySelector('nav[aria-label="Activity"]'),
        task: document.body.innerText.includes('fd-ci-before.bin'),
        trigger: !!document.querySelector('[data-assistant-trigger]'),
        panel: !!document.querySelector('#assistant-panel'),
        error: document.querySelector('[role="alert"]')?.textContent ?? '',
        body: document.body.innerText.slice(0, 300)
      };`,
      args: [],
    });
    lastObserved = observed;
    if (observed.path !== "/login" && observed.path !== "/setup" && observed.task && observed.nav) break;
    await sleep(250);
  }
  if (!observed || observed.path === "/login" || observed.path === "/setup") throw new Error(`login did not leave /login or /setup: ${JSON.stringify(observed)}`);
  if (!observed.nav) throw new Error(`Activity navigation missing: ${JSON.stringify(observed)}`);
  if (!observed.task) throw new Error(`fixture task not visible: ${JSON.stringify(observed)}`);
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
  const methodCounts = {};
  for (const method of rpcMethods) methodCounts[method] = (methodCounts[method] ?? 0) + 1;
  const hello = rpcMethods.filter((method) => method === "system.hello").length;
  const snapshots = rpcMethods.filter((method) => method === "system.snapshot").length;
  const pages = rpcMethods.filter((method) => method === "system.taskPage").length;
  if (hello < 1 || snapshots < 1 || pages < 1) throw new Error(`required RPC methods missing: ${JSON.stringify(methodCounts)}`);
  summary.push(`login=passed task_visible=passed hello=${hello} snapshot=${snapshots} taskPage=${pages} assistant=0 rpc_ids=${rpcIds.size}`);
  console.log(`web assistant browser check passed: keys=${result.events.length} methods=${JSON.stringify(methodCounts)} assistant=0`);
} catch (error) {
  console.error(`web assistant browser check failed: ${error instanceof Error ? error.message : String(error)}`);
  console.error(`browser check diagnostics: api=${JSON.stringify([...new Set(apiPaths)])} rpc=${JSON.stringify([...new Set(rpcMethods)])}`);
  console.error(`browser check last observed: ${JSON.stringify(lastObserved)}`);
  throw error;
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
