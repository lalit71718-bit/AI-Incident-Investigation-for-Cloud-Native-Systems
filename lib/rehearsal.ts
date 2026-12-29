// The failure rehearsal, as the backend describes it (backend/app/rehearsal.py), and its sentences.
export type Kind = "errors" | "slow" | "down";
export type Said = { service: string; failure: string; confidence: string | null } | null;
export type Fix = { id: string; text: string };
export type Cell = { target: string; kind: Kind; verdict: "found" | "unclear" | "wrong"; said: Said; fix: Fix[] | null; sign: (Fix & { shows: string }) | null; sees: string | null; real: { what: string; verdict: string; said: Said; same: boolean } | null };
export type Target = { name: string; hidden: boolean; database: boolean };
export type Last = { state: "running" | "done" | "failed"; phase: "pretend" | "real"; demo: string | null; environment: string; at: string; targets: Target[]; cells: Cell[]; done: number; total: number; problem: string | null; compared: boolean };

export const score = (cells: Cell[]) => ({ all: cells.length, found: cells.filter((c) => c.verdict === "found").length });

const WHAT: Record<Kind, string> = { errors: "answers with errors", slow: "becomes 2 seconds slower", down: "stops completely" };
export const failureWords = (name: string, kind: Kind) => `If ${name} ${WHAT[kind]}`;

export function readingOf(c: Cell, name: (s: string) => string): string {
  if (!c.said) return `AEGIS would name no cause. It says so, instead of guessing.${c.sees ? ` But it would show for ${name(c.target)}: “${c.sees}”.` : ""}`;
  const sure = c.said.confidence ? ` (confidence: ${c.said.confidence})` : "";
  if (c.verdict === "found") return `AEGIS would name ${name(c.said.service)}${sure}. That is right.`;
  if (c.verdict === "wrong") return `AEGIS would name ${name(c.said.service)}${sure}. That is wrong: the pretend failure is in ${name(c.target)}.`;
  return `AEGIS would name ${name(c.said.service)}, but others just as much.`;
}
