// Browser-side benchmark of the built frontend against a recorded route (Phase 12).
//
//   npm --prefix frontend run build
//   python scripts/benchmarks/route_performance.py serve mountain_12 --port 8933 &
//   CHROME=/path/to/chrome node scripts/benchmarks/page_performance.mjs mountain_12 before.json
//
// The page opens the first alternative, so the route has to be recorded as that one.
// It serves frontend/dist (or DIST) itself, passes /api on to that server and drives the browser
// over the DevTools protocol, so nothing needs to be installed.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import http from "node:http";
import { tmpdir } from "node:os";
import { extname, join, resolve } from "node:path";
import { gzipSync } from "node:zlib";

const [name = "mountain_12", output] = process.argv.slice(2);
const root = resolve(import.meta.dirname, "../..");
const dist = process.env.DIST ?? join(root, "frontend/dist");
const api = process.env.API ?? "http://127.0.0.1:8933";
const store = process.env.SLOPEAWARE_BENCHMARKS ?? join(root, "data/benchmarks");
const meta = JSON.parse(readFileSync(join(store, "routes", name, "route.json")));
const REPEATS = Number(process.env.REPEATS ?? 5);
const PORT = 5194;
const DEBUG = 9334;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const median = (v) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)];
const p95 = (v) => [...v].sort((a, b) => a - b)[Math.min(v.length - 1, Math.ceil(0.95 * v.length) - 1)];

const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".json": "application/json" };
const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  if (url.pathname.startsWith("/api/")) {
    const up = http.request(api + req.url, { method: req.method, headers: req.headers }, (r) => {
      res.writeHead(r.statusCode, r.headers);
      r.pipe(res);
    });
    up.on("error", () => res.writeHead(502).end());
    return req.pipe(up);
  }
  const file = join(dist, url.pathname === "/" ? "index.html" : url.pathname);
  if (!existsSync(file)) return res.writeHead(404).end();
  res.writeHead(200, { "content-type": TYPES[extname(file)] ?? "application/octet-stream", "content-encoding": "gzip" });
  res.end(gzipSync(readFileSync(file)));
});
await new Promise((r) => server.listen(PORT, "127.0.0.1", r));

const profile = mkdtempSync(join(tmpdir(), "slopeaware-page-"));
const chrome = spawn(process.env.CHROME ?? "google-chrome", ["--headless=new", `--remote-debugging-port=${DEBUG}`, `--user-data-dir=${profile}`, "--no-first-run", "about:blank"], { stdio: "ignore" });

async function open() {
  let target;
  for (let i = 0; !target && i < 100; i++) {
    target = await fetch(`http://127.0.0.1:${DEBUG}/json/new?about:blank`, { method: "PUT" }).then((r) => r.json(), () => sleep(100));
  }
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let id = 0;
  const waiting = new Map();
  const errors = [];
  const requests = [];
  const send = (method, params = {}) => new Promise((ok, no) => {
    waiting.set(++id, [ok, no]);
    ws.send(JSON.stringify({ id, method, params }));
  });
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id) {
      const [ok, no] = waiting.get(d.id);
      waiting.delete(d.id);
      return d.error ? no(new Error(d.error.message)) : ok(d.result);
    }
    if (d.method === "Runtime.exceptionThrown") errors.push(d.params.exceptionDetails.exception?.description ?? d.params.exceptionDetails.text);
    if (d.method === "Network.requestWillBeSent") requests.push(d.params.request.url);
    if (d.method === "Fetch.requestPaused") answer(send, d.params);
  };
  for (const domain of ["Page", "Runtime", "Network", "Performance"]) await send(`${domain}.enable`);
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  // Address lookups answer with the recorded end points, and nothing else may leave the machine.
  await send("Fetch.enable", { patterns: [{ urlPattern: "*/api/suggest*" }, { urlPattern: "*/api/geocode*" }, { urlPattern: "https://*" }] });
  // The page plans trips from now on, so its clock starts at the recording.
  const shift = Date.parse(meta.now) - Date.now();
  await send("Page.addScriptToEvaluateOnNewDocument", {
    source: `{ const D = Date, s = ${shift}; window.Date = class extends D { constructor(...a) { a.length ? super(...a) : super(D.now() + s); } static now() { return D.now() + s; } }; }
      window.__long = []; new PerformanceObserver((l) => l.getEntries().forEach((e) => window.__long.push(e.duration))).observe({ entryTypes: ["longtask"] });`,
  });
  const ev = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description ?? "evaluation failed");
    return r.result.value;
  };
  const until = async (expression, ms = 120000) => {
    const start = performance.now();
    while (!(await ev(expression))) {
      if (performance.now() - start > ms) throw new Error(`Timed out: ${expression}`);
      await sleep(20);
    }
    return performance.now() - start;
  };
  const metrics = async () => Object.fromEntries((await send("Performance.getMetrics")).metrics.map((m) => [m.name, m.value]));
  return { send, ev, until, metrics, errors, requests, close: async () => { ws.close(); await fetch(`http://127.0.0.1:${DEBUG}/json/close/${target.id}`); } };
}

