// Technical lines of the AI agent in everyday words. Only the wording changes: every number is taken from the line itself, and a line that is not known here stays as it is.
export type Proof = { title: string; text: string; share?: number; before?: string };

const time = (ms: string) => { const n = Number(ms.replace(/,/g, "")); return n >= 1000 ? `${+(n / 1000).toFixed(1)} seconds` : `${+(n / 1000).toFixed(2)} seconds`; };
const num = (s: string) => Number(s.replace(/,/g, ""));

/** What a kind of fault means for somebody who does not run servers. */
export const KIND: Record<string, string> = {
  errors: "It is running, but it answers requests with an error.", slow: "It still works, but it takes much too long to answer.", "not reachable": "Nobody can reach it. It does not answer at all.",
  crash: "It stopped working and had to start again.", memory: "It has almost no memory left to work with.", cpu: "It is overloaded: its processor has too much to do.",
  database: "The database behind the shop does not answer as it should.", "stopped sending data": "It stopped telling us how it is doing.", other: "Something is wrong here that does not fit a usual kind of fault.",
};
export const SURE: Record<string, [bars: number, word: string, text: string]> = {
  high: [3, "Quite sure", "The records clearly point here."], medium: [2, "Fairly sure", "Much points here, but not everything."], low: [1, "Not sure", "Treat this as a first idea only."],
};
export const RULES: Record<string, [good: boolean, title: string, text: string]> = {
  same: [true, "Both agree", "AEGIS also checked with fixed rules, without AI. They found the same place."], partly: [false, "They agree in part", "The fixed rules found some of the same places, but not all. Compare both."],
  different: [false, "They disagree", "The fixed rules point to another place. Check both before you decide."], "only the agent": [false, "Only the AI has an answer", "The fixed rules found no clear cause, so be careful with this one."],
  "only the rules": [false, "Only the fixed rules have an answer", "The AI names no cause. Look at the investigation."], "both open": [false, "Nobody knows yet", "The fixed rules found no clear cause either."],
};

export function proofOf(line: string): Proof {
  let m = /^(.+?): ([\d,]+) of ([\d,]+) (?:requests|database calls|calls recorded by its callers|calls) failed(?: \(before: ([^)]+)\))?/.exec(line);
  if (m) return { title: `${m[2]} of ${m[3]} requests to ${m[1]} failed`, text: m[4] ? `Before the problem, ${m[4]} failed.` : "Counted while the problem was going on.", share: num(m[3]) ? num(m[2]) / num(m[3]) : undefined, before: m[4] };
  m = /^(.+?): ([\d,]+) requests, ([\d,]+) failed/.exec(line);
  if (m && num(m[3])) return { title: `${m[3]} of ${m[2]} requests to ${m[1]} failed`, text: "Counted while the problem was going on.", share: num(m[3]) / num(m[2]) };
  m = /^(.+?) called (.+?) ([\d,]+) times, ([\d,]+) failed/.exec(line);
  if (m) return { title: `${m[1]} asked ${m[2]} for help ${m[3]} times`, text: num(m[4]) ? `${m[4]} of these tries failed.` : "Every try worked.", share: num(m[3]) ? num(m[4]) / num(m[3]) : undefined };
  m = /^(.+?): ([\d,]+) (?:error )?lines like "(.+)"/.exec(line);
  if (m) return { title: `${m[1]} reported a problem ${m[2]} times`, text: `Its own message was: “${m[3]}”.` };
  m = /^(.+?): The slowest 5% of the requests took ([\d,.]+) ms or more \(before: ([\d,.]+) ms\)/.exec(line);
  if (m) return { title: `${m[1]} became slow`, text: `Its slowest answers now take ${time(m[2])} or more. Before, it was ${time(m[3])}.` };
  m = /^(.+?): Memory reached (\d+)% of the limit(?: \(before: ([^)]+)\))?/.exec(line);
  if (m) return { title: `${m[1]} used ${m[2]}% of its memory`, text: m[3] ? `Before the problem it was ${m[3]}.` : "It was almost full.", share: num(m[2]) / 100 };
  m = /^(.+?): Not reachable from ([\d:]+) UTC/.exec(line);
  if (m) return { title: `${m[1]} could not be reached`, text: `From ${m[2]} UTC until the end of the checked time.` };
  return { title: line, text: "" };
}

/** The strongest proofs, each said once: the same message is often counted in two places. */
export function proofsOf(lines: string[]): Proof[] {
  const seen = new Set<string>();
  return lines.map(proofOf).filter((p) => !seen.has(p.title) && seen.add(p.title));
}
