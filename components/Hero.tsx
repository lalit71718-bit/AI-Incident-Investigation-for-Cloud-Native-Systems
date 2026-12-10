"use client";

import { useRef } from "react";
import { HeroScene } from "./HeroScene";

function TopologyArt() {
  const nodes: [number, number][] = [[30, 40], [90, 25], [150, 55], [60, 100], [125, 110], [175, 120], [100, 70]];
  const edges = [[0, 6], [1, 6], [2, 6], [3, 6], [4, 6], [2, 5], [4, 5], [0, 3], [1, 2]];
  return (
    <svg viewBox="0 0 200 150" className="h-full w-full" aria-hidden="true">
      <defs>
        <radialGradient id="tg" cx="50%" cy="50%" r="60%">
          <stop offset="0" stopColor="#3a1233" stopOpacity="0.9" />
          <stop offset="1" stopColor="#0a0a0c" />
        </radialGradient>
      </defs>
      <rect width="200" height="150" fill="url(#tg)" />
      {edges.map(([a, b], i) => (
        <line key={i} x1={nodes[a][0]} y1={nodes[a][1]} x2={nodes[b][0]} y2={nodes[b][1]} stroke="#e048c4" strokeOpacity="0.45" strokeWidth="0.8" />
      ))}
      {nodes.map(([x, y], i) => (
        <g key={i}>
          <circle cx={x} cy={y} r={i === 6 ? 9 : 5} fill="#0a0a0c" stroke="#e048c4" strokeWidth="1.2" />
          {i === 6 && <circle cx={x} cy={y} r="3" fill="#e048c4" />}
        </g>
      ))}
    </svg>
  );
}

function TraceArt() {
  const bars: [number, number, number][] = [[10, 0, 180], [28, 14, 120], [46, 30, 70], [64, 30, 100], [82, 62, 60], [100, 80, 90], [118, 92, 40]];
  return (
    <svg viewBox="0 0 200 150" className="h-full w-full" aria-hidden="true">
      <rect width="200" height="150" fill="#0a0a0c" />
      {bars.map(([y, x, w], i) => (
        <rect key={i} x={10 + x} y={y} width={w} height="10" rx="3" fill={i === 5 ? "#e048c4" : "#5a2a52"} opacity={i === 5 ? 1 : 0.85} />
      ))}
      <line x1="10" y1="0" x2="10" y2="150" stroke="#e048c4" strokeOpacity="0.25" />
      <line x1="100" y1="0" x2="100" y2="150" stroke="#e048c4" strokeOpacity="0.15" strokeDasharray="3 4" />
    </svg>
  );
}

function WaveArt() {
  const pts = Array.from({ length: 41 }, (_, i) => {
    const x = i * 5;
    const spike = i > 24 && i < 30 ? 38 * Math.sin((i - 24) * 0.9) : 0;
    const y = 78 + 14 * Math.sin(i * 0.55) + 6 * Math.sin(i * 1.7) - spike;
    return `${x},${y.toFixed(1)}`;
  }).join(" ");
  return (
    <svg viewBox="0 0 200 150" className="h-full w-full" aria-hidden="true">
      <rect width="200" height="150" fill="#0a0a0c" />
      {[30, 60, 90, 120].map((y) => (
        <line key={y} x1="0" x2="200" y1={y} y2={y} stroke="#e048c4" strokeOpacity="0.1" />
      ))}
      <polyline points={pts} fill="none" stroke="#e048c4" strokeWidth="1.8" strokeLinejoin="round" />
      <polyline points={`${pts} 200,150 0,150`} fill="#e048c4" fillOpacity="0.08" />
    </svg>
  );
}

const cards = [
  { label: "Service topology", art: <TopologyArt />, tilt: -3 },
  { label: "Distributed trace", art: <TraceArt />, tilt: 0 },
  { label: "Telemetry window", art: <WaveArt />, tilt: 3 },
];

export function Hero() {
  const ref = useRef<HTMLElement>(null);

  const onMove = (e: React.PointerEvent) => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    el.style.setProperty("--px", String(((e.clientX - r.left) / r.width - 0.5).toFixed(3)));
    el.style.setProperty("--py", String(((e.clientY - r.top) / r.height - 0.5).toFixed(3)));
  };

  return (
    <section
      id="top"
      ref={ref}
      data-nav-theme="light"
      onPointerMove={onMove}
      className="relative isolate flex min-h-[100svh] flex-col items-center justify-center overflow-hidden px-5 pb-16 pt-28 text-center"
      style={{ ["--px" as string]: 0, ["--py" as string]: 0 }}
    >
      <HeroScene />

      <p className="font-mono-ui absolute left-5 top-1/2 hidden -translate-y-1/2 text-[11px] tracking-[0.35em] text-[#050505] [writing-mode:vertical-rl] rotate-180 md:block">
        LOCALIZE / VERIFY / GOVERN
      </p>

      <div className="relative z-10 flex gap-3 md:gap-5">
        {cards.map((c, i) => (
          <div
            key={c.label}
            className="h-32 w-24 overflow-hidden rounded-2xl border border-[#e048c4]/40 bg-[#0a0a0c] shadow-[0_24px_60px_-20px_rgba(224,72,196,0.5)] transition-transform duration-300 hover:-translate-y-2 sm:h-44 sm:w-36 md:h-56 md:w-44"
            style={{
              transform: `translate(calc(var(--px) * ${(i - 1) * 14}px), calc(var(--py) * 8px)) rotate(${c.tilt}deg)`,
            }}
            title={c.label}
          >
            {c.art}
          </div>
        ))}
      </div>

      <h1 className="font-display relative z-10 mt-10 max-w-5xl text-[clamp(2.6rem,8.2vw,7.5rem)] uppercase leading-[0.92] text-[#050505]">
        Incidents built to <span className="text-[#e048c4]">resolve.</span>
      </h1>

      <p className="relative z-10 mt-6 max-w-2xl text-balance text-[clamp(0.95rem,1.4vw,1.15rem)] leading-relaxed text-[rgba(5,5,5,0.68)]">
        Evidence-backed root-cause localization for cloud-native microservices, using Gemini over bounded, redacted
        telemetry, with a plain-code citation check and mandatory human approval (prototype, dry-run only).
      </p>

      <div className="relative z-10 mt-9 flex flex-wrap items-center justify-center gap-5">
        <a
          href="#overview"
          className="btn-primary text-sm"
        >
          Explore Investigation Flow ↗
        </a>
        <a href="#evaluation" className="text-sm font-semibold text-[#050505] underline-offset-8 transition hover:text-[#e048c4] hover:underline">
          View Evaluation Benchmark
        </a>
      </div>
    </section>
  );
}