function answer(send, { requestId, request }) {
  const reply = (body, responseCode = 200) =>
    send("Fetch.fulfillRequest", { requestId, responseCode, responseHeaders: [{ name: "content-type", value: "application/json" }], body: Buffer.from(JSON.stringify(body)).toString("base64") });
  if (request.url.startsWith("https://")) return send("Fetch.failRequest", { requestId, errorReason: "Failed" });
  const start = /Start/.test(request.url);
  const [lat, lon] = start ? [meta.origin?.[0] ?? meta.lat[0], meta.origin?.[1] ?? meta.lon[0]] : [meta.destination?.[0] ?? meta.lat.at(-1), meta.destination?.[1] ?? meta.lon.at(-1)];
  return reply({ query_length: 5, provider: "photon", note: "", candidates: [{ lat, lon, label: start ? "Start" : "Finish", category: "place", kind: "house", source: "photon" }] });
}

const click = (text) => `(() => { const b = [...document.querySelectorAll("button,[role=radio],[role=tab]")].find((b) => ${text}.test(b.innerText.trim() || b.ariaLabel) && !b.disabled); b?.click(); return !!b; })()`;
// The route profile is the widest chart; the side panel has small ones.
const profileChart = `[...document.querySelectorAll(".recharts-surface")].reduce((a, b) => (b.clientWidth > a.clientWidth ? b : a))`;
const chart = `!!document.querySelector(".recharts-surface path.recharts-curve")`;

async function plan(p) {
  for (const [i, text] of [[0, "Start"], [1, "Finish"]]) {
    await p.until(`document.querySelectorAll("input[role=combobox]").length > ${i}`);
    await p.ev(`document.querySelectorAll("input[role=combobox]")[${i}].focus()`);
    await p.send("Input.insertText", { text });
    await p.until(`document.querySelectorAll("[role=option]").length > 0`, 15000);
    await sleep(100);
    const b = await p.ev(`(() => { const b = document.querySelector("[role=option]").getBoundingClientRect(); return [b.x + 20, b.y + b.height / 2]; })()`);
    for (const type of ["mousePressed", "mouseReleased"]) await p.send("Input.dispatchMouseEvent", { type, x: b[0], y: b[1], button: "left", clickCount: 1 });
    await sleep(100);
  }
  await p.until(`[...document.querySelectorAll("button")].some((b) => /Analyze route/.test(b.innerText) && !b.disabled)`, 15000);
}

