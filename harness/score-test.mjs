// Usage: node harness/score-test.mjs   Unit tests for lib/score.ts (Node 22.18+ strips TypeScript types).
import assert from "node:assert/strict";
import { normService, rankOf, summarize, costPerIncident } from "../lib/score.ts";

assert.equal(normService("paymentservice"), "payment");
assert.equal(normService("Product-Catalog"), "productcatalog");
assert.equal(rankOf(["checkout", "payment"], "paymentservice"), 2);
assert.equal(rankOf(["a"], "b"), Infinity);

const runs = [
  { incidentId: "a", faultId: "F01", truth: "ad", predicted: ["ad"], rank: 1, ms: 100, tokensIn: 1000, tokensOut: 100 },
  { incidentId: "b", faultId: "F02", truth: "ad", predicted: ["x", "y", "ad"], rank: 3, ms: 300, tokensIn: 3000, tokensOut: 300 },
  { incidentId: "c", faultId: "F03", truth: "email", predicted: [], rank: Infinity, ms: 200, error: "boom" },
];
const s = summarize(runs);
assert.equal(s.n, 3);
assert.equal(s.failed, 1);
assert.ok(Math.abs(s.top1 - 1 / 3) < 1e-9);
assert.ok(Math.abs(s.top3 - 2 / 3) < 1e-9);
assert.equal(s.medianMs, 200);
assert.equal(s.tokensInPerIncident, 2000);
assert.equal(costPerIncident(s), null, "no price -> no cost");
assert.ok(Math.abs(costPerIncident(s, 1, 2) - (2000 * 1 + 200 * 2) / 1e6) < 1e-12);
assert.equal(summarize([]).top1, null);
console.log("score tests ok");
