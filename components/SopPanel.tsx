import { Card, Pill, type Tone } from "./workbench/ui";

export type SopStep = { id: string; title: string; status: "found" | "clear" | "no-data" | "warning"; finding: string; evidence: string[] };
export type Check = { verdict: "fits" | "victim" | "no-signs" | "unclear"; reason: string };

export const CHECK_LABEL: Record<Check["verdict"], string> = {
  fits: "Fits as a cause",
  victim: "Likely a victim",
  "no-signs": "No sign of trouble",
  unclear: "Cause or victim: unclear",
};

const STATUS: Record<SopStep["status"], { label: string; tone: Tone }> = { found: { label: "Found something", tone: "warn" }, clear: { label: "Nothing unusual", tone: "good" }, "no-data": { label: "No data", tone: "quiet" }, warning: { label: "Needs your attention", tone: "bad" } };

export function SopPanel({ steps, reconsidered }: { steps: SopStep[]; reconsidered?: string | null }) {
  return (
    <Card title={`Standard checks: the same ${steps.length} steps for every incident`} note="Plain code runs these checks, not the model. Steps 1 to 6 run first and their findings go to the model; step 7 tests its answers. “Fits as a cause” is not proof: you still confirm the diagnosis.">
      {reconsidered && <p className="mb-4 rounded-lg bg-ui-well px-4 py-3 text-[15px]"><b>Second look.</b> {reconsidered}</p>}
      <ol className="text-[15px] leading-relaxed">
        {steps.map((s, i) => (
          <li key={s.id} className="grid gap-x-6 gap-y-1 border-t border-ui-line py-3 md:grid-cols-[13rem_minmax(0,1fr)_auto]">
            <span className="font-semibold">{i + 1}. {s.title}</span>
            <span className="min-w-0 break-words">{s.finding}{s.evidence.length > 0 && <span className="font-mono-ui ml-1 text-xs text-ui-ink2">[{s.evidence.join(", ")}]</span>}</span>
            <span><Pill tone={STATUS[s.status].tone}>{s.id === "verdict" && s.status === "found" ? "Passed" : STATUS[s.status].label}</Pill></span>
          </li>
        ))}
      </ol>
    </Card>
  );
}
