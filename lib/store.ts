import fs from "node:fs";
import path from "node:path";
import { incidents as fixtures, type Incident } from "./telemetry";

export type StoredIncident = Incident & {
  source: "fixture" | "collected" | "submitted";
  groundTruth?: { faultId: string; type: string; rootCauseService: string };
};

// Fixtures plus any incidents written by harness/collect.mjs into data/incidents/.
export function loadIncidents(): StoredIncident[] {
  const all: StoredIncident[] = fixtures.map((i) => ({ ...i, source: "fixture" as const }));
  const dir = path.join(process.cwd(), "data", "incidents");
  if (!fs.existsSync(dir)) return all;
  for (const f of fs.readdirSync(dir).filter((x) => x.endsWith(".json")).sort().reverse()) {
    try {
      const inc = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8")) as StoredIncident;
      if (inc.id && Array.isArray(inc.telemetry) && Array.isArray(inc.alerts)) all.push({ ...inc, source: f.startsWith("submitted-") ? "submitted" : "collected" });
    } catch {
      // skip unreadable files
    }
  }
  return all;
}

// Saves a user-submitted incident (from the intake form). Written beside collected runs but labelled "submitted" and never scored.
export function saveSubmitted(inc: Incident): StoredIncident {
  const dir = path.join(process.cwd(), "data", "incidents");
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, `submitted-${inc.id}.json`), JSON.stringify(inc, null, 2));
  return { ...inc, source: "submitted" };
}
