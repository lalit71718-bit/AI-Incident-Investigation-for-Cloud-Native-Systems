import { type Incident, redactItems } from "./telemetry";
import { callGemini } from "./investigate";
import { type CallRecord, type OnCall, sumTokens } from "./modelIdentity";
import { engineInput } from "./isolation";

export type BaselineResult = {
  services: string[];
  tokensIn?: number;
  tokensOut?: number;
  latencyMs: number;
  geminiCalls: CallRecord[];
  tokenUsage: ReturnType<typeof sumTokens>;
};

// Named baseline: ONE prompt containing the raw telemetry as plain text. No structured evidence ids,
// no tool calls, no citation verifier. Telemetry is still redacted so secrets never reach the model.
export async function baselineRaw(incident: Incident, key: string, model: string, onCall?: OnCall): Promise<BaselineResult> {
  const started = Date.now();
  incident = engineInput(incident); // observations only, whatever the caller passes
  const lines = redactItems(incident.telemetry)
    .map((t) => `${t.ts} [${t.kind}] ${t.service}: ${t.text}${t.value !== undefined ? ` = ${t.value}` : ""}`)
    .join("\n");
  const prompt = `Here are the alerts and raw telemetry for an incident in a microservice system.
Alerts: ${incident.alerts.join("; ")}
Telemetry:
${lines}

Which service is the root cause? Return JSON: an array of up to 3 service names, most likely first.`;
  const calls: CallRecord[] = [];
  const reply = await callGemini(prompt, key, model, (r) => {
    const rec = { ...r, purpose: "raw-baseline" };
    calls.push(rec);
    onCall?.(rec);
  });
  const parsed = JSON.parse(reply.text);
  const services = (Array.isArray(parsed) ? parsed : []).filter((x): x is string => typeof x === "string").slice(0, 3);
  return { services, tokensIn: reply.tokensIn, tokensOut: reply.tokensOut, latencyMs: Date.now() - started, geminiCalls: calls, tokenUsage: sumTokens(calls) };
}
