"use client";

import { useEffect, useId, useRef, useState } from "react";

export type Reading = { t: number; ok: number; failed: number };
export type Mark = { t: number; text: string; tone: "ink" | "bad" | "good" };

const H = 290, TOP = 66, BOTTOM = 26, LEFT = 34, RIGHT = 14;
const clock = (t: number, seconds = false) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", ...(seconds && { second: "2-digit" }) });
const COLOR = { ink: "var(--color-text-primary)", bad: "var(--color-text-error)", good: "var(--color-text-success)" };

/** The readings in equal steps, so that a day is as easy to read as an hour. A step without any reading stays a gap. */
export function steps(points: Reading[], from: number, to: number, count = 160): (Reading | null)[] {
  const size = (to - from) / count, sums = Array.from({ length: count }, () => ({ ok: 0, failed: 0, n: 0 }));
  for (const p of points) { const i = Math.min(count - 1, Math.floor((p.t - from) / size)); if (i >= 0) { sums[i].ok += p.ok; sums[i].failed += p.failed; sums[i].n++; } }
  const raw = sums.map((s, i) => (s.n ? { t: from + (i + 0.5) * size, ok: s.ok / s.n, failed: s.failed / s.n } : null));
  return raw.map((p, i) => p ?? (size < 30_000 && raw[i - 1] && raw[i + 1] ? { t: from + (i + 0.5) * size, ok: (raw[i - 1]!.ok + raw[i + 1]!.ok) / 2, failed: (raw[i - 1]!.failed + raw[i + 1]!.failed) / 2 } : null)); // readings come every 10 seconds: a shorter step may fall between two
}

