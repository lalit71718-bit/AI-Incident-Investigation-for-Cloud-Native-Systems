// Usage: node harness/identity-test.mjs   Model identity, token accounting, preflight and stop rule of the built-in version. No network: fetch is replaced.
import assert from "node:assert/strict";
import { registerHooks } from "node:module";
// The app's TypeScript imports leave out ".ts" and use "@/"; plain Node needs both spelled out.
const root = new URL("../", import.meta.url);
registerHooks({
  resolve(spec, ctx, next) {
    if (spec.startsWith("@/")) return next(new URL(`${spec.slice(2)}.ts`, root).href, ctx);
    if (spec.startsWith("./") && ctx.parentURL?.startsWith(new URL("lib/", root).href) && !spec.endsWith(".ts")) return next(`${spec}.ts`, ctx);
    return next(spec, ctx);
  },
});
const { APPROVED_MODEL: M, fromRest, identityGuard, ModelIdentityError, preflight, sumTokens } = await import("../lib/modelIdentity.ts");
const { callGemini, investigate } = await import("../lib/investigate.ts");
const { baselineRaw } = await import("../lib/baseline.ts");

const { engineInput } = await import("../lib/isolation.ts");
const { publicResults } = await import("../lib/results.ts");
const { requireVerified } = await import("../lib/modelIdentity.ts");
const route = await import("../app/api/evaluate/route.ts");

const KEY = "test-key-that-must-never-appear";
process.env.GEMINI_API_KEY = KEY;
process.env.GEMINI_MODEL = M;
const good = [{ title: "t", service: "pay", confidence: "high", rationale: "r", evidence: [{ id: "l1", service: "pay" }] }];
const inc = { id: "i", title: "t", window: "w", alerts: ["a"], telemetry: [{ id: "l1", kind: "log", service: "pay", ts: "0", text: "ERROR x" }], source: "fixture" };
const body = (answer = good, over = {}) => ({
  candidates: [{ content: { parts: [{ text: typeof answer === "string" ? answer : JSON.stringify(answer) }] } }],
  usageMetadata: { promptTokenCount: 100, candidatesTokenCount: 20, thoughtsTokenCount: 30, totalTokenCount: 150, serviceTier: "standard" },
  modelVersion: M, responseId: "resp-1", modelStatus: { modelStage: "STABLE" }, ...over,
});
let posts = 0;
const google = (answer, { status = 200, getStatus = 200 } = {}) => {
  posts = 0;
  globalThis.fetch = async (_url, init) => {
    if (init?.method !== "POST") return Response.json({ supportedGenerationMethods: ["generateContent"] }, { status: getStatus });
    posts++;
    return Response.json(answer, { status });
  };
};

// every field, and the original answer is unchanged
google(body());
let r = await investigate(inc);
const [c] = r.geminiCalls;
assert.equal(r.mode, "gemini");
assert.deepEqual([c.requestedModel, c.servedModel, c.modelVersion, c.responseId, c.serviceTier, c.identity, c.purpose, c.unavailable.length], [M, M, M, "resp-1", "standard", "match", "first-answer", 0]);
assert.deepEqual(r.tokenUsage, { input: 100, output: 20, thinking: 30, total: 150 });
assert.ok(Number.isInteger(c.latencyMs) && !JSON.stringify(r).includes(KEY));

// missing is unavailable; a reported zero stays zero
const none = fromRest(M, 200, 1, {});
assert.equal(none.identity, "unavailable");
assert.equal(none.unavailable.length, 8);
assert.ok(Object.values(none.tokens).every((v) => v === null));
assert.equal(fromRest(M, 200, 1, { usageMetadata: { thoughtsTokenCount: 0 } }).tokens.thinking, 0);
assert.equal(sumTokens([c, none]).input, null, "a partial sum is not shown as a total");
assert.equal(fromRest(M, 200, 1, {}, new Headers({ "x-gemini-service-tier": "flex" })).serviceTierSource, "response header");

// another model: recorded in the app, stopped in a benchmark, never hidden by the fallback
google(body(good, { modelVersion: "gemini-9-other" }));
r = await investigate(inc);
assert.deepEqual([r.mode, r.modelIdentity.status, r.modelIdentity.served], ["gemini", "mismatch", ["gemini-9-other"]]);
for (const answer of [body(good, { modelVersion: "gemini-9-other" }), body(good, { modelVersion: undefined })]) {
  google(answer);
  await assert.rejects(investigate(inc, undefined, identityGuard(M)), ModelIdentityError);
  await assert.rejects(baselineRaw(inc, KEY, M, identityGuard(M)), ModelIdentityError);
  assert.equal(posts, 2);
}
google({}, { status: 400 });
r = await investigate(inc, undefined, identityGuard(M));
assert.deepEqual([r.mode, r.geminiCalls.map((x) => x.httpStatus)], ["offline-heuristic", [400]]);

