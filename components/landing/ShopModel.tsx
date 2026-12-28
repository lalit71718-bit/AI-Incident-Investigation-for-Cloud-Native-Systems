"use client";

import { useEffect, useMemo, useRef } from "react";
import gsap from "gsap";
import { ROLE_WORD, SERVICES, type Role, type ServiceId } from "./story";

// A porcelain model of the shop, drawn with plain geometry: no WebGL, so it is sharp on a projector and works everywhere.
// Grid coordinates (gx, gy) lie on the base plate, z is the height in pixels.
const U = 90, OX = 142, OY = 226, VW = 820, VH = 545;
const at = (gx: number, gy: number, z = 0): [number, number] => [OX + (gx - gy) * 0.866 * U, OY + (gx + gy) * 0.5 * U - z];
const line = (points: [number, number][]) => points.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");

const SIDE = 1.4;
const TILES: Record<ServiceId, { gx: number; gy: number; h: number }> = {
  "api-gateway": { gx: 0, gy: 0, h: 22 }, "order-service": { gx: 2.15, gy: 0, h: 34 }, "payment-service": { gx: 2.15, gy: -2.15, h: 56 }, "inventory-service": { gx: 4.3, gy: 0, h: 28 }, "db:postgresql": { gx: 4.3, gy: -2.15, h: 18 },
};
export const CALLS: [ServiceId, ServiceId][] = [["api-gateway", "order-service"], ["order-service", "payment-service"], ["order-service", "inventory-service"], ["inventory-service", "db:postgresql"]];

/** The way of an order from the front door to a service. */
const PATH: Record<ServiceId, ServiceId[]> = {
  "api-gateway": ["api-gateway"], "order-service": ["api-gateway", "order-service"], "payment-service": ["api-gateway", "order-service", "payment-service"],
  "inventory-service": ["api-gateway", "order-service", "inventory-service"], "db:postgresql": ["api-gateway", "order-service", "inventory-service", "db:postgresql"],
};

/** The outline of a rounded square or plate, as points on the grid. */
function outline(gx: number, gy: number, w: number, d: number, r: number): [number, number][] {
  const out: [number, number][] = [];
  for (const [cx, cy, from] of [[w / 2 - r, d / 2 - r, 0], [-w / 2 + r, d / 2 - r, 90], [-w / 2 + r, -d / 2 + r, 180], [w / 2 - r, -d / 2 + r, 270]] as const)
    for (let a = 0; a <= 90; a += 7.5) { const t = ((from + a) * Math.PI) / 180; out.push([gx + cx + r * Math.cos(t), gy + cy + r * Math.sin(t)]); }
  return out;
}

/** Top face and the wall below it. The wall is the front half of the outline between its leftmost and rightmost point. */
function block(gx: number, gy: number, w: number, d: number, r: number, z0: number, z1: number) {
  const grid = outline(gx, gy, w, d, r), top = grid.map(([x, y]) => at(x, y, z1));
  const xs = top.map((p) => p[0]), left = xs.indexOf(Math.min(...xs)), right = xs.indexOf(Math.max(...xs));
  const front: [number, number][] = [];
  for (let i = right; ; i = (i + 1) % top.length) { front.push(top[i]); if (i === left) break; }
  return { top: `${line(top)}Z`, wall: `${line([...front, ...front.map(([x, y]): [number, number] => [x, y + z1 - z0]).reverse()])}Z`, foot: `${line(grid.map(([x, y]) => at(x, y, z0)))}Z` };
}

const PLATE = block(2.15, -1.075, 6.6, 4.45, 0.62, -20, 0);
const SHAPES = Object.fromEntries(SERVICES.map((s) => { const t = TILES[s]; return [s, block(t.gx, t.gy, SIDE, SIDE, 0.3, 0, t.h)]; })) as Record<ServiceId, ReturnType<typeof block>>;
const ORDER: ServiceId[] = ["payment-service", "db:postgresql", "api-gateway", "order-service", "inventory-service"]; // back to front