const out = { route: name, repeats: REPEATS };
try {
  const load = { firstPaintMs: [], readyMs: [], scriptMs: [], transferKb: [] };
  for (let i = 0; i < REPEATS; i++) {
    const p = await open();
    await p.send("Network.clearBrowserCache");
    await p.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
    await p.until(`document.querySelectorAll("input[role=combobox]").length > 1`);
    await sleep(700);
    const t = await p.ev(`(() => { const r = performance.getEntriesByType("resource").filter((r) => r.name.startsWith(location.origin)); return { paint: performance.getEntriesByName("first-contentful-paint")[0]?.startTime, dom: performance.getEntriesByType("navigation")[0].domContentLoadedEventEnd, kb: r.reduce((s, r) => s + r.transferSize, 0) / 1000 }; })()`);
    load.firstPaintMs.push(t.paint);
    load.readyMs.push(t.dom);
    load.scriptMs.push((await p.metrics()).ScriptDuration * 1000);
    load.transferKb.push(t.kb);
    await p.close();
  }
  out.load = Object.fromEntries(Object.entries(load).map(([k, v]) => [k, Math.round(median(v))]));

  const p = await open();
  await p.send("Page.navigate", { url: `http://127.0.0.1:${PORT}/` });
  await plan(p);
  const analyse = async (button) => {
    const before = p.requests.length;
    await p.ev(`window.__t = performance.now(); window.__done = null; new MutationObserver((_, o) => { if (${chart}) { window.__done = performance.now() - window.__t; o.disconnect(); } }).observe(document.body, { childList: true, subtree: true })`);
    if (!(await p.ev(click(button)))) throw new Error(`No button ${button}`);
    await p.until("window.__done !== null");
    return { ms: Math.round(await p.ev("window.__done")), statusRequests: p.requests.slice(before).filter((u) => /\/status$/.test(u)).length };
  };
  out.firstAnalysis = await analyse("/^Analyze route/");
  await sleep(1500);

  // The pointer over the chart: script and layout time per move, and how often the page stalls.
  const interact = async (steps, at) => {
    await p.ev("window.__long = []");
    const a = await p.metrics();
    const waits = [];
    for (let i = 0; i < steps; i++) {
      const [x, y] = at(i / steps);
      const start = performance.now();
      await p.send("Input.dispatchMouseEvent", { type: "mouseMoved", x, y });
      await p.ev("new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0)))");
      waits.push(performance.now() - start);
    }
    const b = await p.metrics();
    return {
      scriptMsPerMove: +(((b.ScriptDuration - a.ScriptDuration) * 1000) / steps).toFixed(2),
      taskMsPerMove: +(((b.TaskDuration - a.TaskDuration) * 1000) / steps).toFixed(2),
      medianMs: +median(waits).toFixed(1),
      p95Ms: +p95(waits).toFixed(1),
      longTasks: await p.ev("window.__long.length"),
    };
  };
  const box = await p.ev(`(() => { const b = ${profileChart}.getBoundingClientRect(); return [b.x + 60, b.y + b.height / 2, b.width - 80]; })()`);
  out.chartHover = await interact(120, (f) => [box[0] + f * box[2], box[1]]);
  out.chartPoints = await p.ev(`${profileChart}.querySelector(".recharts-curve").getAttribute("d").split(/[CL]/).length`);
  out.mapHover = await interact(120, (f) => [500 + f * 800, 200 + 300 * f]);
  const switches = [];
  for (let i = 0; i < 3; i++)
    for (const tab of ["/^Grade$/", "/^Snow$/", "/^Elevation$/"]) {
      switches.push(await p.ev(`(async () => { const t = performance.now(); ${click(tab)}; await new Promise((r) => requestAnimationFrame(() => setTimeout(r, 0))); return performance.now() - t; })()`));
      await sleep(50);
    }
  out.metricSwitchMs = Math.round(median(switches));
  await sleep(500);
  const again = [];
  for (let i = 0; i < REPEATS; i++) {
    again.push(await analyse("/^(Analyze route|Analyze again|Update analysis)/"));
    await sleep(800);
  }
  out.repeatAnalysis = { ms: median(again.map((a) => a.ms)), statusRequests: again[0].statusRequests };
  out.heapMb = Math.round((await p.metrics()).JSHeapUsedSize / 1e6);
  out.errors = p.errors;
  await p.close();
} finally {
  chrome.kill();
  server.close();
  await sleep(500);
  rmSync(profile, { recursive: true, force: true });
}
console.log(JSON.stringify(out, null, 1));
if (output) writeFileSync(output, JSON.stringify(out, null, 1));
process.exit(0);
