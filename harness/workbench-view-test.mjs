// Usage: node harness/workbench-view-test.mjs   The helpers behind the investigation of stored telemetry in the Workbench.
import assert from "node:assert/strict";
import fs from "node:fs";
import { test } from "node:test";
import { AGREEMENT, availability, behind, describe, EVENTS, FAILURE, GROUPS, IMPACT, itemsOf, kindOf, limits, mapOf, offset, OPINION_CHECK, originals, OUTCOME, RELATION, statusOf, TABLES, utc, utcDay, utcTime } from "../lib/workbenchView.ts";

const py = (f) => fs.readFileSync(new URL(`../backend/app/intelligence/${f}.py`, import.meta.url), "utf8");
const words = (s) => [...s.matchAll(/"([^"]+)"/g)].map((m) => m[1]);

test("every word of the backend has a word on the page", () => {
  const t = py("timeline");
  const kinds = [...words(t.match(/^KEEP = \(.*?\)/ms)[0]), ...[...t.matchAll(/self\.add\([^"\n]*?, "([a-z-]+)",/g)].map((m) => m[1]), ...[...t.match(/^KIND = \{.*?\}/ms)[0].matchAll(/: "([^"]+)"/g)].map((m) => m[1]), "failed-traces", "slow-traces",
    ...[...t.match(/^BEGIN = \{.*\}/m)[0].matchAll(/"([a-z]+)": "/g)].map((m) => m[1]).filter((k) => !["cpu", "memory", "crash"].includes(k))];
  assert.ok(kinds.length > 10);
  for (const k of kinds) assert.ok(EVENTS[k], `timeline event ${k}`);
  for (const [, group] of Object.values(EVENTS)) assert.ok(GROUPS.some(([g]) => g === group), group);
  for (const l of words(py("dependencies").match(/^DIRECT, INDIRECT.*$/m)[0])) assert.ok(IMPACT[l], `impact ${l}`);
  const letters = [...py("citations").matchAll(/^ +"(\w+)": \("([A-Z])", /gm)];
  assert.ok(letters.length >= 10);
  for (const [, table, letter] of letters) assert.ok(TABLES.some(([a, b]) => a === table && b === letter), `${table} ${letter}`);
  for (const r of ["duplicate", "shared cause", "similar", "unrelated"]) assert.ok(RELATION[r] && py("related").includes(`"${r}"`), r);
  for (const o of ["diagnosis", "insufficient", "no-fault"]) assert.ok(OUTCOME[o]);
});

test("the status says who decided, and never that an incident is solved", () => {
  const run = (x) => ({ diagnoses: 0, outcome: null, ...x });
  assert.equal(statusOf("no-diagnosis", undefined, false), "Not investigated yet");
  assert.equal(statusOf("pending", run({ diagnoses: 1, outcome: "diagnosis" }), true), "Suspected cause, waiting for a person");
  assert.equal(statusOf("no-diagnosis", run({ outcome: "no-fault" }), true), "Investigated: no fault found in the data");
  assert.equal(statusOf("no-diagnosis", run({ outcome: "insufficient" }), true), "Investigated: no cause named");
  assert.equal(statusOf("confirmed", run({ diagnoses: 1 }), true), "Cause confirmed by a person");
  assert.equal(statusOf("rejected", run({ diagnoses: 1 }), true), "Diagnosis rejected by a person");
  for (const g of ["no-diagnosis", "pending", "confirmed", "corrected", "approved", "blocked", "rejected"]) assert.ok(!/solved|resolved|closed|fixed/i.test(statusOf(g, run({}), true)));
});

test("times are UTC and distances are signed", () => {
  assert.equal(utc("2026-12-27T20:08:19.123+00:00"), "2026-12-27 20:08:19 UTC");
  assert.equal(utc(null), "not known");
  // the same moment, sent by a database that is set to Indian time: it was shown as "12:35:30 UTC"
  assert.equal(utc("2026-12-28T12:35:30+05:30"), "2026-12-28 07:05:30 UTC");
  assert.equal(utcTime("2026-12-28T12:35:30.123456+05:30"), "07:05:30");
  assert.equal(utcDay("2026-12-28T02:00:00+05:30"), "2026-12-27");
  assert.equal(utc("2026-12-28T07:05:30"), "2026-12-28 07:05:30 UTC");
  const a = "2026-12-27T20:00:00Z";
  assert.deepEqual(["2026-12-27T20:00:05Z", "2026-12-27T20:02:05Z", "2026-12-27T19:59:50Z", "2026-12-27T22:03:00Z"].map((x) => offset(x, a)), ["+5 s", "+2 min 05 s", "−10 s", "+2 h 03 min"]);
});

const cover = (service, signal, x = {}) => ({ id: `B${service}${signal}`, service, signal, window: "incident", status: "received", records: 5, usuallySent: true, arrivalTimeUsed: 0, ...x });
const snap = (x = {}) => ({ scope: { preliminary: false }, coverage: [cover("a", "logs"), cover("a", "metrics", { window: "before" })], traces: [], gaps: [], shortened: [], leftOut: {}, noLongerStored: [], requestCoverage: { text: "about 50%" }, ...x });

test("limits of the data are said, and only when they exist", () => {
  assert.deepEqual(limits(snap(), 0).map((l) => l.text), ["about 50%"]);
  const all = limits(snap({ scope: { preliminary: true }, noLongerStored: ["earlier: logs"], shortened: [{ what: "logs", used: 10, available: 2000 }], leftOut: { evidence: 3 }, gaps: [{ id: "G1" }],
    coverage: [cover("a", "logs", { status: "missing" }), cover("b", "logs", { status: "missing", usuallySent: false }), cover("c", "traces", { arrivalTimeUsed: 2 })],
    traces: [{ id: "N1", window: "incident", stored: 10, incomplete: 4 }] }), 7);
  const t = all.map((l) => l.text).join("\n");
  for (const w of ["Preliminary", "7 record(s)", "Expired", "a logs. Missing data is not a sign of health", "in 4 of 10 traces", "1 gap(s)", "c traces", "10 of 2,000", "3 evidence"]) assert.ok(t.includes(w), w);
  assert.ok(!t.includes("b logs"), "a signal that is never sent is not called missing");
  assert.deepEqual(availability(snap()).map((r) => [r.service, Object.keys(r.signals)]), [["a", ["logs"]]]);
});

test("items are found by id and lead to their originals", () => {
  const s = { evidence: [{ id: "R1", kind: "log", recordId: 9, text: "x", severity: "ERROR", traceId: "ab" }, { id: "T1", traceId: "cd" }], logPatterns: [{ id: "L1", count: 3, pattern: "boom", ref: { examples: [9, 9, 12] } }], calls: [{ id: "D1", examples: ["ef"] }] };
  const items = itemsOf(s);
  assert.deepEqual([...items.keys()].sort(), ["D1", "L1", "R1", "T1"]);
  assert.deepEqual(originals(items.get("R1")), { records: [9], traces: ["ab"] });
  assert.deepEqual(originals(items.get("L1")), { records: [9, 12], traces: [] });
  assert.deepEqual(originals(items.get("D1")), { records: [], traces: ["ef"] });
  assert.equal(describe(items.get("L1")), '3 × "boom"');
  assert.equal(describe({ id: "N1", window: "incident", stored: 136, failed: 64, incomplete: 1 }), "136 traces, 64 failed, 1 incomplete");
  assert.equal(describe({ id: "N4", window: "incident", requestsStored: 544, requestsCounted: 522, share: 1 }), "requests of all services together: 544 in the stored traces, 522 counted");
  assert.equal(kindOf("L1"), "Error lines");
});

test("the map takes calls and labels as they are, and an unknown service is not healthy", () => {
  const a = { impact: [{ service: "pay", label: "suspected cause" }], dependencies: [{ caller: "shop", target: "pay", calls: 4, failed: 2, evidence: ["D1"] }], observed: [{ service: "pay", evidence: ["R1"] }],
    problems: [{ causes: [{ service: "pay", evidence: ["C1"] }], candidates: [{ service: "pay", supports: [{ evidence: ["C1", "L1"] }], opposes: [{ evidence: ["Q1"] }] }] }] };
  const m = mapOf(a);
  assert.deepEqual(m.nodes.map((n) => [n.service, n.status, n.tone]), [["pay", "trouble", "cause"], ["shop", "no-data", "unknown"]]);
  assert.deepEqual([m.edges[0].from, m.edges[0].to, m.edges[0].errors, m.edges[0].evidence], ["shop", "pay", 2, ["D1"]]);
  assert.deepEqual(behind(a, "pay"), ["C1", "L1", "Q1", "R1"]);
});

test("every word of a second opinion has a word on the page", () => {
  const o = fs.readFileSync(new URL("../backend/app/opinion.py", import.meta.url), "utf8");
  const results = [...o.matchAll(/"result": ("[a-z-]+")(?: if \w+ else ("[a-z-]+"))?/g)].flatMap((m) => [m[1], m[2]]).filter(Boolean).map((x) => x.slice(1, -1));
  assert.deepEqual([...new Set(results)].sort(), Object.keys(AGREEMENT).sort());
  for (const f of [...words(o.match(/^FAILURES = .*$/m)[0]), "other"]) assert.ok(FAILURE[f], f);
  for (const s of words(o.match(/status = "unsupported".*$/m)[0]).filter((x) => x !== "other")) assert.ok(OPINION_CHECK[s], s);
});
