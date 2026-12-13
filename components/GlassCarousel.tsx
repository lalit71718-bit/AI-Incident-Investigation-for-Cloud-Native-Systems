"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { EvalTable } from "./EvalTable";
import type { EvalResults } from "@/lib/results";

type Card = {
  id: string;
  tag: string;
  title: string;
  teaser: string;
  detail: React.ReactNode;
};

const mono = "font-mono-ui";

const makeCards = (results: EvalResults | null): Card[] => [
  {
    id: "scenarios",
    tag: "01 / SCENARIO SET",
    title: "12 Faults, 4 Types",
    teaser: "OpenTelemetry Demo fault-injection matrix with a known cause for every run.",
    detail: (
      <div className="space-y-4">
        <p>
          Each scenario injects one known fault into a team-owned test deployment, so the correct answer is known before
          the investigation starts. The catalogue has 12 faults across the four types.
        </p>
        <div className="overflow-hidden rounded-2xl border border-black/10">
          <table className="w-full text-left text-sm">
            <thead className="bg-black/5 text-xs uppercase tracking-wider">
              <tr>
                <th className="p-3">Fault type</th>
                <th className="p-3">Example</th>
                <th className="p-3">Evidence expected</th>
              </tr>
            </thead>
            <tbody className="[&_td]:p-3 [&_tr]:border-t [&_tr]:border-black/10">
              <tr><td>Resource exhaustion</td><td>CPU saturation, memory leak, GC pressure</td><td>Metric window, slow spans</td></tr>
              <tr><td>Dependency failure</td><td>Payment, cart or catalog errors</td><td>Error logs, error spans</td></tr>
              <tr><td>Network</td><td>Unreachable or slow service</td><td>Timeout logs, slow span, p95 latency</td></tr>
              <tr><td>Load and queues</td><td>Traffic flood, queue backlog, cache failure</td><td>Rate metrics, consumer lag</td></tr>
            </tbody>
          </table>
        </div>
        <p className="text-xs text-black/55">Not every catalogued fault can be run or observed on a laptop. Every scored run is reported, including misses.</p>
      </div>
    ),
  },
  {
    id: "metrics",
    tag: "02 / PROTOTYPE VS BASELINE",
    title: "Measured, Not Claimed",
    teaser: "Top-1 / Top-3 accuracy, time to diagnosis, tokens and cost per incident.",
    detail: (
      <div className="space-y-4">
        <p>
          The evaluation script runs the prototype and a named baseline, a single raw-log Gemini prompt, on the same faults
          and the same telemetry. Values stay empty until the script has produced them.
        </p>
        <EvalTable results={results} />
        <p className="text-xs text-black/55">This page shows only measured results; anything not yet measured stays pending.</p>
      </div>
    ),
  },
  {
    id: "citation",
    tag: "03 / EVIDENCE INSPECTOR",
    title: "Every Claim Has a Source",
    teaser: "Structured output that links a diagnosis to a log line, metric window and trace span.",
    detail: (
      <div className="space-y-4">
        <p>
          Illustrative output shape. A separate verifier (plain code, not the model) checks that each cited item exists in
          the collected telemetry and belongs to the claimed service.
        </p>
        <pre className={`${mono} overflow-x-auto rounded-2xl bg-[#0a0a0c] p-4 text-[12px] leading-relaxed text-[#ece8dc]`}>{`{
  "hypothesis": "checkoutservice latency from a slow downstream call",
  "status": "hypothesis",          // not "confirmed"
  "confidence": "medium",
  "evidence": [
    { "type": "trace",  "ref": "<trace_id>/<span_id>", "verified": true },
    { "type": "metric", "ref": "p95_latency[10:02-10:07]", "verified": true },
    { "type": "log",    "ref": "checkoutservice#line", "verified": true }
  ],
  "alternatives": ["config change", "resource exhaustion"]
}`}</pre>
        <p className="text-xs text-black/55">Sample for illustration only. It is not output from a real run.</p>
      </div>
    ),
  },
  {
    id: "approval",
    tag: "04 / APPROVAL GATE",
    title: "Humans Decide",
    teaser: "Dry-run first, explicit approve or block, and an audit trail for every decision.",
    detail: (
      <div className="space-y-4">
        <p>The system proposes; the engineer disposes. Any change needs an explicit approval, and every action is logged.</p>
        <ol className="space-y-3">
          {[
            ["Diagnosis proposed", "Engineer can confirm, correct or reject."],
            ["Remediation drafted", "Shown as a dry run: a preview that changes nothing."],
            ["Safety check", "Unsafe or out-of-scope steps are blocked automatically."],
            ["Approve or block", "Only an approved step may run, on a team-owned test system."],
            ["Recovery check", "Metrics are re-read to see whether the fault actually cleared."],
          ].map(([t, d], i) => (
            <li key={t} className="flex gap-3">
              <span className="font-mono-ui flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#e048c4] text-xs font-bold text-[#050505]">{i + 1}</span>
              <span><b>{t}.</b> {d}</span>
            </li>
          ))}
        </ol>
      </div>
    ),
  },
  {
    id: "resilience",
    tag: "05 / RESILIENCE",
    title: "Fails Safely",
    teaser: "Bounded retries on HTTP 429, honest handling of missing data, redacted secrets.",
    detail: (
      <div className="space-y-4">
        <ul className="list-disc space-y-3 pl-5">
          <li><b>Rate limits.</b> HTTP 429 and temporary errors trigger a few retries with backoff, then a clear failure state.</li>
          <li><b>Missing telemetry.</b> The gap is reported and confidence is lowered, instead of guessing.</li>
          <li><b>Context control.</b> Telemetry is filtered and summarized before it reaches the model; context sizes are reported.</li>
          <li><b>Credentials.</b> Keys stay server-side, access is read-only by default, and secrets are redacted before any model call.</li>
        </ul>
      </div>
    ),
  },
];

