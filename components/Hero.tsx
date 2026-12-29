"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { Replay } from "./landing/Replay";

/** The first picture is the product itself: a recorded incident, and the moment when one of three services is named. */
export function Hero() {
  const [start, setStart] = useState(0);
  const stage = useRef<HTMLDivElement>(null);
  const play = () => {
    setStart((n) => n + 1);
    stage.current?.scrollIntoView({ block: "center", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  };
  return (
    <section id="top" className="surface-cream px-5 pb-14 pt-24 md:px-10 md:pb-20 md:pt-28">
      <div className="mx-auto max-w-[1340px]">
        <h1 className="font-display !text-wrap text-[clamp(2.3rem,5.1vw,4.5rem)] leading-[1.02]">Three services report errors. <br className="max-md:hidden" />One of them started it.</h1>
        <div>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-x-10 gap-y-5">
            <p className="max-w-[36rem] text-[1.08rem] leading-relaxed text-[rgba(5,5,5,0.74)]">AEGIS finds that one, shows the proof, and waits for a person before anything changes.</p>
            <div className="flex flex-wrap gap-3">
              <Link href="/dashboard" className="btn-primary">Open platform</Link>
              <button type="button" onClick={play} className="btn-secondary">Replay the incident</button>
            </div>
          </div>
        </div>
        <div id="walkthrough" ref={stage} className="mt-9 scroll-mt-20 md:mt-11"><Replay start={start} /></div>
        <p className="mt-3 max-w-[90ch] text-sm leading-relaxed text-[rgba(5,5,5,0.68)]">Each line is one real order of that evening. The customers are synthetic, the crash was real. A test script pressed the buttons, so the decisions came faster than a person would make them.</p>
      </div>
    </section>
  );
}
