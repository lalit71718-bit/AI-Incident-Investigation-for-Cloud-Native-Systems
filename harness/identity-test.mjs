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
console.log("model identity tests passed");