export function RequestChart({ points, from, to, marks, bands, name }: { points: Reading[]; from: number; to: number; marks: Mark[]; bands: { from: number; to: number }[]; name: string }) {
  const box = useRef<HTMLDivElement>(null), id = useId();
  const [w, setW] = useState(760);
  const [hover, setHover] = useState<number | null>(null);
  useEffect(() => {
    if (!box.current) return;
    const watch = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
  const data = steps(points, from, to, w < 520 ? 90 : 160), known = data.filter((p) => p !== null);
  const top = Math.max(0.5, ...known.flatMap((p) => [p.ok, p.failed]));
  const unit = [0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 5000, 10000].find((u) => top / u <= 4) ?? top / 4, max = Math.ceil(top / unit) * unit;
  const x = (t: number) => LEFT + ((t - from) / (to - from || 1)) * (w - LEFT - RIGHT), y = (v: number) => H - BOTTOM - (v / max) * (H - TOP - BOTTOM);
  const runs: Reading[][] = [];
  data.forEach((p, i) => { if (p) { if (data[i - 1]) runs.at(-1)!.push(p); else runs.push([p]); } });
  const line = (r: Reading[], key: "ok" | "failed") => r.map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)} ${y(p[key]).toFixed(1)}`).join("");
  const at = hover === null ? null : known.reduce<Reading | null>((best, p) => (!best || Math.abs(p.t - hover) < Math.abs(best.t - hover) ? p : best), null);
  const cuts = w < 520 ? 3 : 6, ticks = Array.from({ length: cuts + 1 }, (_, i) => from + ((to - from) * i) / cuts);
  const rows: [number, number][][] = [[], [], []]; // the words of marks that are close together stand on different lines
  const inside = [...marks].filter((m) => m.t >= from && m.t <= to).sort((a, b) => a.t - b.t);
  const placed = inside.map((m, n) => {
    if (w < 520 && n < inside.length - 2) return { ...m, row: 2, right: false, bare: true }; // a phone has room for the words of the newest two only
    const wide = m.text.length * 6.9 + 14, right = x(m.t) + wide > w, span: [number, number] = right ? [x(m.t) - wide, x(m.t)] : [x(m.t), x(m.t) + wide];
    const row = Math.max(0, rows.findIndex((r) => r.every(([a, b]) => span[1] < a || span[0] > b)));
    rows[row].push(span);
    return { ...m, row, right, bare: false };
  });
  return (
    <div ref={box} className="relative">
      <svg width={w} height={H} role="img" aria-labelledby={id} className="block max-w-full touch-pan-y" onPointerLeave={() => setHover(null)}
        onPointerMove={(e) => { const r = e.currentTarget.getBoundingClientRect(); setHover(from + ((e.clientX - r.left - LEFT) / (w - LEFT - RIGHT)) * (to - from)); }}>
        <title id={id}>{`${name}: requests per second, answered and failed, ${clock(from)} to ${clock(to)}. ${placed.map((m) => `${clock(m.t, true)} ${m.text}`).join(". ")}`}</title>
        {bands.map((b) => { const a = Math.max(from, b.from), z = Math.min(to, b.to); return z > a && <rect key={b.from} x={x(a)} y={TOP} width={Math.max(2, x(z) - x(a))} height={H - TOP - BOTTOM} fill="var(--color-error-muted)" opacity="0.55" />; })}
        {Array.from({ length: Math.round(max / unit) + 1 }, (_, i) => +(i * unit).toFixed(2)).map((v) => (
          <g key={v}><line x1={LEFT} x2={w - RIGHT} y1={y(v)} y2={y(v)} stroke="var(--color-border)" /><text x={LEFT - 8} y={y(v) + 4} textAnchor="end" fontSize="12" fill="var(--color-text-secondary)">{v}</text></g>
        ))}
        {ticks.map((t, i) => <text key={t} x={x(t)} y={H - 6} textAnchor={i === 0 ? "start" : i === ticks.length - 1 ? "end" : "middle"} fontSize="12" fill="var(--color-text-secondary)">{clock(t)}</text>)}
        {runs.map((r) => (
          <g key={r[0].t}>
            <path d={`${line(r, "failed")}L${x(r.at(-1)!.t).toFixed(1)} ${y(0)}L${x(r[0].t).toFixed(1)} ${y(0)}Z`} fill="var(--color-error)" opacity="0.22" />
            <path d={line(r, "ok")} fill="none" stroke="var(--color-text-primary)" strokeWidth="1.75" strokeLinejoin="round" />
            <path d={line(r, "failed")} fill="none" stroke="var(--color-error)" strokeWidth="2" strokeLinejoin="round" />
          </g>
        ))}
        {placed.map((m) => (
          <g key={m.t + m.text}>
            <line x1={x(m.t)} x2={x(m.t)} y1={m.row * 19 + 6} y2={H - BOTTOM} stroke={COLOR[m.tone]} strokeWidth="1.25" />
            {!m.bare && <text x={x(m.t) + (m.right ? -6 : 6)} y={m.row * 19 + 15} textAnchor={m.right ? "end" : "start"} fontSize="12" fontWeight="600" fill={COLOR[m.tone]}>{m.text}</text>}
          </g>
        ))}
        {at && <g><line x1={x(at.t)} x2={x(at.t)} y1={TOP} y2={H - BOTTOM} stroke="var(--color-border-emphasized)" />{(["ok", "failed"] as const).map((k) => <circle key={k} cx={x(at.t)} cy={y(at[k])} r="4" fill={k === "ok" ? "var(--color-text-primary)" : "var(--color-error)"} stroke="var(--color-background-surface)" strokeWidth="2" />)}</g>}
      </svg>
      {at && (
        <div className="pointer-events-none absolute top-11 z-10 rounded-lg border border-ui-line bg-ui-field px-3 py-2 text-[13px] leading-snug shadow-md" style={x(at.t) > w / 2 ? { right: w - x(at.t) + 10 } : { left: x(at.t) + 10 }}>
          <p className="font-semibold">{clock(at.t, true)}</p><p>{at.ok.toFixed(2)} answered per second</p><p className="text-ui-bad">{at.failed.toFixed(2)} failed per second</p>
        </div>
      )}
    </div>
  );
}
