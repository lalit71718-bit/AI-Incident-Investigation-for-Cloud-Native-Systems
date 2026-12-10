import fs from "node:fs";
import path from "node:path";
import { randomUUID } from "node:crypto";
import type { AuditEntry } from "./decisions";

// Append-only JSON-lines audit file. Replaced by the PostgreSQL audit table when the FastAPI backend lands.
const file = () => path.join(process.cwd(), "data", "audit.jsonl");

export function readAudit(incidentId?: string): AuditEntry[] {
  try {
    const rows = fs
      .readFileSync(file(), "utf8")
      .split("\n")
      .filter(Boolean)
      .map((l) => JSON.parse(l) as AuditEntry);
    return incidentId ? rows.filter((r) => r.incidentId === incidentId) : rows;
  } catch {
    return [];
  }
}

export function appendAudit(e: Omit<AuditEntry, "id" | "at" | "actor"> & { actor?: string }): AuditEntry {
  const entry: AuditEntry = { id: randomUUID(), at: new Date().toISOString(), actor: "engineer (unauthenticated prototype)", ...e };
  fs.mkdirSync(path.dirname(file()), { recursive: true });
  fs.appendFileSync(file(), JSON.stringify(entry) + "\n");
  return entry;
}
