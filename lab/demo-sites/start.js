// Starts the three platforms, their visitors and the control page. Everything stays on this computer; only the health data goes to AEGIS.
const { fork } = require("child_process"), fs = require("fs"), http = require("http"), path = require("path");
const SITES = require("./sites");
const CONTROL = +(process.env.DEMO_PORT || 4000), EVERY_MS = +(process.env.DEMO_VISIT_MS || 5000), KEYS = process.env.DEMO_KEYS || path.join(__dirname, ".keys.json");
const REST_MS = +(process.env.DEMO_REST_MIN || 90) * 60_000; // a forgotten website would fill the storage of the company in AEGIS
Object.values(SITES).forEach((x, i) => { x.port = CONTROL + 100 * (i + 1); }); // 4100, 4200, 4300 and the numbers after them
const state = Object.fromEntries(Object.keys(SITES).map((id) => [id, { on: false, since: null, fault: null, faultAt: null, repairedAt: null, children: {}, me: {}, last: [], timer: null, rested: false }]));
let keys = {};
try { keys = JSON.parse(fs.readFileSync(KEYS, "utf8")); } catch { /* nothing is connected yet */ }

/** Reads what AEGIS shows on its Set-up page: the one command, or the settings. The whole text can be pasted, whatever is around it. */
function readCommands(text) {
  const find = (...ways) => ways.map((w) => w.exec(text)?.[1]).find(Boolean);
  const endpoint = find(/--to\s+(\S+)/, /OTEL_EXPORTER_OTLP_ENDPOINT\s*=\s*"?([^\s"']+)/)?.replace(/\/+$/, "");
  const key = find(/--key\s+([\w-]{20,200})/, /Bearer(?:%20|\s)+([\w-]{20,200})/);
  const environment = find(/--as\s+([a-z0-9][\w.-]{0,39})/i, /deployment\.environment\.name=([a-z0-9][\w.-]{0,39})/i);
  if (!endpoint || !key || !environment || !URL.canParse(endpoint)) return null;
  const u = new URL(endpoint);
  return !u.username && (u.protocol === "https:" || ["localhost", "127.0.0.1"].includes(u.hostname)) ? { endpoint, key, environment } : null; // the key never travels unprotected
}

function startPart(id, part) {
  const site = SITES[id], s = state[id], k = keys[id], ports = Object.fromEntries(site.parts.map((p, i) => [`${p.toUpperCase()}_PORT`, String(site.port + i)]));
  const watched = k && part !== "database"; // a database program sends nothing itself, as in most companies
  const env = { ...process.env, ...ports, PART: part, PORT: String(site.port + site.parts.indexOf(part)), OTEL_SERVICE_NAME: part, ...(watched ? { // the same settings as on the Set-up page
    OTEL_RESOURCE_ATTRIBUTES: `deployment.environment.name=${k.environment}`, OTEL_EXPORTER_OTLP_ENDPOINT: k.endpoint, OTEL_EXPORTER_OTLP_HEADERS: `authorization=Bearer%20${k.key}`, OTEL_EXPORTER_OTLP_PROTOCOL: "http/protobuf",
    OTEL_TRACES_EXPORTER: "otlp", OTEL_METRICS_EXPORTER: "otlp", OTEL_LOGS_EXPORTER: "otlp",
    OTEL_NODE_ENABLED_INSTRUMENTATIONS: "http,pino,ioredis", OTEL_NODE_RESOURCE_DETECTORS: "env", OTEL_LOG_LEVEL: "none" } : {}) }; // less data, so that the storage lasts longer
  return new Promise((ready) => {
    const c = fork(path.join(__dirname, `${id}.js`), { cwd: __dirname, env, execArgv: watched ? ["--require", "@opentelemetry/auto-instrumentations-node/register"] : [], stdio: ["ignore", "ignore", "inherit", "ipc"] });
    s.children[part] = c;
    c.once("message", ready);
    c.once("exit", () => { if (s.children[part] === c) delete s.children[part]; ready(); });
  });
}
/** The database first, because the others need it. */
async function startParts(id, parts) {
  if (parts.includes("database")) await startPart(id, "database");
  await Promise.all(parts.filter((p) => p !== "database").map((p) => startPart(id, p)));
}
const stopPart = (id, part) => new Promise((done) => { const c = state[id].children[part]; if (!c) return done(); c.once("exit", done); c.kill("SIGKILL"); });

function visit(id) {
  const s = state[id];
  const go = (url, body) => new Promise((done) => {
    const r = http.request({ host: "127.0.0.1", port: SITES[id].port, path: url, method: "POST", timeout: 9000 }, (a) => { let t = ""; a.on("data", (d) => (t += d)).on("end", () => { note(a.statusCode < 400); done(a.statusCode < 400 ? JSON.parse(t) : null); }); });
    const began = Date.now(), note = (ok) => { s.last.push({ ok, ms: Date.now() - began }); if (s.last.length > 40) s.last.shift(); };
    r.on("timeout", () => r.destroy(new Error("late"))).on("error", () => { note(false); done(null); });
    r.end(JSON.stringify(body));
  });
  return SITES[id].visit(go, s.me);
}

async function turn(id, on) {
  const s = state[id];
  clearInterval(s.timer);
  await Promise.all(SITES[id].parts.map((p) => stopPart(id, p)));
  Object.assign(s, { on, since: on ? Date.now() : null, fault: null, faultAt: null, repairedAt: null, last: [], me: {}, rested: false });
  if (!on) return;
  await startParts(id, SITES[id].parts);
  s.timer = setInterval(() => {
    if (keys[id] && Date.now() - s.since > REST_MS) turn(id, false).then(() => { s.rested = true; });
    else visit(id).catch(() => {});
  }, EVERY_MS);
}

async function breakIt(id, name) {
  const s = state[id], f = SITES[id].faults[name];
  if (!s.on || !f) return;
  if (s.fault) await repair(id);
  Object.assign(s, { fault: name, faultAt: Date.now(), repairedAt: null });
  if (f.stop) await Promise.all((f.part ? [f.part] : SITES[id].parts).map((p) => stopPart(id, p)));
  else s.children[f.part]?.send({ change: f.change });
}

async function repair(id) {
  const s = state[id];
  for (const c of Object.values(s.children)) c.send({ change: null });
  await startParts(id, SITES[id].parts.filter((p) => !s.children[p]));
  Object.assign(s, { fault: null, repairedAt: Date.now() });
}

/** An empty message tells at once if AEGIS accepts the key. A free server that sleeps needs up to a minute to wake up. */
async function ask(k) {
  try {
    const r = await fetch(`${k.endpoint}/v1/logs`, { method: "POST", headers: { authorization: `Bearer ${k.key}`, "content-type": "application/json" }, body: '{"resourceLogs":[]}', signal: AbortSignal.timeout(75_000), redirect: "error" });
    return r.ok ? "ok" : r.status === 401 ? "AEGIS does not know this key. Make a new one on the Set-up page and copy the commands again." : `AEGIS answered ${r.status}. Try again in a minute.`;
  } catch { return "AEGIS did not answer. Is this computer online? Try again in a minute."; }
}

const ACTIONS = {
  connect: async ({ site, text }) => {
    const k = readCommands(String(text ?? ""));
    if (!k) return "This is not the full command. Copy the whole box from the Set-up page of AEGIS, with \"--to\", \"--as\" and \"--key\".";
    if (Object.entries(keys).some(([id, x]) => id !== site && x.key === k.key)) return "Another website uses this key already. Choose \"Connect another app\" on the Set-up page, so that each website has its own.";
    const said = await ask(k);
    if (said !== "ok") return said;
    keys[site] = k;
    fs.writeFileSync(KEYS, JSON.stringify(keys), { mode: 0o600 });
    await turn(site, true);
  },
  disconnect: async ({ site }) => { delete keys[site]; fs.writeFileSync(KEYS, JSON.stringify(keys), { mode: 0o600 }); if (state[site].on) await turn(site, true); },
  on: ({ site }) => turn(site, true), off: ({ site }) => turn(site, false), break: ({ site, fault }) => breakIt(site, fault), repair: ({ site }) => repair(site),
};
const show = () => ({ now: Date.now(), sites: Object.entries(SITES).map(([id, x]) => { const s = state[id]; return { id, name: x.name, kind: x.kind, url: `http://localhost:${x.port}`, parts: x.parts.map((p) => ({ name: p, up: !!s.children[p] })), on: s.on, since: s.since, fault: s.fault, faultAt: s.faultAt, repairedAt: s.repairedAt, rested: s.rested, last: s.last,
  connected: keys[id] ? { environment: keys[id].environment, aegis: new URL(keys[id].endpoint).host } : null, faults: Object.entries(x.faults).map(([f, y]) => ({ id: f, name: y.name, say: y.say, slow: !!y.slow })) }; }) });

let busy = Promise.resolve();
const server = http.createServer((q, s) => {
  const send = (status, x) => s.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(x));
  if (![`localhost:${CONTROL}`, `127.0.0.1:${CONTROL}`].includes(q.headers.host)) return send(403, {}); // only this computer
  if (q.method === "GET" && q.url === "/") return s.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(fs.readFileSync(path.join(__dirname, "pages", "control.html")));
  if (q.method === "GET" && q.url === "/state") return send(200, show());
  if (q.method !== "POST" || q.headers["x-demo"] !== "1") return send(404, {}); // another website cannot send this header
  let t = "";
  q.on("data", (d) => { t += d; if (t.length > 20_000) q.destroy(); }).on("end", () => {
    busy = busy.then(async () => {
      const b = JSON.parse(t), work = Object.hasOwn(ACTIONS, q.url.slice(1)) && Object.hasOwn(SITES, b.site) ? ACTIONS[q.url.slice(1)] : null;
      if (!work) return send(404, {});
      send(200, { problem: (await work(b)) ?? null });
    }).catch((e) => send(500, { problem: e.message }));
  });
});

if (require.main === module) {
  server.on("error", (e) => { console.error(e.code === "EADDRINUSE" ? `Port ${CONTROL} is in use. Is the demo running in another window?` : e.message); process.exit(1); });
  server.listen(CONTROL, "127.0.0.1", async () => {
    for (const id of Object.keys(SITES)) if (keys[id]) await turn(id, true); // connected before: goes on at once
    console.log(`\n  The control page is ready:  http://localhost:${CONTROL}\n\n  Leave this window open. Ctrl+C stops everything.\n`);
  });
  const end = () => { for (const s of Object.values(state)) for (const c of Object.values(s.children)) c.kill("SIGKILL"); process.exit(0); };
  process.on("SIGINT", end).on("SIGTERM", end);
}
module.exports = { readCommands, SITES };
