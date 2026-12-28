"use client";

import { useState } from "react";
import Link from "next/link";
import dynamic from "next/dynamic";

const Sentinel3D = dynamic(() => import("./Sentinel3D").then((m) => m.Sentinel3D), {
  ssr: false,
  loading: () => <div className="h-full w-full" />,
});

const steps = [
  {
    name: "Alert Intake",
    detail: "An alert or incident is submitted. A group of alerts from the webhook becomes one incident, with repeats counted per service.",
    out: "incident: checkout latency (3 alerts grouped)",
  },
  {
    name: "Bounded Telemetry Fetch",
    detail: "Only the logs, metrics, traces and recent changes around the incident window are collected, filtered and redacted.",
    out: "window: 10 min, 4 services, secrets redacted",
  },
  {
    name: "Gemini Hypothesis",
    detail: "Gemini reads the redacted window in one structured prompt and ranks the likely causes, each with a confidence level and alternatives.",
    out: "top 3 hypotheses, each with cited evidence",
  },
  {
    name: "Evidence Audit",
    detail: "Plain code verifies that every cited log, metric and span exists and matches. Unsupported claims are flagged.",
    out: "claims verified / flagged",
  },
  {
    name: "Human Approval",
    detail: "The engineer confirms, corrects or rejects the diagnosis. Any proposed change stays a dry run until explicitly approved.",
    out: "decision recorded in the audit log",
  },
];

export function PipelineSection() {
  const [active, setActive] = useState(0);
  const [sentinel, setSentinel] = useState(false); // the 3D figure loads only when somebody asks for it
  const s = steps[active];

  return (
    <section id="safety" data-nav-theme="light" className="surface-cream scroll-mt-16 px-5 py-20 md:px-10 md:py-28">
      <div className="mx-auto grid max-w-[1340px] items-start gap-12 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <div>
          <h2 className="font-display max-w-2xl text-balance text-[clamp(1.9rem,3.6vw,3.1rem)] leading-[1.06]">Five steps, and the last one belongs to a person</h2>
          <ul className="mt-8 border-t border-[rgba(5,5,5,0.16)]">
            {steps.map((st, i) => (
              <li key={st.name}>
                <button
                  type="button"
                  onClick={() => setActive(i)}
                  aria-pressed={active === i}
                  className={`flex w-full items-center gap-4 border-b border-[rgba(5,5,5,0.16)] px-1 py-3.5 text-left transition-colors ${active === i ? "text-[#050505]" : "text-[rgba(5,5,5,0.68)] hover:text-[#050505]"}`}
                >
                  <span
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-sm font-bold ${active === i ? "bg-[#050505] text-[#fbfaf6]" : "border border-[rgba(5,5,5,0.3)]"}`}
                  >
                    {i < active ? "✓" : i + 1}
                  </span>
                  <span className={`font-display ${active === i ? "text-xl" : "text-lg font-medium"}`}>{st.name}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>

        <div className="lg:pt-2">
          <div className="panel p-6" aria-live="polite">
            <p className="text-[15px] leading-relaxed text-black/75">{s.detail}</p>
            <p className="font-mono-ui mt-4 border-t border-[rgba(5,5,5,0.12)] pt-3 text-[13px]">{s.out}</p>
            <p className="mt-2 text-[13px] text-black/65">Illustrative preview of the flow, not live data.</p>
          </div>

          <div className="mt-8 flex flex-wrap gap-4">
            <button
              type="button"
              onClick={() => setActive((a) => (a + 1) % steps.length)}
              className="btn-secondary text-sm"
            >
              Next step
            </button>
            <Link
              href="/dashboard"
              className="btn-primary text-sm"
            >
              Launch Workbench
            </Link>
          </div>

          {!sentinel ? (
            <button type="button" onClick={() => setSentinel(true)} className="btn-quiet mt-4 px-0 text-sm">Show the Sentinel, the 3D figure of AEGIS</button>
          ) : (
            <div className="panel relative mt-6 aspect-[4/3] w-full overflow-hidden">
              <Sentinel3D className="absolute inset-0" />
              <button type="button" onClick={() => setSentinel(false)} className="btn-secondary absolute bottom-4 left-4 px-3.5 py-2 text-sm">Hide the Sentinel</button>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