// preflight
const check = async (answer, opts = {}, model = M, accept = null, key = KEY) => {
  google(answer, opts);
  const p = await preflight(key, model, callGemini, accept);
  assert.ok(!JSON.stringify(p).includes(KEY));
  return [p.ok, p.checks.filter((x) => !x.ok).map((x) => x.name).join(), posts];
};
assert.deepEqual(await check(body(["ok"])), [true, "", 1]);
assert.deepEqual(await check(body(["ok"]), {}, M, null, ""), [false, "API key", 0]);
assert.deepEqual(await check(body(["ok"]), {}, "gemini-2.5-flash"), [false, "Requested model", 0]);
assert.deepEqual(await check(body(["ok"]), {}, "gemini-2.5-flash", M), [true, "", 1]);
assert.deepEqual(await check(body(["ok"]), { getStatus: 403 }), [false, "API access", 0]);
assert.deepEqual(await check(body(["ok"], { modelVersion: `${M}-001` })), [false, "Served model", 1]);
assert.deepEqual(await check(body(["ok"], { modelVersion: `${M}-001` }), {}, M, `${M}-001`), [true, "", 1]);
assert.deepEqual(await check(body(["ok"], { modelVersion: undefined }), {}, M, `${M}-001`), [false, "Served model", 1]);
assert.deepEqual(await check(body("words")), [false, "JSON answer", 1]);

// only a verified record counts
for (const records of [[], [fromRest(M, 429, 1)], [fromRest(M, 200, 1, {})], [fromRest(M, 200, 1, { modelVersion: 7 })], [fromRest(M, 200, 1, { modelVersion: "gemini-2.5-flash" })]]) assert.throws(() => requireVerified(records, M), ModelIdentityError);
requireVerified([fromRest(M, 503, 1), fromRest(M, 200, 1, { modelVersion: M })], M);

// the correct answer reaches neither the model nor a result
const X = "zz-canary-answer";
const marked = { ...inc, id: `run-${X}`, title: X, note: X, expected: X, groundTruth: { faultId: X, type: X, rootCauseService: X }, telemetry: inc.telemetry.map((t) => ({ ...t, label: X })) };
assert.deepEqual(engineInput(marked, "case-01"), { id: "case-01", title: "", note: "", window: "w", alerts: ["a"], telemetry: inc.telemetry });
google(body());
const inner = globalThis.fetch;
const sent = [];
globalThis.fetch = (u, init) => (sent.push(String(init?.body ?? "")), inner(u, init));
assert.ok(!JSON.stringify([await investigate(marked), sent]).includes(X));

// the evaluation route, in an empty folder so that no real run or result is touched
const { mkdtempSync, mkdirSync, writeFileSync, readFileSync, existsSync, rmSync } = await import("node:fs");
const { tmpdir } = await import("node:os");
const { join } = await import("node:path");
const dir = mkdtempSync(join(tmpdir(), "aegis-"));
const home = process.cwd();
const evaluate = async (answer, opts) => {
  google(answer, opts);
  const res = await route.POST(new Request("http://x/api/evaluate"));
  return [res.status, await res.text()];
};
try {
  process.chdir(dir);
  mkdirSync("data/incidents", { recursive: true });
  writeFileSync("data/incidents/run.json", JSON.stringify({ ...marked, source: "collected" }));
  let [status, text] = await evaluate(body(good, { modelVersion: "gemini-2.5-flash" }));
  assert.ok(status === 409 && !text.includes(X) && !existsSync("data/results.json"), "a stopped run is not saved");
  [status, text] = await evaluate(body());
  const saved = readFileSync("data/results.json", "utf8");
  assert.ok(status === 200 && !text.includes(X) && !saved.includes(X));
  assert.deepEqual([JSON.parse(text).results.rows[0].case, JSON.parse(text).results.rows[0].aegisFailure], ["case-01", null]);
  // a failed model call is a miss, although the offline rules name the correct service
  writeFileSync("data/incidents/run.json", JSON.stringify({ ...marked, source: "collected", groundTruth: { faultId: "Z", type: "z", rootCauseService: "pay" } }));
  const ask = globalThis.fetch;
  google(body(["ok"]));
  const fine = globalThis.fetch;
  let n = 0;
  globalThis.fetch = async (u, init) => (init?.method === "POST" && ++n > 1 ? Response.json({}, { status: 400 }) : fine(u, init));
  const failedRun = (await (await route.POST(new Request("http://x/api/evaluate"))).json()).results;
  globalThis.fetch = ask;
  assert.deepEqual([failedRun.aegis.summary.top1, failedRun.aegis.summary.failed, failedRun.rows[0].aegisRank], [0, 1, null]);
  assert.match(failedRun.rows[0].aegisFailure, /HTTP 400/);
} finally {
  process.chdir(home);
  rmSync(dir, { recursive: true });
}

// results saved earlier are shown without answers
const old = { at: "", scored: 1, notes: [], rows: [{ incidentId: X, faultId: X, truth: X, aegis: [X], baseline: [X], aegisRank: 1, baselineRank: 1 }], notRun: [{ faultId: "F03", type: X, rootCauseService: X }] };
assert.ok(!JSON.stringify(publicResults(old)).includes(X) && publicResults(old).rows[0].baselineRan && old.rows[0].truth === X);
console.log("model identity tests passed");
