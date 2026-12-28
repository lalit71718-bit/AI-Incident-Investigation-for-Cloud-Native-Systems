export type SopStep = { id: string; title: string; status: "found" | "clear" | "no-data" | "warning"; finding: string; evidence: string[] };
export type Check = { verdict: "fits" | "victim" | "no-signs" | "unclear"; reason: string };

export const CHECK_LABEL: Record<Check["verdict"], string> = {
  fits: "Fits as a cause",
  victim: "Likely a victim",
  "no-signs": "No sign of trouble",
  unclear: "Cause or victim: unclear",
};

const STATUS: Record<SopStep["status"], { label: string; className: string }> = {
  found: { label: "Found something", className: "bg-[#111827] text-white" },
  clear: { label: "Nothing unusual", className: "border border-[#b6bcc7] bg-white" },
  "no-data": { label: "No data", className: "border border-dashed border-[#6b7280]" },
  warning: { label: "Needs your attention", className: "bg-[#a3197f] text-white" },
};

export function SopPanel({ steps, reconsidered }: { steps: SopStep[]; reconsidered?: string | null }) {
  return (
    <details open className="mt-5 rounded-lg border border-[rgba(17,24,39,0.09)] p-4">
      <summary className="cursor-pointer text-sm font-bold">Standard checks: the same {steps.length} steps for every incident</summary>
      {reconsidered && <p className="mt-3 rounded-lg bg-[rgba(163,25,127,0.07)] px-3 py-2 text-sm"><b>Second look.</b> {reconsidered}</p>}
      <ol className="mt-3 divide-y divide-[rgba(17,24,39,0.09)] text-sm">
        {steps.map((s, i) => (
          <li key={s.id} className="grid gap-x-4 gap-y-1 py-2.5 md:grid-cols-[13rem_1fr_auto]">
            <span className="font-semibold">{i + 1}. {s.title}</span>
            <span className="min-w-0 break-words">
              {s.finding}
              {s.evidence.length > 0 && <span className="font-mono-ui ml-1 text-xs text-[rgba(17,24,39,0.68)]">[{s.evidence.join(", ")}]</span>}
            </span>
            <span className={`h-fit w-fit rounded-md px-2.5 py-0.5 text-[11px] font-semibold ${STATUS[s.status].className}`}>{s.id === "verdict" && s.status === "found" ? "Passed" : STATUS[s.status].label}</span>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-xs text-[rgba(17,24,39,0.68)]">Fixed rules do these checks, not the AI. The AI gets the results of steps 1 to 6; step 7 tests its answers. &ldquo;Fits as a cause&rdquo; is not proof: a person still decides.</p>
    </details>
  );
}
