import { type Incident, type TelemetryItem, type EvidenceRef, type VerifiedEvidence, redactItems, verifyEvidence } from "./telemetry";
import { type CallRecord, fromRest, type IdentitySummary, ModelIdentityError, type OnCall, summarizeIdentity, sumTokens } from "./modelIdentity";
import { engineInput } from "./isolation";

export type Hypothesis = {
  title: string;
  service: string;
  confidence: "low" | "medium" | "high";
  rationale: string;
  evidence: VerifiedEvidence[];
  status: "confirmed-by-verifier" | "hypothesis" | "unsupported";
};

export type Investigation = {
  mode: "gemini" | "offline-heuristic";
  model?: string;
  note?: string;
  redactions: number;
  tokensApprox: number;
  tokensIn?: number; // real usage reported by the API
  tokensOut?: number;
  geminiCalls?: CallRecord[]; // one per request, failed ones included; absent on older results
  tokenUsage?: ReturnType<typeof sumTokens>;
  modelIdentity?: IdentitySummary;
  hypotheses: Hypothesis[];
  steps: { name: string; detail: string }[];
  latencyMs: number;
};

type RawHypothesis = {
  title: string;
  service: string;
  confidence: "low" | "medium" | "high";
  rationale: string;
  evidence: EvidenceRef[];
};

function finalize(raw: RawHypothesis[], items: TelemetryItem[]): Hypothesis[] {
  return raw.map((h) => {
    const evidence = verifyEvidence(h.evidence ?? [], items);
    const ok = evidence.length > 0 && evidence.every((e) => e.verified);
    const none = evidence.length === 0 || evidence.every((e) => !e.verified);
    return {
      title: h.title,
      service: h.service,
      confidence: ok ? h.confidence : "low",
      rationale: h.rationale,
      evidence,
      // "confirmed-by-verifier" means only that every citation exists; a human still confirms the diagnosis.
      status: ok ? "confirmed-by-verifier" : none ? "unsupported" : "hypothesis",
    };
  });
}

// Offline analyzer: transparent rules, no model. Used when no GEMINI_API_KEY is set.
function offline(items: TelemetryItem[]): RawHypothesis[] {
  const services = [...new Set(items.map((i) => i.service))];
  const score = (svc: string) => {
    const mine = items.filter((i) => i.service === svc);
    let s = 0;
    for (const i of mine) {
      if (i.kind === "log" && /ERROR|WARN|OOM|slow/i.test(i.text)) s += 1;
      if (i.kind === "span") s += Math.min((i.value ?? 0) / 1000, 3);
      if (i.kind === "metric" && /memory_percent|restart_count|cpu_percent/.test(i.text) && (i.value ?? 0) > 80) s += 3;
      if (i.kind === "metric" && /latency/.test(i.text)) s += Math.min((i.value ?? 0) / 1500, 2);
      if (i.kind === "event") s += 2;
    }
    return s;
  };
  // Callers of a slow service show symptoms too; prefer the service whose own latency is not explained by a downstream call.
  const ranked = services
    .map((svc) => ({ svc, score: score(svc) }))
    .filter((r) => r.svc !== "frontend")
    .sort((a, b) => b.score - a.score)
    .slice(0, 3);

  return ranked.map(({ svc }, idx) => {
    const mine = items.filter((i) => i.service === svc);
    const picks = mine
      .filter(
        (i) =>
          i.kind === "event" ||
          (i.kind === "log" && /ERROR|WARN|OOM|slow/i.test(i.text)) ||
          (i.kind === "span" && (i.value ?? 0) > 1000) ||
          (i.kind === "metric" && (i.value ?? 0) > 80),
      )
      .sort((x, y) => Number(y.kind === "event") - Number(x.kind === "event")) // recent changes first
      .slice(0, 4);
    return {
      title: idx === 0 ? `Fault most likely originates in ${svc}` : `${svc} is affected, possibly a downstream symptom`,
      service: svc,
      confidence: idx === 0 ? "medium" : "low",
      rationale:
        idx === 0
          ? "Highest combined signal from its own error/warn logs, slow spans, resource metrics and recent change events."
          : "Shows symptoms but fewer independent signals than the top-ranked service.",
      evidence: picks.map((p) => ({ id: p.id, service: p.service })),
    };
  });
}

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms));
}

export type GeminiReply = { text: string; tokensIn?: number; tokensOut?: number };

