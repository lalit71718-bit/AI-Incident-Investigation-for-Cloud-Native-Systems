// Shared helpers for the fault harness (Node 18+, no dependencies).
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

export const here = path.dirname(fileURLToPath(import.meta.url));
export const catalog = JSON.parse(fs.readFileSync(path.join(here, "faults.json"), "utf8")).faults;

export function getFault(id) {
  const f = catalog.find((x) => x.id === id);
  if (!f) throw new Error(`Unknown fault "${id}". Known: ${catalog.map((x) => x.id).join(", ")}`);
  return f;
}

export function demoDir() {
  const d = process.env.DEMO_DIR;
  if (!d) throw new Error("Set DEMO_DIR to the folder of your opentelemetry-demo checkout (the one with compose.yaml).");
  if (!["compose.yaml", "docker-compose.yml"].some((n) => fs.existsSync(path.join(d, n)))) throw new Error(`No compose.yaml or docker-compose.yml in DEMO_DIR (${d}).`);
  return d;
}

export function flagFile() {
  const f = path.join(demoDir(), "src", "flagd", "demo.flagd.json");
  if (!fs.existsSync(f)) throw new Error(`Flag file not found: ${f}`);
  return f;
}

export function readFlags() {
  const file = flagFile();
  return { file, json: JSON.parse(fs.readFileSync(file, "utf8")) };
}

export function writeFlags(file, json) {
  fs.writeFileSync(file, JSON.stringify(json, null, 2) + "\n");
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i > -1 ? process.argv[i + 1] : fallback;
}

// The harness injects faults and reads telemetry. It must only ever talk to a system the team owns, which in practice means this machine.
export function assertLocalTarget(...urls) {
  if (process.env.AEGIS_ALLOW_REMOTE_TARGET === "1") return;
  for (const u of urls) {
    const host = new URL(u).hostname.replace(/^\[|\]$/g, "");
    if (!["localhost", "127.0.0.1", "::1"].includes(host)) {
      throw new Error(`Refusing to collect from "${host}": the harness targets local, team-owned systems only. Set AEGIS_ALLOW_REMOTE_TARGET=1 only for a system your team owns.`);
    }
  }
}

// Where a collected incident came from, stored with it. No machine name, no personal data.
export function provenance() {
  let demoCommit = null;
  try {
    demoCommit = execFileSync("git", ["rev-parse", "--short", "HEAD"], { cwd: demoDir(), encoding: "utf8" }).trim();
  } catch {
    /* not a git checkout: leave it null rather than guess */
  }
  return {
    origin: "OpenTelemetry Demo (open source), run by the team on a team-owned machine",
    collector: "harness/collect.mjs",
    demoCommit,
    collectedAt: new Date().toISOString(),
    platform: `${os.platform()} ${os.arch()}`,
    node: process.version,
    containsClientData: false,
  };
}
