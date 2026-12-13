export type TelemetryKind = "log" | "metric" | "span" | "event";

export type TelemetryItem = {
  id: string;
  kind: TelemetryKind;
  service: string;
  ts: string; // HH:MM:SS within the incident window
  text: string;
  value?: number; // ms for spans, number for metrics
};

export type Incident = {
  id: string;
  title: string;
  window: string;
  alerts: string[];
  telemetry: TelemetryItem[];
  note: string;
};

// Synthetic fixture modelled on the Online Boutique checkout path. It is NOT output from a real cluster;
// the dashboard labels it as a fixture. Replace with collector output when the fault harness is running.
export const incidents: Incident[] = [
  {
    id: "inc-checkout-latency",
    title: "Checkout latency spike",
    window: "10:02 - 10:07 (5 min)",
    alerts: ["checkoutservice p95 latency > 2s", "frontend 5xx rate > 4%", "checkoutservice error budget burn"],
    note: "Injected fault (hidden from the analyzer): added network delay on paymentservice.",
    telemetry: [
      { id: "m1", kind: "metric", service: "checkoutservice", ts: "10:03:00", text: "p95_latency_ms", value: 3120 },
      { id: "m2", kind: "metric", service: "paymentservice", ts: "10:03:00", text: "p95_latency_ms", value: 2890 },
      { id: "m3", kind: "metric", service: "cartservice", ts: "10:03:00", text: "p95_latency_ms", value: 41 },
      { id: "m4", kind: "metric", service: "paymentservice", ts: "10:03:00", text: "cpu_percent", value: 22 },
      { id: "l1", kind: "log", service: "checkoutservice", ts: "10:02:14", text: "ERROR upstream timeout after 3000ms calling paymentservice/Charge" },
      { id: "l2", kind: "log", service: "paymentservice", ts: "10:02:15", text: "WARN charge slow: gateway round trip 2840ms (threshold 500ms)" },
      { id: "l3", kind: "log", service: "paymentservice", ts: "10:02:19", text: "WARN charge slow: gateway round trip 2912ms (threshold 500ms)" },
      { id: "l4", kind: "log", service: "frontend", ts: "10:02:22", text: "ERROR 504 on POST /cart/checkout" },
      { id: "l5", kind: "log", service: "cartservice", ts: "10:02:25", text: "INFO GetCart ok 38ms" },
      { id: "l6", kind: "log", service: "paymentservice", ts: "10:02:31", text: "DEBUG calling gateway with Authorization: Bearer sk_live_9f8a7b6c5d4e3f2a1b0c user=jane.doe@example.com" },
      { id: "s1", kind: "span", service: "checkoutservice", ts: "10:02:14", text: "checkout.PlaceOrder", value: 3105 },
      { id: "s2", kind: "span", service: "paymentservice", ts: "10:02:14", text: "payment.Charge", value: 2840 },
      { id: "s3", kind: "span", service: "cartservice", ts: "10:02:14", text: "cart.GetCart", value: 38 },
      { id: "s4", kind: "span", service: "emailservice", ts: "10:02:17", text: "email.SendConfirmation", value: 120 },
      { id: "e1", kind: "event", service: "paymentservice", ts: "09:58:40", text: "Deployment config changed: PAYMENT_GATEWAY_TIMEOUT_MS 500 -> 3000" },
    ],
  },
  {
    id: "inc-cart-oom",
    title: "Cart service restarts",
    window: "14:20 - 14:25 (5 min)",
    alerts: ["cartservice restarts > 3 in 5m", "frontend cart errors"],
    note: "Injected fault (hidden from the analyzer): memory limit lowered on cartservice.",
    telemetry: [
      { id: "m1", kind: "metric", service: "cartservice", ts: "14:21:00", text: "memory_percent", value: 99 },
      { id: "m2", kind: "metric", service: "cartservice", ts: "14:21:00", text: "restart_count", value: 5 },
      { id: "m3", kind: "metric", service: "checkoutservice", ts: "14:21:00", text: "p95_latency_ms", value: 210 },
      { id: "l1", kind: "log", service: "cartservice", ts: "14:20:41", text: "ERROR out of memory: container exceeded limit 128Mi, exit code 137" },
      { id: "l2", kind: "log", service: "cartservice", ts: "14:21:20", text: "WARN restarting after OOMKilled" },
      { id: "l3", kind: "log", service: "frontend", ts: "14:21:25", text: "ERROR cart unavailable, retrying" },
      { id: "s1", kind: "span", service: "frontend", ts: "14:21:24", text: "frontend.ViewCart", value: 1800 },
      { id: "s2", kind: "span", service: "cartservice", ts: "14:21:24", text: "cart.GetCart", value: 40 },
      { id: "e1", kind: "event", service: "cartservice", ts: "14:19:55", text: "Deployment resource limit changed: memory 512Mi -> 128Mi" },
    ],
  },
];

// ---- Redaction: runs before any model call ----
// Same patterns as backend/app/core.py.
const rules: [RegExp, string][] = [
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----(?:[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----)?/g, "[REDACTED_PRIVATE_KEY]"],
  [/\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}/g, "[REDACTED_JWT]"],
  [/Bearer\s+[A-Za-z0-9._\-]+/g, "Bearer [REDACTED]"],
  // credentials inside a connection string; must run before the email rule, which would otherwise eat "password@host"
  [/\b([a-z][a-z0-9+.-]*:\/\/)[^\s/:@]+:[^\s/@]+@/gi, "$1[REDACTED]@"],
  [/\b(?:AKIA|ASIA)[0-9A-Z]{16}\b/g, "[REDACTED_KEY]"],
  [/\bAIza[0-9A-Za-z_-]{30,}/g, "[REDACTED_KEY]"],
  [/\bgh[pousr]_[A-Za-z0-9]{20,}/g, "[REDACTED_KEY]"],
  [/(?<![A-Za-z])((?:password|passwd|pwd|secret|token|api[_-]?key)["']?\s*[=:]\s*["']?)(?!\[REDACTED)[^\s"',;&]{4,}/gi, "$1[REDACTED]"],
  [/\b(sk|pk|api|key)_[A-Za-z0-9_]{8,}/gi, "[REDACTED_KEY]"],
  [/[\w.+-]+@[\w-]+\.[\w.-]+/g, "[REDACTED_EMAIL]"],
];

export function redact(text: string): string {
  return rules.reduce((t, [re, rep]) => t.replace(re, rep), text);
}

export function redactItems(items: TelemetryItem[]): TelemetryItem[] {
  return items.map((i) => ({ ...i, text: redact(i.text) }));
}

// ---- Citation verifier: plain code, not the model ----
export type EvidenceRef = { id: string; service?: string };
export type VerifiedEvidence = EvidenceRef & { verified: boolean; reason?: string; item?: TelemetryItem };

export function verifyEvidence(refs: EvidenceRef[], items: TelemetryItem[]): VerifiedEvidence[] {
  const byId = new Map(items.map((i) => [i.id, i]));
  return refs.map((r) => {
    const item = byId.get(r.id);
    if (!item) return { ...r, verified: false, reason: "cited item does not exist in collected telemetry" };
    if (r.service && r.service !== item.service)
      return { ...r, verified: false, reason: `cited service ${r.service} does not match ${item.service}`, item };
    return { ...r, service: item.service, verified: true, item };
  });
}
