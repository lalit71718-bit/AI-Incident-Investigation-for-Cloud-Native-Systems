// Usage: node harness/routing-test.mjs   Where does each API address go once Vercel has converted the rules of next.config.ts?
// Uses Vercel's own converter, because "next start" treats an empty ":path*" differently and hid a real failure. It checks addresses
// only; methods and headers are checked by forward-test.mjs, and a real deployment still has to be checked on Vercel.
import assert from "node:assert/strict";
import { test } from "node:test";
import routing from "@vercel/routing-utils";

const BACKEND = "https://backend.example";

async function rulesFor(backend) {
  if (backend === undefined) delete process.env.BACKEND_URL;
  else process.env.BACKEND_URL = backend;
  const { default: config } = await import(`../next.config.ts?case=${encodeURIComponent(String(backend))}`);
  const rules = await config.rewrites();
  return Array.isArray(rules) ? rules : rules.beforeFiles;
}

/** Every destination the converted rules give for a path. Vercel goes on through all beforeFiles rules, so two matches would be a mistake. */
function destinations(rules, path) {
  return routing.convertRewrites(rules).flatMap((r) => {
    const m = new RegExp(r.src).exec(path);
    return m ? [r.dest.replace(/\$(\d+)/g, (_, n) => m[n] ?? "")] : [];
  });
}

const rules = await rulesFor(BACKEND);
const goesTo = (path) => assert.deepEqual(destinations(rules, path), [BACKEND + path]);

test("creating a company: /api/orgs gets no slash at the end", () => goesTo("/api/orgs"));

const groups = {
  "one company": ["/api/orgs/00000000-0000-0000-0000-000000000001"],
  "company addresses": ["/api/orgs/switch", "/api/orgs/workspace", "/api/orgs/current", "/api/orgs/members/u1", "/api/orgs/invitations", "/api/orgs/invitations/i1", "/api/orgs/invitations/i1/resend"],
  "monitoring addresses": ["/api/monitoring", "/api/setup", "/api/monitoring/checks", "/api/monitoring/checks/c1", "/api/monitoring/alerts", "/api/monitoring/alerts/test", "/api/monitoring/slack/start", "/api/monitoring/slack/finish", "/api/monitoring/detection", "/api/monitoring/rehearsal", "/api/monitoring/github", "/api/monitoring/github/g1", "/api/incidents/i1/changes", "/api/incidents/i1/agent", "/api/incidents/i1/ack"],
  "invitation addresses": ["/api/invitations", "/api/invitations/preview", "/api/invitations/accept", "/api/invitations/decline"],
  "login addresses": ["/api/auth/signup", "/api/auth/login", "/api/auth/logout", "/api/auth/me"],
  "telemetry addresses": ["/api/telemetry/overview", "/api/telemetry/logs", "/api/telemetry/metrics", "/api/telemetry/traces", "/api/telemetry/traces/0af7651916cd43dd8448eb211c80319c", "/api/telemetry/records/7", "/api/telemetry/connections", "/api/telemetry/connections/c1"],
  "other addresses": ["/api/investigate", "/api/incidents", "/api/decisions", "/api/recovery", "/api/stats", "/api/evaluate", "/api/platform", "/api/audit/export"],
};
for (const [name, paths] of Object.entries(groups)) for (const p of paths) test(`${name}: ${p}`, () => goesTo(p));

test("pages and unknown addresses are not sent to the backend", () => {
  for (const p of ["/", "/welcome", "/company", "/monitoring", "/rehearsal", "/start", "/slack/connected", "/api/organizations", "/api/orgsx", "/orgs", "/telemetry", "/api/telemetry", "/api/otlp/v1/logs"]) assert.deepEqual(destinations(rules, p), []);
});

test("this check can see the old failure", () => {
  const old = [{ source: "/api/orgs/:path*", destination: `${BACKEND}/api/orgs/:path*` }];
  assert.deepEqual(destinations(old, "/api/orgs"), [`${BACKEND}/api/orgs/`]);
});

test("the backend address comes only from BACKEND_URL", async () => {
  const other = await rulesFor("https://other.example/"); // a slash at the end of the setting is removed
  assert.deepEqual(destinations(other, "/api/orgs"), ["https://other.example/api/orgs"]);
  assert.ok(other.every((r) => r.destination.startsWith("https://other.example/api/")));
  assert.deepEqual(await rulesFor(undefined), []);
});
