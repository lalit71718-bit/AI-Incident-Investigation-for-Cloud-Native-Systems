// Usage: node harness/setup-view-test.mjs   What the set-up page says and which commands it shows.
import assert from "node:assert/strict";
import { test } from "node:test";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { cleanName as connectName, connect, withHelper, withSettings } from "../public/connect.mjs";
import { assistantPrompt, cleanName, collectorFile, collectorRun, connectCommand, coverage, doneSteps, install, LANGUAGES, NOTES, settings, start } from "../lib/setupSteps.ts";

const c = (x = {}) => ({ id: "1", name: "n", environment: "test", source: "synthetic", state: "waiting", services: [], signals: { logs: true, metrics: true, traces: true }, refused: [], ...x });
const s = (x = {}) => ({ canManage: true, website: false, slack: false, people: 1, telemetry: [], full: false, ...x });

test("full monitoring is only claimed when traces arrive and are watched", () => {
  assert.equal(coverage(s()).level, "none");
  assert.equal(coverage(s({ website: true })).level, "limited");
  assert.match(coverage(s({ website: true })).text, /not which part is broken/);
  for (const state of ["waiting", "silent", "off", "too much data"]) assert.equal(coverage(s({ website: true, telemetry: [c({ state })] })).level, "limited", state);
  assert.equal(coverage(s({ telemetry: [c({ state: "learning" })] })).level, "learning");
  assert.equal(coverage(s({ telemetry: [c({ state: "on" })] })).level, "full");
  assert.match(coverage(s({ telemetry: [c({ state: "on", signals: { logs: true, metrics: true, traces: false } })] })).text, /traces\) is missing/);
  assert.equal(coverage(s({ full: true, telemetry: [c({ state: "on" })] })).level, "limited");
  assert.deepEqual(doneSteps(s({ people: 2, telemetry: [c()] })), { website: false, telemetry: false, slack: false, people: true });
});

test("the commands hold the key only where it is needed", () => {
  const o = { endpoint: "https://api.example.com/api/otlp", key: "aegis_it_x", environment: "test", service: "My Shop; rm -rf /" };
  for (const [l] of LANGUAGES) {
    const direct = start(l, { ...o, way: "direct" }), many = start(l, { ...o, way: "collector" });
    assert.ok(direct.includes("Bearer%20aegis_it_x") && direct.includes(o.endpoint) && !many.includes("aegis_it_x") && many.includes("localhost:4318"));
    assert.ok(direct.includes("OTEL_SERVICE_NAME=my-shop-rm-rf\n"), direct);
    assert.ok(install(l) && NOTES[l]);
  }
  assert.ok(!collectorFile(o.endpoint, "test").includes("aegis_it_x") && collectorRun(o.key).includes("AEGIS_CONNECTION_KEY=aegis_it_x"));
  assert.equal(cleanName("  Zahlung ü$(x)  "), "zahlung-x");
});

test("the easy way: one command, settings to paste, and no key for the assistant", () => {
  const o = { endpoint: "https://api.example.com/api/otlp", key: "aegis_it_x", environment: "test" };
  const [get, run] = connectCommand("https://aegis.example.com", o).split("\n");
  assert.equal(get, "curl -fsSL https://aegis.example.com/connect.mjs -o aegis-connect.mjs");
  assert.equal(run, "node aegis-connect.mjs --to https://api.example.com/api/otlp --as test --key aegis_it_x");
  for (const line of settings(o).split("\n")) assert.match(line, /^OTEL_[A-Z_]+=\S+$/);
  assert.ok(!/aegis_it_|Bearer/.test(assistantPrompt("test")));
  for (const n of ["  Zahlung ü$(x)  ", "My Shop; rm -rf /", "-a-"]) assert.equal(connectName(n), cleanName(n));
});

test("the command changes only what it must", () => {
  assert.equal(withHelper("node server.js"), "node --require ./aegis.cjs server.js");
  assert.equal(withHelper("NODE_ENV=production node --max-old-space-size=400 dist/main"), "NODE_ENV=production node --require ./aegis.cjs --max-old-space-size=400 dist/main");
  assert.equal(withHelper("node migrate.js && node server.js"), "node migrate.js && node --require ./aegis.cjs server.js");
  assert.equal(withHelper(withHelper("node server.js")), "node --require ./aegis.cjs server.js");
  for (const c of ["nest start", "ts-node server.ts", "nodemon server.js", ""]) assert.equal(withHelper(c), null, c);
  assert.equal(withSettings("A=1\nOTEL_X=old\n\n", ["OTEL_X=new"]), "A=1\nOTEL_X=new\n");
});

test("the command stops before it changes anything when something is wrong", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "aegis-connect-")), real = globalThis.fetch;
  t.after(() => { globalThis.fetch = real; rmSync(dir, { recursive: true }); });
  const args = ["--to", "https://api.example.com/api/otlp", "--as", "test", "--key", "aegis_it_x"];
  await assert.rejects(connect(dir, args), /no package.json/);
  writeFileSync(join(dir, "package.json"), '{"name":"shop","scripts":{"start":"node server.js"}}');
  await assert.rejects(connect(dir, args.slice(0, 4)), /not complete/);
  globalThis.fetch = async () => ({ status: 401 });
  await assert.rejects(connect(dir, args), /does not accept this key/);
  assert.equal(readFileSync(join(dir, "package.json"), "utf8"), '{"name":"shop","scripts":{"start":"node server.js"}}');
  assert.ok(!existsSync(join(dir, "aegis.cjs")) && !existsSync(join(dir, ".gitignore")));
});
