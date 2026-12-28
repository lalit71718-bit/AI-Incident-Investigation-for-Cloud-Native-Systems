// The example on the landing page: one real run of our own test shop on 28 December 2026 (docs/DEMO_SCRIPT.md, "The first live run").
// The shop and its customers are synthetic. Every number and every log text below was measured in that run; nothing here is live.

export type ServiceId = "api-gateway" | "order-service" | "payment-service" | "inventory-service" | "db:postgresql";
export type Role = "quiet" | "symptom" | "failing" | "direct" | "cause" | "clear" | "missing" | "mended";
export type Proof = { kind: "Alert" | "Requests" | "Log line" | "Release" | "Traces" | "Decision" | "Recovery check"; text: string };

export const SERVICES: ServiceId[] = ["api-gateway", "order-service", "payment-service", "inventory-service", "db:postgresql"];

export const ROLE_WORD: Record<Role, string> = {
  quiet: "Not examined yet", symptom: "Customers see the failure here", failing: "Reports errors", direct: "Direct impact", cause: "Suspected cause", clear: "No fault observed", missing: "Sends no telemetry", mended: "Healthy again",
};

export const WHY = "Why payment? Every one of the 131 failed requests goes wrong there first, and the error stands in its own log. The gateway and the order service only repeat an error that they received.";

export const ABOUT: Record<ServiceId, { job: string; before: string; after: string; proof: Proof[] }> = {
  "api-gateway": {
    job: "The front door of the shop. Every order comes in here.",
    before: "Orders fail here, but that does not mean that the fault is here.",
    after: "It fails only because order-service answers with an error. This is what customers see.",
    proof: [{ kind: "Requests", text: "131 of 322 requests failed (before: 0%)" }, { kind: "Log line", text: "130 × \"order-service answered 502\"" }],
  },
  "order-service": {
    job: "Takes the order, reserves the item and asks for the payment.",
    before: "Not examined yet.",
    after: "It is hit directly: it calls payment-service and gets an error back.",
    proof: [{ kind: "Requests", text: "131 of 322 requests failed (before: 0%)" }, { kind: "Log line", text: "130 × \"payment-service answered 500\"" }],
  },
  "payment-service": {
    job: "Charges the customer: card, UPI or cash.",
    before: "Not examined yet.",
    after: "The failure starts here. The services it is called by fail only afterwards.",
    proof: [{ kind: "Traces", text: "100% of 131 failed requests start to fail here" }, { kind: "Log line", text: "131 × \"payment failed for method upi: IndexError: list index out of range\"" }],
  },
  "inventory-service": {
    job: "Reserves the item in the stock.",
    before: "Not examined yet.",
    after: "It was called for the same orders and answered them. AEGIS found nothing unusual in its data.",
    proof: [],
  },
  "db:postgresql": {
    job: "Holds the stock.",
    before: "Not examined yet.",
    after: "It sends no telemetry of its own. AEGIS only knows it from the calls of inventory-service. No data is not the same as healthy.",
    proof: [],
  },
};

export type Step = { name: string; title: string; text: string; changed: string; proof: Proof[]; focus: ServiceId | null; roles: Record<ServiceId, Role> };

const quiet: Record<ServiceId, Role> = { "api-gateway": "symptom", "order-service": "quiet", "payment-service": "quiet", "inventory-service": "quiet", "db:postgresql": "quiet" };
const known: Record<ServiceId, Role> = { "api-gateway": "symptom", "order-service": "direct", "payment-service": "cause", "inventory-service": "clear", "db:postgresql": "missing" };
export const START = quiet;

export const STEPS: Step[] = [
  {
    name: "Alert intake", title: "The alert knows only that orders fail", focus: "api-gateway", roles: quiet,
    text: "More than 5% of the orders failed for 30 seconds, so the alert rule of the shop called AEGIS. An incident opened by itself.",
    changed: "The front door of the shop is marked. The other services are still a question.",
    proof: [{ kind: "Alert", text: "32% of the orders of the last minute failed" }],
  },
  {
    name: "Telemetry", title: "Follow one order through the shop", focus: null, roles: { ...known, "order-service": "failing", "payment-service": "failing" },
    text: "AEGIS reads the logs, metrics and traces of the incident and of the normal time before it. The order goes from the gateway to the order service, and on to the payment.",
    changed: "The order travels to the payment. The failure comes back the other way.",
    proof: [{ kind: "Requests", text: "131 of 322 requests failed at the gateway (before: 0%)" }, { kind: "Requests", text: "131 of 322 requests failed at the order service (before: 0%)" }],
  },
  {
    name: "Proposed cause", title: "It starts in payment-service", focus: "payment-service", roles: known,
    text: "Three services report errors. Only one of them fails without being told to. The other two pass the error on.",
    changed: "The payment service is marked as the suspected cause. Confidence is medium, because the incident is still going on.",
    proof: [{ kind: "Traces", text: "100% of 131 failed requests start to fail here" }, { kind: "Log line", text: "payment failed for method upi: IndexError: list index out of range" }],
  },
  {
    name: "Evidence review", title: "One line of code went live just before", focus: "payment-service", roles: known,
    text: "The new version prints the name of the bank on the receipt. A UPI payment has no bank, so the program stops. Every item can be opened, and a checksum shows that nobody changed it.",
    changed: "The release beside the failure is shown. That both happened together is a strong hint, not a proof.",
    proof: [{ kind: "Release", text: "payment-service 1.1.0: Print the bank name on the receipt" }, { kind: "Log line", text: "+ bank = method.split(\":\")[1].upper()" }],
  },
  {
    name: "Human decision", title: "A person decides, not the program", focus: "payment-service", roles: known,
    text: "The developer can ask to take the new version back. Only a person with the right role can approve it. Then a dry run checks every condition, and the change goes back through Git and the pipeline.",
    changed: "Nothing on this page sends or changes anything. In the platform, this is where AEGIS stops and waits.",
    proof: [{ kind: "Decision", text: "Take the new version back: payment-service. Risk medium, approved by the owner" }],
  },
  {
    name: "Recovery", title: "New orders prove the repair", focus: "payment-service",
    roles: { "api-gateway": "mended", "order-service": "mended", "payment-service": "mended", "inventory-service": "clear", "db:postgresql": "missing" },
    text: "\"Deployed\" is not \"repaired\". AEGIS compared five minutes of new orders with the time before the change, and only then said: recovered.",
    changed: "The cracks are closed, but they stay visible. So does every step in the audit log.",
    proof: [{ kind: "Recovery check", text: "141 of 346 payments failed before the change, 0 of 559 after it" }],
  },
];