/** A jagged line across a top face or the plate, in grid steps from a starting point. */
const crack = (z: number, points: [number, number][]) => line(points.map(([x, y]) => at(x, y, z)));
const P = TILES["payment-service"], O = TILES["order-service"], G = TILES["api-gateway"];
const CRACKS: { on: "payment-service" | "order-service" | "api-gateway" | "plate"; d: string; width: number; delay: number }[] = [
  { on: "payment-service", width: 3.4, delay: 0, d: crack(P.h, [[P.gx - 0.02, P.gy - 0.06], [P.gx + 0.1, P.gy + 0.14], [P.gx - 0.04, P.gy + 0.3], [P.gx + 0.08, P.gy + 0.5], [P.gx + 0.01, P.gy + 0.7]]) },
  { on: "payment-service", width: 2.6, delay: 0.05, d: crack(P.h, [[P.gx - 0.02, P.gy - 0.06], [P.gx - 0.2, P.gy - 0.02], [P.gx - 0.34, P.gy - 0.2], [P.gx - 0.52, P.gy - 0.16], [P.gx - 0.7, P.gy - 0.3]]) },
  { on: "payment-service", width: 2.4, delay: 0.08, d: crack(P.h, [[P.gx - 0.02, P.gy - 0.06], [P.gx + 0.18, P.gy - 0.22], [P.gx + 0.26, P.gy - 0.42], [P.gx + 0.46, P.gy - 0.5], [P.gx + 0.52, P.gy - 0.68]]) },
  { on: "payment-service", width: 1.6, delay: 0.16, d: crack(P.h, [[P.gx - 0.04, P.gy + 0.3], [P.gx - 0.24, P.gy + 0.38], [P.gx - 0.38, P.gy + 0.58]]) },
  { on: "payment-service", width: 1.6, delay: 0.16, d: crack(P.h, [[P.gx + 0.18, P.gy - 0.22], [P.gx + 0.42, P.gy - 0.12], [P.gx + 0.68, P.gy - 0.18]]) },
  { on: "plate", width: 2.4, delay: 0.4, d: crack(0, [[P.gx + 0.19, P.gy + 0.72], [P.gx + 0.27, P.gy + 0.98], [P.gx + 0.17, P.gy + 1.16], [P.gx + 0.25, P.gy + 1.44]]) },
  { on: "order-service", width: 2.2, delay: 0.75, d: crack(O.h, [[O.gx + 0.16, O.gy - 0.7], [O.gx + 0.06, O.gy - 0.44], [O.gx + 0.18, O.gy - 0.2], [O.gx - 0.06, O.gy - 0.02], [O.gx - 0.3, O.gy + 0.1], [O.gx - 0.46, O.gy + 0.02], [O.gx - 0.7, O.gy + 0.14]]) },
  { on: "order-service", width: 1.3, delay: 0.95, d: crack(O.h, [[O.gx - 0.06, O.gy - 0.02], [O.gx + 0.1, O.gy + 0.22], [O.gx + 0.04, O.gy + 0.44]]) },
  { on: "plate", width: 1.8, delay: 1.2, d: crack(0, [[O.gx - 0.72, O.gy + 0.24], [O.gx - 0.98, O.gy + 0.3], [O.gx - 1.18, O.gy + 0.2], [O.gx - 1.44, O.gy + 0.28]]) },
  { on: "api-gateway", width: 1.5, delay: 1.5, d: crack(G.h, [[G.gx + 0.7, G.gy + 0.14], [G.gx + 0.44, G.gy + 0.04], [G.gx + 0.28, G.gy + 0.18], [G.gx + 0.04, G.gy + 0.12]]) },
];

/** What each service does, pressed into the top of its tile. Drawn flat, then laid on the plate by the matrix. */
const GLYPH: Record<ServiceId, string> = {
  "api-gateway": "M-15 -5V14H15V-5M-19 -5L-14 -15H14L19 -5ZM-5 14V3H5V14",
  "order-service": "M-12 -17H12V17L6 12L0 17L-6 12L-12 17ZM-6 -8H6M-6 -1H6",
  "payment-service": "M-19 -12H19V13H-19ZM-19 -4H19M-12 6H-2",
  "inventory-service": "M0 -17L16 -8V9L0 18L-16 9V-8ZM-16 -8L0 1L16 -8M0 1V18",
  "db:postgresql": "M-14 -11C-14 -17 14 -17 14 -11S-14 -5 -14 -11V11C-14 17 14 17 14 11V-11M-14 0C-14 6 14 6 14 0",
};

type Look = { top: string; wall: string; edge: string; glyph: string };
const PORCELAIN: Look = { top: "url(#p-top)", wall: "url(#p-wall)", edge: "rgba(255,255,255,.95)", glyph: "rgba(24,16,26,.42)" };
const INK: Look = { top: "url(#p-ink)", wall: "url(#p-ink-wall)", edge: "rgba(255,255,255,.28)", glyph: "rgba(255,255,255,.5)" };
const GHOST: Look = { top: "url(#p-ghost)", wall: "url(#p-ghost-wall)", edge: "rgba(255,255,255,.8)", glyph: "rgba(24,16,26,.24)" };

