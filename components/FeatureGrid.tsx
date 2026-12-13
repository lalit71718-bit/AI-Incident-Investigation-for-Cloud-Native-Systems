const stroke = { fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };

function ArtBounded() {
  return (
    <svg viewBox="0 0 160 110" className="h-28 w-40" aria-hidden="true">
      <rect x="6" y="10" width="92" height="64" rx="6" {...stroke} />
      <path d="M14 30h40M14 42h60M14 54h28" {...stroke} />
      <path d="M104 22l30-10v30" {...stroke} />
      <circle cx="122" cy="68" r="22" {...stroke} />
      <path d="M110 68h24M122 56v24" {...stroke} />
      <path d="M76 90l20 6 24-6" {...stroke} />
    </svg>
  );
}
function ArtEvidence() {
  return (
    <svg viewBox="0 0 160 110" className="h-28 w-40" aria-hidden="true">
      <rect x="8" y="12" width="70" height="84" rx="6" {...stroke} />
      <path d="M18 30h50M18 44h34M18 58h50M18 72h22" {...stroke} />
      <path d="M92 70l12-26 14 18 14-34 14 28" {...stroke} />
      <circle cx="118" cy="62" r="4" fill="currentColor" />
      <path d="M86 90h66" {...stroke} strokeDasharray="4 6" />
    </svg>
  );
}
function ArtHuman() {
  return (
    <svg viewBox="0 0 160 110" className="h-28 w-40" aria-hidden="true">
      <circle cx="46" cy="32" r="14" {...stroke} />
      <path d="M18 92c0-18 12-30 28-30s28 12 28 30" {...stroke} />
      <rect x="94" y="22" width="56" height="64" rx="8" {...stroke} />
      <path d="M106 54l10 10 20-22" {...stroke} strokeWidth={3} />
      <path d="M78 52h12" {...stroke} />
    </svg>
  );
}
function ArtEval() {
  return (
    <svg viewBox="0 0 160 110" className="h-28 w-40" aria-hidden="true">
      <path d="M12 94h136M12 94V14" {...stroke} />
      <rect x="28" y="52" width="16" height="42" {...stroke} />
      <rect x="56" y="34" width="16" height="60" {...stroke} />
      <rect x="92" y="62" width="16" height="32" {...stroke} />
      <rect x="120" y="22" width="16" height="72" {...stroke} />
      <path d="M26 30l30-12 36 18 44-22" {...stroke} />
    </svg>
  );
}

const items = [
  {
    n: "01",
    title: "Bounded Gemini Investigation",
    body: "Gemini receives a bounded, redacted window of logs, metrics, traces and change events around the incident, each item with an id it must cite, instead of a raw log dump. An optional Google ADK agent with read-only log, metric, trace and change tools is also available.",
    art: <ArtBounded />,
  },
  {
    n: "02",
    title: "Verifiable Evidence & Uncertainty",
    body: "Hypotheses are separated from confirmed causes. Each claim cites the exact log line, metric window, trace span or event, with its confidence.",
    art: <ArtEvidence />,
  },
  {
    n: "03",
    title: "Human-in-the-Loop Control",
    body: "Engineers inspect the evidence, then confirm, correct or reject the diagnosis, and explicitly approve or block any dry-run remediation step.",
    art: <ArtHuman />,
  },
  {
    n: "04",
    title: "Repeatable Fault Evaluation",
    body: "Reproducible faults are injected into the OpenTelemetry Demo and scored against a raw-log AI prompt and a rule-based baseline, misses included. Accuracy is not yet established.",
    art: <ArtEval />,
  },
];

export function FeatureGrid() {
  return (
    <div className="mt-14 grid gap-5 md:grid-cols-2">
      {items.map((it, idx) => (
        <article
          key={it.n}
          className={`group relative flex min-h-[300px] flex-col justify-between overflow-hidden rounded-[24px] p-7 ${idx % 3 === 0 ? "bg-[#e048c4] text-[#050505]" : "bg-[#050505] text-[#ece8dc]"} transition duration-300 hover:-translate-y-2 hover:shadow-[0_30px_60px_-28px_rgba(5,5,5,0.6)] md:p-9`}
        >
          <div className="flex items-start justify-between gap-4">
            <span className="font-mono-ui text-xs font-bold tracking-[0.2em]">{it.n}</span>
            <div className="transition duration-300 group-hover:rotate-[-4deg] group-hover:scale-105">{it.art}</div>
          </div>
          <div>
            <h3 className="font-display text-[clamp(1.4rem,2.2vw,2rem)] leading-tight">{it.title}</h3>
            <p className="mt-3 max-w-md text-[15px] leading-relaxed opacity-80">{it.body}</p>
          </div>
        </article>
      ))}
    </div>
  );
}
