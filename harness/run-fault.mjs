// Usage: node harness/run-fault.mjs F04 [--wait 240] [--minutes 5]
// reset -> inject -> wait for the fault to show in telemetry -> collect -> reset.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { getFault, here, arg, sleep } from "./lib.mjs";

const id = process.argv[2];
getFault(id);
const waitSec = Number(arg("wait", "240"));
const minutes = arg("minutes", "5");
const settleSec = Number(arg("settle", "0")); // quiet period after reset, used as the no-fault control window

const run = (script, extra = []) => {
  const r = spawnSync(process.execPath, [path.join(here, script), ...extra], { stdio: "inherit", env: process.env });
  if (r.status !== 0) throw new Error(`${script} failed`);
};

// A sleeping or suspended machine stretches the wait and silently ruins the run, so it is treated as a failure.
const pause = async (sec, label) => {
  const t0 = Date.now();
  await sleep(sec * 1000);
  const extra = (Date.now() - t0) / 1000 - sec;
  if (extra > 90) throw new Error(`${label}: took ${Math.round(extra)}s longer than planned (machine slept?). Run discarded; run it again.`);
};

try {
  run("reset.mjs");
  let controlAt = null;
  if (settleSec > 0) {
    console.log(`Settling ${settleSec}s with no fault, to measure what each service normally shows...`);
    await pause(settleSec, "settle");
    controlAt = new Date().toISOString();
  }
  const changedAt = new Date().toISOString();
  run("inject.mjs", [id]);
  console.log(`Waiting ${waitSec}s for the fault to show up in telemetry...`);
  await pause(waitSec, "fault wait");
  run("collect.mjs", [id, "--minutes", minutes, "--changed-at", changedAt, ...(controlAt ? ["--control-at", controlAt] : [])]);
} finally {
  run("reset.mjs");
}