export function GlassCarousel({ results }: { results: EvalResults | null }) {
  const cards = makeCards(results);
  const scroller = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState<Card | null>(null);
  const dragging = useRef({ active: false, startX: 0, startLeft: 0, moved: 0 });

  const scrollBy = useCallback((dir: number) => {
    const el = scroller.current;
    if (!el) return;
    el.scrollBy({ left: dir * Math.min(el.clientWidth * 0.8, 440), behavior: "smooth" });
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null);
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open]);

  const onPointerDown = (e: React.PointerEvent) => {
    const el = scroller.current;
    if (!el || e.pointerType !== "mouse") return;
    dragging.current = { active: true, startX: e.clientX, startLeft: el.scrollLeft, moved: 0 };
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = dragging.current;
    const el = scroller.current;
    if (!d.active || !el) return;
    d.moved = e.clientX - d.startX;
    el.scrollLeft = d.startLeft - d.moved;
  };
  const endDrag = () => (dragging.current.active = false);

  return (
    <div className="relative">
      {/* SVG filter used for the edge refraction on the glass cards */}
      <svg width="0" height="0" className="absolute" aria-hidden="true">
        <filter id="glass-refract">
          <feTurbulence type="fractalNoise" baseFrequency="0.012" numOctaves="2" result="n" />
          <feDisplacementMap in="SourceGraphic" in2="n" scale="6" />
        </filter>
      </svg>

      <div
        ref={scroller}
        role="region"
        aria-label="Evaluation and scenario cards"
        tabIndex={0}
        onKeyDown={(e) => {
          if (e.key === "ArrowRight") { e.preventDefault(); scrollBy(1); }
          if (e.key === "ArrowLeft") { e.preventDefault(); scrollBy(-1); }
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endDrag}
        onPointerLeave={endDrag}
        className="no-scrollbar -mx-5 flex cursor-grab snap-x snap-mandatory gap-6 overflow-x-auto px-5 pb-10 pt-6 outline-none active:cursor-grabbing md:-mx-10 md:px-10"
      >
        {cards.map((c) => (
          <button
            key={c.id}
            type="button"
            onClick={() => Math.abs(dragging.current.moved) < 6 && setOpen(c)}
            className="glass-card group flex min-h-[380px] w-[82vw] shrink-0 snap-center flex-col justify-between p-7 text-left sm:w-[400px]"
          >
            <div>
              <span className="font-mono-ui text-[11px] font-bold tracking-[0.2em] text-black/60">{c.tag}</span>
              <h3 className="font-display mt-5 text-[clamp(1.6rem,2.4vw,2.2rem)] leading-tight">{c.title}</h3>
              <p className="mt-4 text-[15px] leading-relaxed text-black/70">{c.teaser}</p>
            </div>
            <span className="font-mono-ui mt-8 inline-flex items-center gap-2 text-xs font-bold tracking-[0.14em]">
              OPEN DETAIL <span className="transition group-hover:translate-x-1">→</span>
            </span>
          </button>
        ))}
      </div>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={() => scrollBy(-1)}
          aria-label="Previous card"
          className="flex h-12 w-12 items-center justify-center rounded-full border border-[#050505]/30 bg-[#f7f5ee] text-lg transition hover:bg-[#e048c4]"
        >
          ←
        </button>
        <button
          type="button"
          onClick={() => scrollBy(1)}
          aria-label="Next card"
          className="flex h-12 w-12 items-center justify-center rounded-full border border-[#050505]/30 bg-[#f7f5ee] text-lg transition hover:bg-[#e048c4]"
        >
          →
        </button>
        <span className="font-mono-ui ml-2 text-[11px] tracking-[0.2em] text-black/50">DRAG · ARROWS · KEYBOARD</span>
      </div>

      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={open.title}
          className="fixed inset-0 z-[60] flex items-center justify-center bg-[#050505]/60 p-4 backdrop-blur-sm"
          onClick={() => setOpen(null)}
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="relative max-h-[88vh] w-full max-w-2xl overflow-y-auto rounded-[28px] border border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] p-7 text-[#050505] shadow-2xl md:p-10"
          >
            <button
              type="button"
              onClick={() => setOpen(null)}
              aria-label="Close"
              autoFocus
              className="absolute right-5 top-5 flex h-10 w-10 items-center justify-center rounded-full bg-black/5 text-lg transition hover:bg-[#e048c4]"
            >
              ✕
            </button>
            <span className="font-mono-ui text-[11px] font-bold tracking-[0.2em] text-black/55">{open.tag}</span>
            <h3 className="font-display mt-3 mb-6 pr-12 text-3xl leading-tight">{open.title}</h3>
            <div className="text-[15px] leading-relaxed text-black/80">{open.detail}</div>
          </div>
        </div>
      )}
    </div>
  );
}