export async function callGemini(prompt: string, key: string, model: string, onCall?: OnCall): Promise<GeminiReply> {
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`;
  let lastStatus = 0;
  for (let attempt = 0; attempt < 4; attempt++) {
    const t0 = performance.now();
    const ms = () => Math.round(performance.now() - t0);
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-goog-api-key": key },
      body: JSON.stringify({
        contents: [{ role: "user", parts: [{ text: prompt }] }],
        generationConfig: { responseMimeType: "application/json", temperature: 0.1 },
      }),
    }).catch((e) => {
      onCall?.(fromRest(model, 0, ms()));
      throw e;
    });
    if (res.ok) {
      const data = await res.json().catch((e) => {
        onCall?.(fromRest(model, res.status, ms(), null, res.headers));
        throw e;
      });
      onCall?.(fromRest(model, res.status, ms(), data, res.headers));
      const text = data?.candidates?.[0]?.content?.parts?.[0]?.text;
      if (!text) throw new Error("empty model response");
      return { text, tokensIn: data?.usageMetadata?.promptTokenCount, tokensOut: data?.usageMetadata?.candidatesTokenCount };
    }
    lastStatus = res.status;
    onCall?.(fromRest(model, res.status, ms(), null, res.headers));
    if (res.status === 429 || res.status >= 500) {
      await sleep(600 * 2 ** attempt); // bounded exponential backoff
      continue;
    }
    break;
  }
  throw new Error(`Gemini request failed (HTTP ${lastStatus})`);
}

export type Step = { name: string; detail: string };

export async function investigate(incident: Incident, onStep?: (s: Step) => void, onCall?: OnCall): Promise<Investigation> {
  const started = Date.now();
  incident = engineInput(incident); // observations only, whatever the caller passes
  const clean = redactItems(incident.telemetry);
  const redactions = clean.filter((c, i) => c.text !== incident.telemetry[i].text).length;
  const steps: Step[] = [];
  const push = (s: Step) => {
    steps.push(s);
    onStep?.(s);
  };
  push({ name: "Alert intake", detail: `${incident.alerts.length} alerts grouped into one incident` });
  push({ name: "Bounded telemetry fetch", detail: `${clean.length} items in window ${incident.window}` });
  push({ name: "Redaction", detail: `${redactions} item(s) redacted before analysis` });

  const key = process.env.GEMINI_API_KEY;
  const model = process.env.GEMINI_MODEL || "gemini-3.5-flash-lite";
  const payload = JSON.stringify(clean.map(({ id, kind, service, ts, text, value }) => ({ id, kind, service, ts, text, value })));
  const tokensApprox = Math.round(payload.length / 4);

  const calls: CallRecord[] = [];
  const identity = () => (calls.length ? { geminiCalls: calls, tokenUsage: sumTokens(calls), modelIdentity: summarizeIdentity(calls) } : {});

  if (key) {
    const prompt = `You are an SRE assistant. Using ONLY the telemetry below, rank up to 3 likely root causes of the incident.
Alerts: ${JSON.stringify(incident.alerts)}
Telemetry (JSON array): ${payload}
Rules: cite evidence only by the "id" values above and include the service of each cited item. Do not invent ids. Say "low" confidence when evidence is thin.
Return JSON: an array of {"title": string, "service": string, "confidence": "low"|"medium"|"high", "rationale": string, "evidence": [{"id": string, "service": string}]}.`;
    push({ name: "Gemini request", detail: `sending ~${tokensApprox} tokens to ${model}` });
    try {
      const reply = await callGemini(prompt, key, model, (r) => {
        const rec = { ...r, purpose: "first-answer" };
        calls.push(rec);
        onCall?.(rec);
      });
      const text = reply.text;
      const parsed = JSON.parse(text) as RawHypothesis[];
      const raw = Array.isArray(parsed) ? parsed.slice(0, 3) : [];
      push({ name: "Gemini hypothesis", detail: `${model} returned ${raw.length} hypotheses` });
      const hypotheses = finalize(raw, clean);
      push({
        name: "Evidence audit",
        detail: `${hypotheses.filter((h) => h.status === "confirmed-by-verifier").length}/${hypotheses.length} hypotheses fully cited`,
      });
      return { mode: "gemini", model, redactions, tokensApprox, tokensIn: reply.tokensIn, tokensOut: reply.tokensOut, ...identity(), hypotheses, steps, latencyMs: Date.now() - started };
    } catch (e) {
      if (e instanceof ModelIdentityError) throw e; // a benchmark must stop here, not continue with offline rules
      const hypotheses = finalize(offline(clean), clean);
      push({ name: "Gemini hypothesis", detail: "model call failed; fell back to offline rules" });
      return {
        mode: "offline-heuristic",
        note: `Gemini unavailable: ${(e as Error).message}. Showing the offline rule-based analysis instead.`,
        ...identity(),
        redactions,
        tokensApprox,
        hypotheses,
        steps,
        latencyMs: Date.now() - started,
      };
    }
  }

  const hypotheses = finalize(offline(clean), clean);
  push({ name: "Offline analysis", detail: "rule-based scoring (no model; set GEMINI_API_KEY to use Gemini)" });
  push({
    name: "Evidence audit",
    detail: `${hypotheses.filter((h) => h.status === "confirmed-by-verifier").length}/${hypotheses.length} hypotheses fully cited`,
  });
  return {
    mode: "offline-heuristic",
    note: "No GEMINI_API_KEY set: this is a transparent rule-based analysis, not a model result.",
    redactions,
    tokensApprox,
    hypotheses,
    steps,
    latencyMs: Date.now() - started,
  };
}
