// Usage: node harness/remediation-test.mjs   What the remediation page shows to whom, and that it knows every word of the backend.
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { clock, figures, LOOK, options, RUN_WORD, STEPS, stepsDone, usableDryRun, waitFor } from "../lib/remediation.ts";

const read = (f) => fs.readFileSync(new URL(`../${f}`, import.meta.url), "utf8");
const words = (s) => [...s.matchAll(/'([a-z -]+)'/g)].map((m) => m[1]);
const sql = read("backend/migrations/012_remediation.sql");
const T = "2026-01-01T10:00:00+00:00", LATER = "2026-01-01T10:05:00+00:00";
const run = (x = {}) => ({ id: "r", kind: "dry-run", state: "passed", startedAt: LATER, endedAt: LATER, result: {}, ...x });
const request = (x = {}) => ({ state: "pending", requestedBy: "dev@x", decidedAt: null, approvalExpired: false, recommendation: { executable: true, whyNotExecutable: null }, dryRuns: [], execution: null, verifications: [], ...x });
const approved = (x = {}) => request({ state: "approved", decidedAt: T, dryRuns: [run()], ...x });
const all = () => true, developer = (p) => p === "investigate", auditor = () => false;

test("every state of the database has its own sign, look and word", () => {
  const states = words(sql.match(/state\s+text NOT NULL DEFAULT 'pending'[^\n]*IN \(([^)]+)\)/)[1]);
  assert.equal(states.length, 7);
  const verdicts = words(sql.match(/verdict[^\n]*IN \(([^)]+)\)/)[1]);
  assert.deepEqual([...verdicts].sort(), ["insufficient evidence", "not recovered", "partially recovered", "recovered"]);
  for (const s of [...states, ...verdicts]) assert.ok(LOOK[s], s);
  for (const group of [states, verdicts]) assert.equal(new Set(group.map((s) => LOOK[s].join())).size, group.length, "two states look the same");
  for (const s of ["passed", "blocked", "running", "succeeded", "failed", "timed-out", "unknown"]) assert.ok(sql.includes(`'${s}'`) && RUN_WORD[s], s);
});

test("a finished execution is never called a recovery", () => {
  for (const w of Object.values(RUN_WORD)) assert.doesNotMatch(w, /recover/i);
  const q = approved({ state: "completed", execution: run({ kind: "execution", state: "succeeded", canBeChecked: true }) });
  assert.deepEqual(stepsDone(q), [true, true, true, true, false]);
  assert.equal(STEPS.length, 5);
});

test("who may do what", () => {
  const q = request();
  assert.deepEqual([options(q, all, "o@x").decide, options(q, developer, "dev@x").decide, options(q, auditor, "a@x").decide], [true, false, false]);
  assert.deepEqual([options(q, developer, "dev@x").cancel, options(q, developer, "other@x").cancel, options(q, auditor, "dev@x").cancel], [true, false, false]);
  assert.match(options(q, developer, "dev@x").hint, /cannot approve/);
  assert.deepEqual([options(approved(), all, "o").execute, options(approved(), developer, "o").execute, options(approved(), auditor, "o").execute], [true, false, false]);
  assert.deepEqual(Object.values(options(approved(), auditor, "a")).slice(0, 5), [false, false, false, false, false]);
});

test("no execution button without each step", () => {
  const no = (x) => assert.equal(options(x, all, "o").execute, false);
  no(request({ dryRuns: [run()] }));
  no(approved({ dryRuns: [] }));
  no(approved({ dryRuns: [run({ state: "blocked" })] }));
  no(approved({ dryRuns: [run(), run({ state: "blocked" })] })); // the newest one counts
  no(approved({ decidedAt: LATER, dryRuns: [run({ startedAt: T })] })); // before the approval
  no(approved({ approvalExpired: true }));
  no(approved({ recommendation: { executable: false, whyNotExecutable: "no way back" } }));
  for (const state of ["rejected", "executing", "completed", "failed", "cancelled"]) no(approved({ state }));
  assert.ok(usableDryRun(approved()));
  assert.match(options(approved({ recommendation: { executable: false, whyNotExecutable: "no way back" } }), all, "o").hint, /Practice only. no way back/);
});

test("times and numbers", () => {
  const now = Date.parse(T);
  assert.deepEqual([waitFor(LATER, now), waitFor(T, now + 5000), waitFor(undefined, now), clock(300), clock(65), clock(5)], [300, 0, 0, "5:00", "1:05", "0:05"]);
  assert.equal(figures({ requests: 200, failed: 3, failedShare: 0.015, p95Ms: 41.6, errorLines: 2 }), "200 requests, 3 failed (1.5%), the slowest 5% take 42 ms or more, 2 error lines");
  assert.equal(figures({ requests: 0, failed: 0, failedShare: null, p95Ms: null, errorLines: 0 }), "0 requests, 0 failed, 0 error lines");
});

test("the audit words of the backend are known to the page", () => {
  const said = new Set(["workflow"].flatMap((f) => [...read(`backend/app/remediation/${f}.py`).matchAll(/"(remediation_[a-z_]+)"/g)].map((m) => m[1])));
  assert.equal(said.size, 9);
  for (const w of said) assert.ok(read("lib/decisions.ts").includes(`"${w}"`), w);
});
