"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ShopModel, type Damage } from "./landing/ShopModel";
import { ABOUT, ROLE_WORD, START, STEPS, WHY, type Proof, type ServiceId } from "./landing/story";

const ProofLine = ({ p }: { p: Proof }) => (
  <li className="grid grid-cols-[6.6rem_minmax(0,1fr)] gap-x-3 border-t border-[rgba(5,5,5,0.12)] py-2 max-sm:grid-cols-1">
    <span className="text-[13px] text-[rgba(5,5,5,0.68)]">{p.kind}</span>
    <span className={`break-words text-[13px] leading-snug ${p.kind === "Log line" ? "font-mono-ui" : "font-semibold"}`}>{p.text}</span>
  </li>
);

/** The walkthrough of one failed checkout. It only plays saved text: it sends no alert, asks no model and changes nothing. */
export function Hero() {
  const [step, setStep] = useState(-1); // -1: not started
  const [selected, setSelected] = useState<ServiceId | null>(null);
  const [play, setPlay] = useState(0);
  const title = useRef<HTMLHeadingElement>(null), stage = useRef<HTMLDivElement>(null);
  const s = step >= 0 ? STEPS[step] : null;
  const roles = s?.roles ?? START;
  const damage: Damage = !s || step === 0 ? "none" : step === STEPS.length - 1 ? "mended" : "broken";

  function go(to: number) {
    setStep(to);
    setSelected(STEPS[to].focus);
    if (to === 1) setPlay((n) => n + 1); // the order travels when the telemetry is read
  }
  useEffect(() => {
    if (step < 0) return;
    title.current?.focus({ preventScroll: true });
    // On a phone the model comes first, so that the change can be seen.
    if (window.innerWidth < 1024) stage.current?.scrollIntoView({ block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [step]);

  function pick(id: ServiceId) {
    setSelected((cur) => (cur === id ? null : id));
  }

  return (
    <section id="top" data-nav-theme="light" className="surface-cream relative overflow-hidden px-5 pb-10 pt-20 md:px-10 lg:pb-8">
      <div id="walkthrough" className="mx-auto grid max-w-[1340px] scroll-mt-20 items-center gap-x-10 gap-y-6 lg:min-h-[calc(100svh-7rem)] lg:grid-cols-[minmax(0,26.5rem)_minmax(0,1fr)] xl:grid-cols-[minmax(0,30.5rem)_minmax(0,1fr)]">
        <div className="min-w-0">
          <h1 className={`font-display text-balance leading-[1.0] transition-[font-size] duration-200 ${s ? "text-[1.35rem] text-[rgba(5,5,5,0.68)]" : "text-[clamp(2.45rem,4.45vw,3.55rem)]"}`}>
            Checkout failed. {!s && <br />}Where did it start?
          </h1>

          {!s ? (
            <>
              <p className="mt-6 max-w-[26rem] text-[1.06rem] leading-relaxed text-[rgba(5,5,5,0.72)]">AEGIS helps on-call engineers trace a failure across services and check the evidence before acting.</p>
              <div className="mt-8 flex flex-wrap items-center gap-3">
                <button type="button" onClick={() => go(0)} className="btn-primary">Trace a failed checkout</button>
                <Link href="/dashboard" className="btn-secondary">Open platform</Link>
              </div>
              <p className="mt-8 max-w-[25rem] text-sm leading-relaxed text-[rgba(5,5,5,0.68)]">The model is our own test shop on 28 December 2026. Five services, one of them broke first. Its customers are synthetic, its crash was real.</p>
            </>
          ) : (
            <div className="mt-4">
              <ol aria-label="Steps of the walkthrough" className="flex gap-1.5">
                {STEPS.map((x, i) => (
                  <li key={x.name} className="flex-1">
                    <button type="button" onClick={() => go(i)} aria-current={i === step ? "step" : undefined} aria-label={`Step ${i + 1}: ${x.name}`} className="group flex h-11 w-full items-center">
                      <span className={`block h-1.5 w-full rounded-full transition-colors ${i < step ? "bg-[#050505]" : i === step ? "bg-[#e048c4]" : "bg-[rgba(5,5,5,0.16)] group-hover:bg-[rgba(5,5,5,0.4)]"}`} />
                    </button>
                  </li>
                ))}
              </ol>
              <p className="text-sm font-semibold text-[rgba(5,5,5,0.68)]">Step {step + 1} of {STEPS.length}: {s.name}</p>
              <h2 ref={title} tabIndex={-1} className="font-display mt-1.5 text-balance text-[clamp(1.7rem,2.9vw,2.35rem)] leading-[1.08] outline-none">{s.title}</h2>
              <div aria-live="polite">
                <p className="mt-3 text-[15px] leading-relaxed text-[rgba(5,5,5,0.78)]">{s.text}</p>
                <ul className="mt-4">{s.proof.map((p) => <ProofLine key={p.text} p={p} />)}</ul>
                <p className="border-t border-[rgba(5,5,5,0.12)] pt-3 text-sm leading-relaxed text-[rgba(5,5,5,0.68)]">{s.changed}</p>
              </div>
              <div className="mt-5 flex flex-wrap items-center gap-2.5">
                <button type="button" onClick={() => go(step - 1)} disabled={step === 0} className="btn-secondary !px-4">Back</button>
                {step < STEPS.length - 1 ? <button type="button" onClick={() => go(step + 1)} className="btn-primary !px-5">Next: {STEPS[step + 1].name}</button> : <Link href="/dashboard" className="btn-primary !px-5">Open platform</Link>}
                <button type="button" onClick={() => { go(0); }} className="btn-quiet">Replay</button>
              </div>
            </div>
          )}
        </div>

        <div ref={stage} className={`min-w-0 scroll-mt-20 ${s ? "max-lg:order-first" : ""}`}>
          <ShopModel roles={roles} damage={damage} selected={selected} play={play} onSelect={pick} />
          <div className="mx-auto mt-1 max-w-[46rem]">
            <div className="min-h-[8.4rem] border-t border-[rgba(5,5,5,0.16)] pt-3" role="status">
              {selected ? (
                <div className="grid gap-x-8 gap-y-2 md:grid-cols-[minmax(0,1fr)_minmax(0,1.25fr)]">
                  <div>
                    <p className="font-display text-base">{selected}<span className="ml-2 font-sans text-[13px] font-semibold tracking-normal text-[rgba(5,5,5,0.68)]">{ROLE_WORD[roles[selected]]}</span></p>
                    <p className="mt-1 text-sm leading-relaxed text-[rgba(5,5,5,0.78)]">{ABOUT[selected].job} {step >= 1 || roles[selected] === "symptom" ? (step >= 1 ? ABOUT[selected].after : ABOUT[selected].before) : ABOUT[selected].before}</p>
                  </div>
                  <div>
                    {step >= 2 && selected !== "payment-service" && <button type="button" onClick={() => setSelected("payment-service")} className="btn-quiet -mt-2.5 px-0 text-sm">Why payment?</button>}
                    {step >= 2 && (selected === "payment-service" ? <p className="text-sm leading-relaxed text-[rgba(5,5,5,0.78)]">{WHY}</p> : ABOUT[selected].proof.length ? <ul>{ABOUT[selected].proof.map((p) => <ProofLine key={p.text} p={p} />)}</ul> : <p className="text-sm text-[rgba(5,5,5,0.68)]">There is no finding about this service in the saved example.</p>)}
                    {step === 1 && <p className="text-sm text-[rgba(5,5,5,0.68)]">Three services report errors. The next step shows which of them fails by itself.</p>}
                    {step < 1 && <p className="text-sm text-[rgba(5,5,5,0.68)]">Start the trace to see what the telemetry says.</p>}
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-x-7 gap-y-2 text-sm text-[rgba(5,5,5,0.72)]">
                  <span className="flex items-center gap-2"><svg width="34" height="12" aria-hidden="true"><path d="M2 6H30M24 1.5L31 6L24 10.5" fill="none" stroke="#6b6570" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>The order travels to the service that is called</span>
                  <span className="flex items-center gap-2"><svg width="34" height="12" aria-hidden="true"><path d="M32 7L26 3L19 9L12 4L3 7" fill="none" stroke="#2a1726" strokeWidth="3" strokeLinejoin="round" /></svg>The failure comes back as a crack</span>
                  <span>Select a service to ask about it.</span>
                </div>
              )}
            </div>
            <p className="mt-2 text-[13px] font-semibold text-[rgba(5,5,5,0.68)]">Example incident. Synthetic data. Nothing on this page is live or changes a system.</p>
          </div>
        </div>
      </div>
    </section>
  );
}
