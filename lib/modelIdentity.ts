// Which model really answered, and what it used. Same rules as backend/app/model_identity.py, for the built-in version without a backend.
// A value Google does not send is null and is named in "unavailable": never filled in from the requested name, guessed or set to zero.
// No imports, so it can be unit-tested with plain Node.

export const APPROVED_MODEL = "gemini-3.5-flash-lite"; // the only model a benchmark may use without an explicit override
export const API = "https://generativelanguage.googleapis.com/v1beta";

type TokenKey = "input" | "output" | "thinking" | "total";
const TOKENS: TokenKey[] = ["input", "output", "thinking", "total"];

export type CallRecord = {
  requestedModel: string;
  servedModel: string | null; // Google reports one value: modelVersion without a leading "models/"
  modelVersion: string | null;
  responseId: string | null;
  serviceTier: string | null;
  serviceTierSource: "response body" | "response header" | null;
  modelStage: string | null;
  latencyMs: number; // this request only, without waiting before a retry
  httpStatus: number; // 0: no HTTP answer
  tokens: Record<TokenKey | "cached" | "toolPrompt", number | null>;
  identity: "match" | "mismatch" | "unavailable";
  unavailable: string[];
  purpose?: string;
};
export type OnCall = (r: CallRecord) => void;

const text = (v: unknown) => (typeof v === "string" && v ? v : null);
const count = (v: unknown) => (typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null);
const obj = (v: unknown) => (v && typeof v === "object" ? (v as Record<string, unknown>) : {});
const modelName = (v: unknown) => text(text(v)?.replace(/^models\//, ""));

export function fromRest(requested: string, status: number, latencyMs: number, data?: unknown, headers?: Headers): CallRecord {
  const d = obj(data);
  const u = obj(d.usageMetadata);
  const servedModel = modelName(d.modelVersion);
  const body = text(u.serviceTier);
  const header = text(headers?.get("x-gemini-service-tier"));
  const tokens = {
    input: count(u.promptTokenCount),
    output: count(u.candidatesTokenCount),
    thinking: count(u.thoughtsTokenCount),
    total: count(u.totalTokenCount),
    cached: count(u.cachedContentTokenCount),
    toolPrompt: count(u.toolUsePromptTokenCount),
  };
  const r = {
    requestedModel: requested,
    servedModel,
    modelVersion: text(d.modelVersion),
    responseId: text(d.responseId),
    serviceTier: body ?? header,
    serviceTierSource: body ? ("response body" as const) : header ? ("response header" as const) : null,
    modelStage: text(obj(d.modelStatus).modelStage),
    latencyMs,
    httpStatus: status,
    tokens,
    identity: servedModel === null ? ("unavailable" as const) : servedModel === modelName(requested) ? ("match" as const) : ("mismatch" as const),
  };
  const fields = (["servedModel", "modelVersion", "responseId", "serviceTier"] as const).filter((k) => r[k] === null);
  return { ...r, unavailable: [...fields, ...TOKENS.filter((k) => tokens[k] === null).map((k) => `tokens.${k}`)] };
}

const answered = (rs: CallRecord[]) => rs.filter((r) => r.httpStatus === 200);

/** Totals over the answered requests; null when any of them did not report the value, because a partial sum would look complete. */
export function sumTokens(rs: CallRecord[]): Record<TokenKey, number | null> {
  const a = answered(rs);
  const sum = (k: TokenKey) => (a.length && a.every((r) => r.tokens[k] !== null) ? a.reduce((n, r) => n + (r.tokens[k] ?? 0), 0) : null);
  return { input: sum("input"), output: sum("output"), thinking: sum("thinking"), total: sum("total") };
}

export type IdentitySummary = { status: CallRecord["identity"]; requested: string[]; served: string[] };
export function summarizeIdentity(rs: CallRecord[]): IdentitySummary {
  const a = answered(rs);
  const status = a.some((r) => r.identity === "mismatch") ? "mismatch" : a.length && a.every((r) => r.identity === "match") ? "match" : "unavailable";
  const unique = (xs: (string | null)[]) => [...new Set(xs.filter((x): x is string => x !== null))].sort();
  return { status, requested: unique(rs.map((r) => r.requestedModel)), served: unique(a.map((r) => r.servedModel)) };
}

export type Preflight = {
  ok: boolean;
  requestedModel: string;
  expectedServedModel: string;
  override: string | null;
  checks: { name: string; ok: boolean; detail: string }[];
  record: CallRecord | null;
};

/** Stops a benchmark. The fallback to offline rules must rethrow it, never hide it. */
export class ModelIdentityError extends Error {
  record: CallRecord | null;
  preflight: Preflight | null;
  constructor(message: string, record: CallRecord | null = null, preflight: Preflight | null = null) {
    super(message);
    this.name = "ModelIdentityError";
    this.record = record;
    this.preflight = preflight;
  }
}

/** Checks every answered request of a benchmark. A failed request (for example HTTP 429) names no model and stays an ordinary model failure. */
export function identityGuard(expected: string): OnCall {
  return (r) => {
    if (r.httpStatus !== 200 || r.servedModel === expected) return;
    const got = r.servedModel ? `was ${r.servedModel}` : "is unavailable (Google did not report it)";
    throw new ModelIdentityError(`Benchmark stopped: the served model ${got}, expected ${expected}.`, r);
  };
}

/** Fail closed: an answer counts in a benchmark only with a record of the approved model. */
export function requireVerified(rs: CallRecord[], expected: string): void {
  const a = answered(rs);
  if (!a.length) throw new ModelIdentityError("Benchmark stopped: an answer arrived without a model identity record, so it is not known which model gave it.");
  a.forEach(identityGuard(expected));
}

type Ask = (prompt: string, key: string, model: string, onCall?: OnCall) => Promise<{ text: string }>;

/** Runs before a benchmark. The first failed check ends it. At most one tiny generation request; the report never contains the key.
 * This version has no agent path and always calls the Gemini Developer API, so there is no Vertex AI setting to check. */
export async function preflight(key: string | undefined, model: string, ask: Ask, accept: string | null = null): Promise<Preflight> {
  const out: Preflight = { ok: false, requestedModel: model, expectedServedModel: accept ?? APPROVED_MODEL, override: accept, checks: [], record: null };
  const check = (name: string, ok: boolean, detail: string) => {
    out.checks.push({ name, ok, detail });
    return ok;
  };
  if (!check("API key", !!key, key ? "present" : "GEMINI_API_KEY is not set") || !key) return out;
  const approved = model === APPROVED_MODEL;
  if (!check("Requested model", approved || accept !== null, approved ? model : `${model} is not the approved model ${APPROVED_MODEL}${accept ? "; allowed by the override" : ""}`)) return out;
  let found = false;
  let detail = "request failed";
  try {
    const res = await fetch(`${API}/models/${model}`, { headers: { "x-goog-api-key": key } });
    const methods = res.ok ? obj(await res.json()).supportedGenerationMethods : null;
    found = Array.isArray(methods) && methods.includes("generateContent");
    detail = found ? "model found and supports generateContent" : res.ok ? "model does not list generateContent" : `HTTP ${res.status}`;
  } catch {
    // keep "request failed": the cause is not needed and could carry request details
  }
  if (!check("API access", found, detail)) return out;
  let answer: string;
  try {
    answer = (await ask('Return this JSON array and nothing else: ["ok"]', key, model, (r) => (out.record = { ...r, purpose: "preflight" }))).text;
  } catch (e) {
    check("Test request", false, (e as Error).message);
    return out;
  }
  check("Test request", true, "answered");
  const got = (out.record as CallRecord | null)?.servedModel ?? null;
  const served = check("Served model", got === out.expectedServedModel, `${got ?? "unavailable"}, expected ${out.expectedServedModel}`);
  let json = false;
  try {
    json = Array.isArray(JSON.parse(answer));
  } catch {
    // reported below
  }
  out.ok = check("JSON answer", json, json ? "a JSON array, as requested" : "not the requested JSON array") && served;
  return out;
}

export async function requirePreflight(...args: Parameters<typeof preflight>): Promise<Preflight> {
  const p = await preflight(...args);
  if (p.ok) return p;
  const failed = p.checks.filter((c) => !c.ok).map((c) => `${c.name}: ${c.detail}`);
  throw new ModelIdentityError(`Preflight failed, no incident was sent. ${failed.join("; ")}`, p.record, p);
}
