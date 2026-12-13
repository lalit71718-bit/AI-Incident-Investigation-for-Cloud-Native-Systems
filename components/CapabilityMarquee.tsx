"use client";

import { useEffect, useRef } from "react";

const row1 = [
  "Root-Cause Localization",
  "Bounded Telemetry Windows",
  "Citation-Backed Claims",
  "Dry-Run Guardrails",
];
const row2 = [
  "Top-1 / Top-3 Benchmarking",
  "Secret Redaction",
  "429 Backoff Resilience",
  "OpenTelemetry Demo Fault Harness",
];

function Row({ items, speed, reverse, accent }: { items: string[]; speed: number; reverse?: boolean; accent: boolean }) {
  const track = useRef<HTMLDivElement>(null);

  // Auto-scrolling track the visitor can also drag; wraps seamlessly over a duplicated set.
  useEffect(() => {
    const el = track.current;
    if (!el) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let x = 0;
    let dragging = false;
    let lastX = 0;
    let velocity = 0;
    let raf = 0;
    let last = performance.now();
    const half = () => el.scrollWidth / 2;
    const wrap = () => {
      const h = half();
      if (h <= 0) return;
      x = ((x % h) + h) % h - h;
    };
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      if (!dragging) {
        const dir = reverse ? 1 : -1;
        x += (reduce ? 0 : dir * speed + velocity) * dt;
        velocity *= 0.94;
      }
      wrap();
      el.style.transform = `translate3d(${x}px,0,0)`;
    };
    raf = requestAnimationFrame(tick);

    const down = (e: PointerEvent) => {
      dragging = true;
      lastX = e.clientX;
      el.setPointerCapture(e.pointerId);
    };
    const move = (e: PointerEvent) => {
      if (!dragging) return;
      const dx = e.clientX - lastX;
      lastX = e.clientX;
      x += dx;
      velocity = dx * 40;
    };
    const up = () => (dragging = false);
    el.addEventListener("pointerdown", down);
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    return () => {
      cancelAnimationFrame(raf);
      el.removeEventListener("pointerdown", down);
      el.removeEventListener("pointermove", move);
      el.removeEventListener("pointerup", up);
      el.removeEventListener("pointercancel", up);
    };
  }, [speed, reverse]);

  const set = [...items, ...items, ...items];
  return (
    <div className="overflow-hidden py-2" style={{ maskImage: "linear-gradient(90deg,transparent,#000 8%,#000 92%,transparent)" }}>
      <div ref={track} className="flex w-max cursor-grab gap-4 active:cursor-grabbing" style={{ touchAction: "pan-y" }}>
        {[0, 1].map((dup) =>
          set.map((label, i) => (
            <span
              key={`${dup}-${i}`}
              aria-hidden={dup === 1 ? true : undefined}
              className={`pill ${(i + (accent ? 0 : 1)) % 3 === 0 ? "pill-orchid" : "pill-ink"}`}
            >
              <span className="text-lg leading-none">+</span> {label}
            </span>
          )),
        )}
      </div>
    </div>
  );
}

export function CapabilityMarquee() {
  return (
    <div className="mt-14 flex flex-col gap-4" aria-label="Capabilities">
      <Row items={row1} speed={42} accent />
      <Row items={row2} speed={36} reverse accent={false} />
    </div>
  );
}
