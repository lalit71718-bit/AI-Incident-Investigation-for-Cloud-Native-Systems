"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { A, B, BACK, CAUSE, clock, END, MOMENTS, reached, TICKS, toT, toX, type Service } from "./run";

const LANES: { id: Service; name: string; calls: string }[] = [
  { id: "api-gateway", name: "api-gateway", calls: "takes the order" }, { id: "order-service", name: "order-service", calls: "called by the gateway" },
  { id: "payment-service", name: "payment-service", calls: "called by the order service" }, { id: "inventory-service", name: "inventory-service", calls: "called by the order service" },
];
const HOLD = 1500, SPEED = 26; // milliseconds at every moment, and recorded seconds per second between them
const lines = (at: number[], from: number) => at.map((t) => `M${(toX(t) * 10).toFixed(1)} ${from}V100`).join("");

/** What is known about a service at a time. The same errors mean something else once the cause is named. */
function state(id: Service, t: number): { word: string; look: "calm" | "bad" | "cause" | "grey" } {
  const fails = TICKS[id].bad.length > 0 && t >= TICKS[id].bad[0] && t < BACK;
  if (id === "inventory-service") return { word: t >= CAUSE ? "No fault" : "Answers", look: "calm" };
  if (t >= CAUSE && t < BACK) return id === "payment-service" ? { word: "Started it", look: "cause" } : { word: "Passes the error on", look: "grey" };
  return fails ? { word: "Reports errors", look: "bad" } : { word: t >= BACK ? "Answers again" : "Answers", look: "calm" };
}

