export type SopStep = { id: string; title: string; status: "found" | "clear" | "no-data" | "warning"; finding: string; evidence: string[] };
export type Check = { verdict: "fits" | "victim" | "no-signs" | "unclear"; reason: string };

export const CHECK_LABEL: Record<Check["verdict"], string> = {
  fits: "FITS AS A CAUSE",
  victim: "LIKELY A VICTIM",
  "no-signs": "NO SIGN OF TROUBLE",
  unclear: "CAUSE OR VICTIM: UNCLEAR",
};

const STATUS: Record<SopStep["status"], { label: string; className: string }> = {
  found: { label: "Found something", className: "bg-[#050505] text-[#ece8dc]" },
  clear: { label: "Nothing unusual", className: "border border-[#b9b4a6] bg-[#fffdf6]" },
  "no-data": { label: "No data", className: "border border-dashed border-[#77736a]" },
  warning: { label: "Needs your attention", className: "bg-[#e048c4] text-[#050505]" },
};

export function SopPanel({ steps, reconsidered }: { steps: SopStep[]; reconsidered?: string | null }) {
  return (
    <details open className="mt-5 rounded-2xl border border-[rgba(5,5,5,0.09)] p-4">
      <summary className="cursor-pointer text-sm font-bold">Standard checks: the same {steps.length} steps for every incident</summary>
      {reconsidered && <p className="mt-3 rounded-xl bg-[rgba(224,72,196,0.14)] px-3 py-2 text-sm"><b>Second look.</b> {reconsidered}</p>}
      <ol className="mt-3 divide-y divide-[rgba(5,5,5,0.09)] text-sm">
        {steps.map((s, i) => (
          <li key={s.id} className="grid gap-x-4 gap-y-1 py-2.5 md:grid-cols-[13rem_1fr_auto]">
            <span className="font-semibold">{i + 1}. {s.title}</span>
            <span className="min-w-0 break-words">
              {s.finding}
              {s.evidence.length > 0 && <span className="font-mono-ui ml-1 text-xs text-[rgba(5,5,5,0.68)]">[{s.evidence.join(", ")}]</span>}
            </span>
            <span className={`h-fit w-fit rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${STATUS[s.status].className}`}>{s.id === "verdict" && s.status === "found" ? "Passed" : STATUS[s.status].label}</span>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Plain code runs these checks, not the model. Steps 1 to 6 run first and their findings go to the model; step 7 tests its answers. &ldquo;Fits as a cause&rdquo; is not proof: you still confirm the diagnosis.</p>
    </details>
  );
}
