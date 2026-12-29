// The still picture beside the sign-in: the example shop, and what was known about each service when the cause was named.

export type ServiceId = "api-gateway" | "order-service" | "payment-service" | "inventory-service" | "db:postgresql";
export type Role = "quiet" | "symptom" | "failing" | "direct" | "cause" | "clear" | "missing" | "mended";

export const SERVICES: ServiceId[] = ["api-gateway", "order-service", "payment-service", "inventory-service", "db:postgresql"];

export const ROLE_WORD: Record<Role, string> = {
  quiet: "Not examined yet", symptom: "Customers see the failure here", failing: "Reports errors", direct: "Direct impact", cause: "Suspected cause", clear: "No fault observed", missing: "Sends no telemetry", mended: "Healthy again",
};
