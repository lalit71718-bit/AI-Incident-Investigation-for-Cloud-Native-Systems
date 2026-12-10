// Usage: node harness/run-fault.mjs F04 [--wait 240] [--minutes 5]
// reset -> inject -> wait for the fault to show in telemetry -> collect -> reset.
import { spawnSync } from "node:child_process";
import path from "node:path";
import { getFault, here, arg, sleep } from "./lib.mjs";

const id = process.argv[2];
getFault(id);
const waitSec = Number(arg("wait", "240"));
const minutes = arg("minutes", "5");

const run = (script, extra = []) => {
  const r = spawnSync(process.execPath, [path.join(here, script), ...extra], { stdio: "inherit", env: process.env });
  if (r.status !== 0) throw new Error(`${script} failed`);
};

try {
  run("reset.mjs");
  const changedAt = new Date().toISOString();
  run("inject.mjs", [id]);
  console.log(`Waiting ${waitSec}s for the fault to show up in telemetry...`);
  await sleep(waitSec * 1000);
  run("collect.mjs", [id, "--minutes", minutes, "--changed-at", changedAt]);
} finally {
  run("reset.mjs");
}
