// Usage: npm run routing:forward-test   Builds the website, starts it in front of a small stand-in backend, and checks that method,
// login, company header and body arrive unchanged. This is Next.js on this computer, not Vercel: see routing-test.mjs for Vercel's addresses.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { createServer } from "node:http";
import { after, before, test } from "node:test";

const NEXT = "node_modules/next/dist/bin/next";
const [API, WEB] = [9377, 9378];
const site = `http://127.0.0.1:${WEB}`;
const env = { ...process.env, BACKEND_URL: `http://127.0.0.1:${API}`, NEXT_TELEMETRY_DISABLED: "1" };
const backend = createServer(async (req, res) => {
  // like FastAPI: an address with a slash too many is answered with a redirect
  if (req.url.endsWith("/")) return res.writeHead(307, { location: `http://127.0.0.1:${API}${req.url.slice(0, -1)}` }).end();
  let body = "";
  for await (const part of req) body += part;
  const { cookie, authorization, "x-aegis-org": org } = req.headers;
  res.writeHead(200, { "content-type": "application/json", "set-cookie": "from_backend=1; Path=/; HttpOnly" });
  res.end(JSON.stringify({ method: req.method, url: req.url, cookie, authorization, org, body }));
});
let web;

before(async () => {
  const built = spawnSync(process.execPath, [NEXT, "build"], { env, encoding: "utf8" });
  assert.equal(built.status, 0, built.stdout + built.stderr);
  await new Promise((ok) => backend.listen(API, "127.0.0.1", ok));
  web = spawn(process.execPath, [NEXT, "start", "-H", "127.0.0.1", "-p", String(WEB)], { env, stdio: "ignore" });
  for (let i = 0; ; i++) {
    try { await fetch(`${site}/api/auth/me`); break; } catch (e) { if (i > 60) throw e; await new Promise((ok) => setTimeout(ok, 250)); }
  }
});
after(() => { web?.kill(); backend.close(); });

const calls = [
  ["POST", "/api/orgs"], ["GET", "/api/orgs"], ["GET", "/api/orgs/workspace"], ["PATCH", "/api/orgs/current"], ["DELETE", "/api/orgs/members/u1"],
  ["POST", "/api/orgs/invitations"], ["POST", "/api/invitations/preview"], ["POST", "/api/auth/login"], ["GET", "/api/incidents?x=1"], ["POST", "/api/investigate"],
];
for (const [method, url] of calls) {
  test(`${method} ${url} arrives unchanged and is not redirected`, async () => {
    const body = method === "GET" ? undefined : JSON.stringify({ name: "Test" });
    const headers = { cookie: "aegis_session=abc; aegis_org=def", authorization: "Bearer test", "x-aegis-org": "def", "content-type": "application/json" };
    const res = await fetch(site + url, { method, body, headers, redirect: "manual" });
    assert.equal(res.status, 200);
    assert.match(res.headers.get("set-cookie") ?? "", /from_backend=1/);
    assert.deepEqual(await res.json(), { method, url, cookie: headers.cookie, authorization: headers.authorization, org: "def", body: body ?? "" });
  });
}
