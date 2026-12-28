"use client";

import { useState } from "react";
import { day, short, time, type Series } from "@/lib/telemetryView";

const W = 320, H = 96;

/** One series in one panel. All panels of a metric share `max` and the time range, so they can be compared. */
export function MetricChart({ s, max, min, from, to }: { s: Series; max: number; min: number; from: number; to: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const pts = s.points.filter((p) => p.value !== null);
  const span = max - min || 1;
  const x = (at: string) => (to > from ? ((Date.parse(at) - from) / (to - from)) * W : W / 2);
  const y = (v: number) => H - 4 - ((v - min) / span) * (H - 8);
  const path = (key: "value" | "p95") => pts.filter((p) => typeof p[key] === "number").map((p, i) => `${i ? "L" : "M"}${x(p.at).toFixed(1)},${y(p[key]!).toFixed(1)}`).join("");
  const p95 = pts.some((p) => typeof p.p95 === "number");
  const h = hover === null ? null : pts[hover];
  const last = pts.at(-1);
  const labels = Object.entries(s.labels).map(([k, v]) => `${k}=${v}`).join(", ");
  return (
    <figure className="rounded-2xl border border-ui-line bg-ui-panel p-4">
      <figcaption className="text-xs">
        <b className="text-sm">{s.service}</b> <span className="text-ui-ink2">{s.environment} · {s.source}</span>
        {labels && <span className="font-mono-ui mt-0.5 block break-words text-[11px] text-ui-ink2">{labels}</span>}
      </figcaption>
      {pts.length === 0 ? <p className="mt-4 text-xs text-ui-ink2">{s.readings < 2 && s.type !== "gauge" ? "One reading so far. A trend needs two." : "No requests between the readings in this time range."}</p> : (
        <>
          <p className="mt-2 text-xs" aria-live="off">
            <b className="text-base">{short((h ?? last)!.value)}</b> {s.unit !== "1" && s.unit}
            {p95 && <> · p95 <b>{short((h ?? last)!.p95)}</b></>} <span className="text-ui-ink2">at {time((h ?? last)!.at).slice(0, 8)}</span>
          </p>
          <svg viewBox={`0 0 ${W} ${H}`} className="mt-1 h-24 w-full" preserveAspectRatio="none" role="img" aria-label={`${s.service} ${labels}: ${pts.length} points, last value ${short(last!.value)}`}
            onPointerLeave={() => setHover(null)}
            onPointerMove={(e) => {
              const r = e.currentTarget.getBoundingClientRect();
              const at = ((e.clientX - r.left) / r.width) * W;
              setHover(pts.reduce((best, p, i) => (Math.abs(x(p.at) - at) < Math.abs(x(pts[best].at) - at) ? i : best), 0));
            }}>
            <line x1={0} x2={W} y1={H - 4} y2={H - 4} stroke="var(--color-border-emphasized)" vectorEffect="non-scaling-stroke" />
            {p95 && <path d={path("p95")} fill="none" stroke="var(--focus-outline-color)" strokeWidth={2} strokeDasharray="5 3" vectorEffect="non-scaling-stroke" />}
            <path d={path("value")} fill="none" stroke="var(--color-text-primary)" strokeWidth={2} vectorEffect="non-scaling-stroke" />
            {/* a zero-length line with round ends stays a circle although the drawing is stretched */}
            {(h || pts.length === 1) && <path d={`M${x((h ?? last)!.at)},${y((h ?? last)!.value!)}h0.01`} stroke="var(--color-text-primary)" strokeWidth={8} strokeLinecap="round" vectorEffect="non-scaling-stroke" />}
            {h && <line x1={x(h.at)} x2={x(h.at)} y1={0} y2={H} stroke="var(--color-border-emphasized)" vectorEffect="non-scaling-stroke" />}
          </svg>
          <details className="mt-2 text-xs">
            <summary className="cursor-pointer font-semibold">Values</summary>
            <div className="mt-2 max-h-48 overflow-auto">
              <table className="w-full text-left"><thead><tr><th scope="col">Time</th><th scope="col">Value</th>{p95 && <th scope="col">p95</th>}</tr></thead>
                <tbody>{[...pts].reverse().slice(0, 200).map((p) => <tr key={p.at}><td>{day(p.at)}</td><td>{short(p.value)}</td>{p95 && <td>{short(p.p95)}</td>}</tr>)}</tbody></table>
            </div>
          </details>
        </>
      )}
    </figure>
  );
}
