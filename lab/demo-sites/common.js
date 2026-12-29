// What every part of the three platforms uses: a small web server, calls to the next part, and a log.
const http = require("http"), fs = require("fs"), path = require("path");
const log = require("pino")({ level: "info" }, { write() {} }); // the lines go to AEGIS, not to the screen

/** The version that runs. A new version can have a mistake, as in real life; the start program sends the name of the change. */
const now = { change: null };
process.on("message", (m) => { now.change = m.change ?? null; });
process.on("disconnect", () => process.exit(0)); // the start program is gone

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
class Refused extends Error { constructor(status, text) { super(text); this.status = status; } }

function call(port, url, body) {
  return new Promise((done, fail) => {
    const r = http.request({ host: "127.0.0.1", port, path: url, method: "POST", timeout: 8000, headers: { "content-type": "application/json" } }, (a) => {
      let t = "";
      a.on("data", (d) => (t += d)).on("end", () => (a.statusCode < 400 ? done(JSON.parse(t || "{}")) : fail(new Refused(a.statusCode === 401 ? 401 : 502, `the next part answered ${a.statusCode}`))));
    });
    r.on("timeout", () => r.destroy(new Error("no answer in time"))).on("error", fail);
    r.end(JSON.stringify(body ?? {}));
  });
}

/** routes: "/pay": async (body) => answer. `page`: the file that visitors see at "/". */
function serve(routes, page) {
  const part = process.env.OTEL_SERVICE_NAME;
  http.createServer((q, s) => {
    const url = q.url.split("?")[0], work = q.method === "POST" && Object.hasOwn(routes, url) ? routes[url] : null;
    if (page && q.method === "GET" && url === "/") return s.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(fs.readFileSync(path.join(__dirname, "pages", page)));
    if (!work) return s.writeHead(404).end();
    let t = "";
    q.on("data", (d) => { t += d; if (t.length > 10_000) q.destroy(); }).on("end", async () => {
      const send = (status, x) => s.writeHead(status, { "content-type": "application/json" }).end(JSON.stringify(x));
      try {
        send(200, (await work(JSON.parse(t || "{}"))) ?? {});
      } catch (e) {
        const status = e.status ?? 500;
        if (status === 401) log.warn(`${url}: ${e.message}`);
        else log.error(`${url} failed: ${e.name}: ${e.message}`);
        send(status, { error: status === 401 ? "Please sign in again." : "Sorry, this did not work. Please try again later." });
      }
    });
  }).listen(+process.env.PORT, "127.0.0.1", () => { log.info(`${part} started`); process.send?.({ ready: true }); });
}
module.exports = { call, serve, log, now, sleep, Refused, port: (name) => +process.env[`${name.toUpperCase()}_PORT`] };
