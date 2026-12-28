import type { Scope, Severity } from "@/lib/workbenchView";

export type Incident = { id: string; title: string; window: string; alerts: string[]; source: "fixture" | "collected" | "submitted"; severity?: Severity | null; createdAt?: string; scope?: Scope; ack?: { by: string; at: string } | null };