const MARK: Record<Role, { sign: string; tone: string }> = {
  quiet: { sign: "?", tone: "text-[#5d5865]" }, symptom: { sign: "!", tone: "text-[#9a2318]" }, failing: { sign: "!", tone: "text-[#9a2318]" }, direct: { sign: "!", tone: "text-[#9a2318]" }, cause: { sign: "✕", tone: "text-[#9b1580]" },
  clear: { sign: "–", tone: "text-[#5d5865]" }, missing: { sign: "?", tone: "text-[#7a5200]" }, mended: { sign: "✓", tone: "text-[#1d6b43]" },
};
// Where a label stands, relative to the middle of its tile: beside it, so that it never covers the cracks.
const LABEL: Record<ServiceId, { dx: number; dy: number }> = { "api-gateway": { dx: 0, dy: -84 }, "order-service": { dx: -6, dy: 78 }, "payment-service": { dx: 0, dy: -92 }, "inventory-service": { dx: 0, dy: 74 }, "db:postgresql": { dx: 6, dy: -76 } };

export type Damage = "none" | "broken" | "mended";

/** `play` changes when the order should travel again. The way of the order and the cracks answer only to a person's action. */
export function ShopModel({ roles, damage, selected, play, onSelect }: { roles: Record<ServiceId, Role>; damage: Damage; selected: ServiceId | null; play: number; onSelect: (s: ServiceId) => void }) {
  const root = useRef<HTMLDivElement>(null), coin = useRef<SVGGElement>(null);
  const way = useMemo(() => {
    const stop = (s: ServiceId) => { const t = TILES[s]; return { p: at(t.gx, t.gy, t.h + 5) }; };
    return [stop("api-gateway").p, stop("order-service").p, stop("payment-service").p];
  }, []);

  useEffect(() => {
    const el = coin.current, box = root.current;
    if (!el || !box || !play) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) { box.dataset.arrived = "1"; return; }
    box.dataset.arrived = "0";
    const pos = { t: 0 };
    const put = () => { const i = Math.min(Math.floor(pos.t), way.length - 2), f = pos.t - i, hop = Math.sin(Math.PI * f) * 26, [a, b] = [way[i], way[i + 1]]; el.setAttribute("transform", `translate(${a[0] + (b[0] - a[0]) * f} ${a[1] + (b[1] - a[1]) * f - hop})`); };
    const tl = gsap.timeline();
    tl.set(el, { opacity: 1 }).call(put).to(pos, { t: 1, duration: 0.6, ease: "power2.inOut", onUpdate: put }).to(pos, { t: 2, duration: 0.6, ease: "power2.inOut", onUpdate: put }, "+=0.12")
      .call(() => { box.dataset.arrived = "1"; }).to(el, { opacity: 0, duration: 0.25 }, "+=0.15");
    return () => { tl.kill(); box.dataset.arrived = "1"; el.style.opacity = "0"; };
  }, [play, way]);

  const near = (s: ServiceId) => !selected || PATH[selected].includes(s);

  return (
    <div ref={root} data-damage={damage} data-arrived="1" className="shop-model relative mx-auto w-full" style={{ aspectRatio: `${VW} / ${VH}` }}>
      <svg viewBox={`0 0 ${VW} ${VH}`} className="absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
        <defs>
          <linearGradient id="p-top" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#ffffff" /><stop offset=".55" stopColor="#fbfaf7" /><stop offset="1" stopColor="#ece9e2" /></linearGradient>
          <linearGradient id="p-wall"><stop offset="0" stopColor="#c6c0b6" /><stop offset=".47" stopColor="#d5d0c7" /><stop offset=".55" stopColor="#ebe8e1" /><stop offset="1" stopColor="#ddd9d0" /></linearGradient>
          <linearGradient id="p-ink" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#3b3140" /><stop offset=".45" stopColor="#1b141e" /><stop offset="1" stopColor="#0e0a10" /></linearGradient>
          <linearGradient id="p-ink-wall"><stop offset="0" stopColor="#060407" /><stop offset=".47" stopColor="#0f0a11" /><stop offset=".56" stopColor="#2a2130" /><stop offset="1" stopColor="#191320" /></linearGradient>
          <linearGradient id="p-ghost" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#f3f1ec" /><stop offset="1" stopColor="#e5e2da" /></linearGradient>
          <linearGradient id="p-ghost-wall"><stop offset="0" stopColor="#cfcac0" /><stop offset=".5" stopColor="#dcd8cf" /><stop offset="1" stopColor="#e4e0d8" /></linearGradient>
          <linearGradient id="p-plate" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#fdfcfa" /><stop offset="1" stopColor="#efece5" /></linearGradient>
          <filter id="p-soft" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="7" /></filter>
          <filter id="p-softer" x="-20%" y="-20%" width="140%" height="150%"><feGaussianBlur stdDeviation="18" /></filter>
        </defs>

        <path d={PLATE.foot} transform="translate(0 26)" fill="#4a3f49" opacity=".22" filter="url(#p-softer)" />
        <path d={PLATE.wall} fill="url(#p-wall)" />
        <path d={PLATE.top} fill="url(#p-plate)" stroke="#fff" strokeWidth="1.5" />

        {CALLS.map(([a, b]) => {
          const A = TILES[a], B = TILES[b], len = Math.hypot(B.gx - A.gx, B.gy - A.gy), dx = (B.gx - A.gx) / len, dy = (B.gy - A.gy) / len;
          const from: [number, number] = [A.gx + dx * 0.72, A.gy + dy * 0.72], to: [number, number] = [B.gx - dx * 0.72, B.gy - dy * 0.72], mid: [number, number] = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2];
          const chevron = line([[mid[0] - dx * 0.09 - dy * 0.09, mid[1] - dy * 0.09 + dx * 0.09], [mid[0] + dx * 0.05, mid[1] + dy * 0.05], [mid[0] - dx * 0.09 + dy * 0.09, mid[1] - dy * 0.09 - dx * 0.09]].map(([x, y]) => at(x, y)));
          const on = !!selected && PATH[selected].includes(a) && PATH[selected].includes(b);
          return (
            <g key={`${a}${b}`} opacity={selected && !on ? 0.35 : 1} className="transition-opacity duration-200">
              <path d={line([at(...from), at(...to)])} stroke="#fff" strokeWidth="13" strokeLinecap="round" transform="translate(0 1.5)" />
              <path d={line([at(...from), at(...to)])} stroke="#d9d4ca" strokeWidth="11" strokeLinecap="round" />
              <path d={chevron} fill="none" stroke={on ? "#9b1580" : "#6b6570"} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
            </g>
          );
        })}
        {CRACKS.filter((c) => c.on === "plate").map((c) => <Crack key={c.d} c={c} dark={false} />)}

        {ORDER.map((s) => {
          const t = TILES[s], shape = SHAPES[s], role = roles[s], look = role === "cause" ? INK : role === "missing" ? GHOST : PORCELAIN, [cx, cy] = at(t.gx, t.gy, t.h);
          return (
            <g key={s} opacity={near(s) ? 1 : 0.55} className="transition-opacity duration-200">
              <path d={shape.foot} transform="translate(-4 10)" fill="#3b2f3a" opacity={selected === s ? 0.3 : 0.24} filter="url(#p-soft)" />
              <g onClick={() => onSelect(s)} className={`shop-tile cursor-pointer ${selected === s ? "is-up" : ""}`}>
                <path d={shape.wall} fill={look.wall} />
                <path d={shape.top} fill={look.top} stroke={look.edge} strokeWidth="1.6" strokeDasharray={role === "missing" ? "5 5" : undefined} />
                <path d={GLYPH[s]} transform={`matrix(.866 .5 -.866 .5 ${cx} ${cy}) scale(1.35)`} fill="none" stroke={look.glyph} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
                {CRACKS.filter((c) => c.on === s).map((c) => <Crack key={c.d} c={c} dark={role === "cause"} />)}
              </g>
            </g>
          );
        })}
        <g ref={coin} opacity="0"><ellipse cx="0" cy="9" rx="13" ry="6.5" fill="#3b2f3a" opacity=".3" /><path d="M-13 0V5A13 6.5 0 0 0 13 5V0Z" fill="#9b1580" /><ellipse rx="13" ry="6.5" fill="#e048c4" stroke="#fff" strokeWidth="1.2" /></g>
      </svg>

      <ul aria-label="Services of the example shop. Select one to see what is known about it" className="absolute inset-0">
        {SERVICES.map((s) => {
          const t = TILES[s], [cx, cy] = at(t.gx, t.gy, t.h), l = LABEL[s], m = MARK[roles[s]];
          return (
            <li key={s} className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: `${((cx + l.dx) / VW) * 100}%`, top: `${((cy + l.dy) / VH) * 100}%` }}>
              <button type="button" onClick={() => onSelect(s)} aria-pressed={selected === s} className="shop-label">
                <span className="block whitespace-nowrap font-display text-[clamp(.7rem,1.05vw,.9rem)] leading-tight tracking-normal">{s}</span>
                <span className={`flex items-center gap-1 whitespace-nowrap text-[clamp(.72rem,.92vw,.78rem)] font-semibold leading-tight sm:mt-0.5 ${m.tone}`}><span aria-hidden="true">{m.sign}</span><span className="max-sm:sr-only">{ROLE_WORD[roles[s]]}</span></span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Crack({ c, dark }: { c: (typeof CRACKS)[number]; dark: boolean }) {
  return (
    <g className="shop-crack" style={{ ["--wait" as string]: `${c.delay}s`, ["--w" as string]: c.width }}>
      <path pathLength={1} d={c.d} className="gap" stroke={dark ? "#050305" : "#2a1726"} strokeWidth={c.width + 1.4} />
      <path pathLength={1} d={c.d} className="seam" strokeWidth={Math.max(1, c.width * 0.62)} />
    </g>
  );
}
