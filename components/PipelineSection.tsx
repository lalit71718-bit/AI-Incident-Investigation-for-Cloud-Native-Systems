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
  const s = steps[active];

  return (
    <section id="safety" data-nav-theme="light" className="surface-alabaster px-5 py-24 md:px-10 md:py-32">
      <div className="mx-auto grid max-w-[1300px] items-center gap-12 lg:grid-cols-2">
        <div>
          <p className="font-mono-ui mb-6 text-[11px] tracking-[0.3em] text-[#050505]/60">04 / PIPELINE</p>
          <h2 className="font-display text-[clamp(2.2rem,5vw,4.4rem)] leading-[0.98]">Human-Governed AI Triage</h2>
          <ul className="mt-8 space-y-3">
            {steps.map((st, i) => (
              <li key={st.name}>
                <button
                  type="button"
                  onClick={() => setActive(i)}
                  aria-pressed={active === i}
                  className={`flex w-full items-center gap-4 rounded-2xl border px-4 py-3 text-left transition ${
                    active === i
                      ? "border-[#050505] bg-[#050505] text-[#ece8dc] active-glow"
                      : "border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] hover:border-[#e048c4]"
                  }`}
                >
                  <span
                    className={`font-mono-ui flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                      active === i ? "bg-[#e048c4] text-[#050505]" : "bg-[#e048c4]/40 text-[#050505]"
                    }`}
                  >
                    {i < active ? "✓" : i + 1}
                  </span>
                  <span className="font-semibold">{st.name}</span>
                </button>
              </li>
            ))}
          </ul>

          <div className="mt-6 rounded-2xl border border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] p-5" aria-live="polite">
            <p className="text-[15px] leading-relaxed text-black/75">{s.detail}</p>
            <p className="font-mono-ui mt-3 rounded-lg bg-[#0a0a0c] px-3 py-2 text-[12px] text-[#ece8dc]"><span className="text-[#e048c4]">→</span> {s.out}</p>
            <p className="mt-2 text-[11px] text-black/45">Illustrative preview of the flow, not live data.</p>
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
              Launch Workbench ↗
            </Link>
          </div>
        </div>

        <div className="relative mx-auto aspect-[4/5] w-full max-w-[520px] overflow-hidden rounded-[36px]">
          <div className="absolute inset-0 rounded-[36px] bg-gradient-to-b from-[#f7f5ee] to-[#ece8dc]" />
          <Sentinel3D className="absolute inset-0" />
          <span className="font-mono-ui absolute bottom-5 left-5 rounded-full bg-[#050505] px-3 py-1.5 text-[10px] tracking-[0.2em] text-[#e048c4]">
            SENTINEL · READ-ONLY BY DEFAULT
          </span>
        </div>
      </div>
    </section>
  );
}
