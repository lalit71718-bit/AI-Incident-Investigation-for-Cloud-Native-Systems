// node --test: the three platforms really work, break and recover, without AEGIS and without the internet.
const test = require("node:test"), assert = require("node:assert"), { spawn } = require("node:child_process"), os = require("node:os"), path = require("node:path");
const { readCommands } = require("./start");
const KEY = "aegis_it_" + "x".repeat(43), PORT = 4990, HOME = `http://localhost:${PORT}`;
const post = (url, body, headers = { "x-demo": "1" }) => fetch(url, { method: "POST", headers, body: JSON.stringify(body) });

test("reads the command and the settings of the Set-up page", () => {
  const want = { endpoint: "https://a.example/api/otlp", key: KEY, environment: "shop" };
  assert.deepEqual(readCommands(`curl -fsSL https://w.example/connect.mjs -o aegis-connect.mjs\nnode aegis-connect.mjs --to https://a.example/api/otlp --as shop --key ${KEY}`), want);
  assert.deepEqual(readCommands(`OTEL_EXPORTER_OTLP_ENDPOINT=https://a.example/api/otlp\nOTEL_EXPORTER_OTLP_HEADERS=authorization=Bearer%20${KEY}\nOTEL_RESOURCE_ATTRIBUTES=deployment.environment.name=shop`), want);
  for (const bad of ["", "npm start", `--to http://a.example --as shop --key ${KEY}`, "--to https://a.example --as shop"]) assert.equal(readCommands(bad), null);
});

test("every fault breaks what it should, and the repair works", async (t) => {
  const p = spawn(process.execPath, ["start.js"], { cwd: __dirname, env: { ...process.env, DEMO_PORT: PORT, DEMO_VISIT_MS: "600000", DEMO_KEYS: path.join(os.tmpdir(), `no-such-${process.pid}.json`) } });
  t.after(() => p.kill());
  await new Promise((r) => p.stdout.once("data", r));
  const act = async (what, body) => assert.equal((await (await post(`${HOME}/${what}`, body)).json()).problem, null);
  const send = async () => { const k = await (await post(`http://localhost:${PORT + 300}/signin`, { user: "asha" })).json(); return post(`http://localhost:${PORT + 300}/send`, { ...k, amount: 5 }); };
  const uses = { shop: () => post(`http://localhost:${PORT + 100}/buy`, { item: "pen", method: "upi" }), clinic: () => post(`http://localhost:${PORT + 200}/book`, { help: "skin", time: "10:00" }), bank: send };
  const wrong = { shop: { bug: 502, stop: 502, slow: 200 }, clinic: { stop: 500, file: 200, slow: 200 }, bank: { database: 502, key: 401, all: 0 } };
  await Promise.all(Object.keys(uses).map(async (site) => {
    await act("on", { site });
    assert.equal((await uses[site]()).status, 200, site);
    for (const [fault, status] of Object.entries(wrong[site])) {
      await act("break", { site, fault });
      const began = Date.now(), got = await uses[site]().then((r) => r.status, () => 0);
      assert.ok(status === 500 ? got >= 500 : got === status, `${site} ${fault}: ${got}`);
      if (fault === "slow") assert.ok(Date.now() - began > 1200);
      await act("repair", { site });
      if (fault === "database") await new Promise((r) => setTimeout(r, 1500)); // it connects again
      assert.equal((await uses[site]()).status, 200, `${site} after ${fault}`);
    }
  }));
  assert.equal((await post(`${HOME}/off`, { site: "shop" }, {})).status, 404); // another website cannot press the buttons
  assert.equal((await fetch(`http://127.0.0.1:${PORT}/state`)).status, 200);
});