/** A recorded incident on its true time axis. Every line is one order; the pointer can be moved. It only plays saved data. */
export function Replay({ start }: { start: number }) {
  const [t, setT] = useState(0);
  const [on, setOn] = useState(false);
  const now = useRef(0), at = reached(t), m = MOMENTS[at];
  const drawn = useMemo(() => Object.fromEntries(LANES.map((l) => [l.id, { ok: lines(TICKS[l.id].ok, 62), bad: lines(TICKS[l.id].bad, 8) }])), []);
  const move = (to: number) => { now.current = to; setT(to); };

  // It plays once by itself, and again when somebody asks. People who do not want motion see the whole picture at once.
  useEffect(() => {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { move(END); return; }
    move(0);
    const wait = setTimeout(() => setOn(true), start ? 0 : 900);
    return () => clearTimeout(wait);
  }, [start]);
  useEffect(() => {
    if (!on) return;
    let last = performance.now(), hold = 0, id = 0;
    const tick = (n: number) => {
      const step = Math.min(n - last, 60); last = n;
      if (hold > 0) hold -= step;
      else {
        const before = now.current, jump = before >= A && before < B; // the cut goes by quickly
        const to = Math.min(END, before + (step / 1000) * (jump ? 500 : SPEED)), next = MOMENTS.find((x) => x.t > before && x.t <= to);
        if (next) hold = HOLD;
        move(next ? next.t : to);
      }
      if (now.current >= END) { setOn(false); return; }
      id = requestAnimationFrame(tick);
    };
    id = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(id);
  }, [on]);

  const jump = (to: number) => { setOn(false); move(to); };
  const x = toX(t), failed = TICKS["api-gateway"].bad.filter((b) => b <= t).length;

  return (
    <figure className="replay" aria-label="A recorded incident of the test shop, order by order">
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-b border-[rgba(5,5,5,0.14)] px-4 py-3 md:px-6">
        <p className="text-sm text-[rgba(5,5,5,0.7)]">Recorded in our test shop, 28 December 2026</p>
        <div className="flex items-center gap-3 text-sm">
          <span className="figure font-mono-ui text-[15px] text-[#050505]">{clock(t)}</span>
          <button type="button" onClick={() => { if (!on && t >= END) move(0); setOn(!on); }} className="replay-button">{on ? "Pause" : t >= END ? "Play again" : "Play"}</button>
        </div>
      </div>

      <div className="grid md:grid-cols-[13.5rem_minmax(0,1fr)]">
        <div aria-hidden="true" className="hidden border-r border-[rgba(5,5,5,0.14)] md:block">
          {LANES.map((l) => <Name key={l.id} {...l} t={t} />)}
        </div>
        <div className="min-w-0 px-4 md:pl-0 md:pr-6">
          <div className="relative">
            {LANES.map((l) => {
              const s = state(l.id, t);
              return (
                <div key={l.id}>
                  <div aria-hidden="true" className="relative z-[1] bg-[#fbfaf6] md:hidden"><Name {...l} t={t} /></div>
                  <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true" className="replay-lane" data-look={t >= CAUSE && l.id !== "payment-service" ? "grey" : s.look}>
                    <g opacity=".17"><path d={drawn[l.id].ok} className="ok" /><path d={drawn[l.id].bad} className="ok" /></g>
                    <g style={{ clipPath: `inset(-10% ${(100 - x).toFixed(2)}% -10% 0)` }}><rect width="1000" height="100" fill="none" /><path d={drawn[l.id].ok} className="ok" /><path d={drawn[l.id].bad} className="bad" /></g>
                  </svg>
                </div>
              );
            })}
            <span aria-hidden="true" className="replay-cut" style={{ left: `${toX(A)}%`, width: `${toX(B) - toX(A)}%` }} />
            <span aria-hidden="true" className="replay-now z-[2]" style={{ left: `${x}%` }} />
            <input type="range" min={0} max={1000} step={1} value={Math.round(x * 10)} onChange={(e) => jump(toT(Number(e.target.value) / 10))} aria-label="Time of the recording" aria-valuetext={`${clock(t)}, ${m.title}`} className="replay-range" />
          </div>
          <div className="relative h-7 text-[13px] text-[rgba(5,5,5,0.7)]" aria-hidden="true">
            {[10, 70, 130].map((s) => <span key={s} className="figure absolute top-1.5" style={{ left: `${toX(s)}%` }}><i className="absolute -top-1.5 left-0 h-1.5 w-px bg-[rgba(5,5,5,0.45)]" />{clock(s).slice(0, 5)}</span>)}
            <span className="figure absolute top-1.5 max-sm:hidden" style={{ left: `${toX(B + 4)}%` }}><i className="absolute -top-1.5 left-0 h-1.5 w-px bg-[rgba(5,5,5,0.45)]" />{clock(B + 4).slice(0, 5)}</span>
          </div>
          <div className="replay-flags">
            {MOMENTS.map((p, i) => p.flag && (
              <button key={p.t} type="button" onClick={() => jump(p.t)} aria-current={i === at ? "step" : undefined} aria-label={`${clock(p.t)}: ${p.title}`} data-row={p.row} data-left={p.left || undefined} data-done={i <= at || undefined} style={{ left: `${toX(p.t)}%` }}><span>{p.flag}</span></button>
            ))}
          </div>
        </div>
      </div>

      <figcaption className="grid gap-x-10 gap-y-4 border-t border-[rgba(5,5,5,0.14)] px-4 py-5 md:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_auto] md:px-6" aria-live={on ? "off" : "polite"}>
        <div className="min-h-[5.6rem] md:min-h-[4.6rem]">
          <p className="font-display text-xl leading-snug text-[#050505]">{m.title}</p>
          <p className="mt-1 max-w-[60ch] text-[15px] leading-relaxed text-[rgba(5,5,5,0.7)]">{m.text}</p>
        </div>
        <p className="min-w-0 self-start border-l-2 border-[#e048c4] pl-4 md:mt-1"><span className="block text-[13px] text-[rgba(5,5,5,0.7)]">From the recording</span><span className="font-mono-ui mt-1 block break-words text-[13.5px] leading-snug text-[#050505]">{m.proof}</span></p>
        <p className="text-[#050505] md:text-right"><span className="figure font-display text-3xl">{failed}</span><span className="ml-2 text-[13px] text-[rgba(5,5,5,0.7)] md:ml-0 md:block">orders failed so far</span></p>
      </figcaption>
    </figure>
  );
}

function Name({ id, name, calls, t }: { id: Service; name: string; calls: string; t: number }) {
  const s = state(id, t);
  return (
    <div className="replay-name" data-look={s.look}>
      <span className="font-mono-ui text-[14px] font-semibold text-[#050505]" title={calls}>{name}</span>
      <span className="word">{s.word}</span>
    </div>
  );
}
