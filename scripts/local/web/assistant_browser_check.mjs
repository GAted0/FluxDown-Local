// Real Chrome smoke check for the built Web shell (no npm browser dependency).
// Loads web/dist, sends keyboard actions through ChromeDriver, and records /rpc frames.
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

const rpcFrames = [];
const server = Bun.serve({
  port: 0,
  hostname: "127.0.0.1",
  fetch(request, srv) {
    const url = new URL(request.url);
    if (url.pathname === "/rpc") {
      if (srv.upgrade(request)) return;
      return new Response("upgrade required", { status: 400 });
    }
    const rel = url.pathname === "/" ? "index.html" : url.pathname.replace(/^\/+/, "");
    const file = Bun.file(join(dist, rel));
    if (existsSync(join(dist, rel))) return new Response(file);
    return new Response(Bun.file(join(dist, "index.html")));
  },
  websocket: {
    message(_ws, message) { rpcFrames.push(String(message)); },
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
  const json = await response.json();
  if (!response.ok || json.value?.error) throw new Error(`WebDriver ${method} ${path}: ${JSON.stringify(json)}`);
  return json.value;
}
let sessionId;
try {
  for (let attempt = 0; attempt < 50; attempt += 1) {
    try { await fetch(`${base}/status`); break; } catch { await sleep(100); }
  }
  const created = await wd("POST", "/session", {
    capabilities: { alwaysMatch: { browserName: "chrome", "goog:chromeOptions": {
      binary: chrome,
      args: ["--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", `--user-data-dir=${profile}`, "about:blank"],
    } } },
  });
  sessionId = created.sessionId;
  await wd("POST", `/session/${sessionId}/url`, { url: `${server.url.origin}/` });
  await wd("POST", `/session/${sessionId}/execute/sync`, {
    script: `window.__assistantKeyEvents = []; window.addEventListener('keydown', (event) => window.__assistantKeyEvents.push({ key: event.key, ctrl: event.ctrlKey, meta: event.metaKey }), true); return document.readyState;`,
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
      panel: !!document.querySelector('#assistant-panel'),
      dialogs: document.querySelectorAll('[role="dialog"]').length
    };`,
    args: [],
  });
  if (result.events.length < 2) throw new Error(`keyboard events not delivered: ${JSON.stringify(result)}`);
  const ctrl = result.events.find((event) => event.key.toLowerCase() === "k" && event.ctrl);
  const meta = result.events.find((event) => event.key.toLowerCase() === "k" && event.meta);
  if (!ctrl || !meta) throw new Error(`modified K not delivered: ${JSON.stringify(result.events)}`);
  if (result.trigger || result.panel) throw new Error(`assistant UI present: ${JSON.stringify(result)}`);
  if (rpcFrames.some((frame) => frame.includes("agent.assistant."))) throw new Error("assistant RPC frame observed");
  const methodCount = rpcFrames.filter((frame) => frame.includes("system.hello")).length;
  console.log(`web assistant browser check passed: keys=${result.events.length} hello_frames=${methodCount} assistant_frames=0`);
} finally {
  if (sessionId) await wd("DELETE", `/session/${sessionId}`).catch(() => {});
  child.kill();
  server.stop(true);
  await rm(profile, { recursive: true, force: true }).catch(() => {});
}
