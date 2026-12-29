"use client";

import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import type { Tone } from "@/lib/workbenchView";
import { Table } from "./workbench/ui";

type Node = { service: string; status: "trouble" | "ok" | "no-data"; reasons: string[]; evidence: string[]; changed: boolean; role?: string; tone?: Tone }; // role and tone: the impact found in stored telemetry
type Edge = { from: string; to: string; calls: number; errors: number; maxMs: number | null; evidence?: string[]; bad?: boolean; note?: string }; // bad: enough calls failed to call it trouble; without it every failed call counts
export type ServiceMapData = { source: "measured" | "inferred" | "none"; nodes: Node[]; edges: Edge[]; deepest: string[] };
type Item = { id: string; kind: string; service: string; ts: string; text: string; value?: number };

// Never by colour alone: every box also carries its label.
const LOOK: Record<Tone, { fill: string; stroke: string; dash?: string; dark?: boolean }> = {
  cause: { fill: "var(--color-ui-brand)", stroke: "#9b1580", dark: true }, direct: { fill: "var(--color-error-muted)", stroke: "var(--color-text-error)" }, indirect: { fill: "var(--ui-bad-soft)", stroke: "var(--color-text-error)" }, possible: { fill: "var(--color-background-popover)", stroke: "var(--color-text-error)", dash: "5 4" },
  separate: { fill: "var(--color-background-popover)", stroke: "var(--color-text-primary)", dash: "2 3" }, ok: { fill: "var(--color-background-popover)", stroke: "var(--color-border-control)" }, unknown: { fill: "var(--color-background-surface)", stroke: "var(--color-icon-secondary)", dash: "5 4" },
};
const broken = (e: Edge) => e.bad ?? e.errors > 0;
const W = 168, H = 66, GAP_X = 58, GAP_Y = 34;

// Columns run from callers (left) to the services they call (right). The pass limit keeps call cycles from looping forever.
function layout(nodes: Node[], edges: Edge[]) {
  const depth = new Map(nodes.map((n) => [n.service, 0]));
  for (let pass = 0; pass < Math.min(nodes.length, 8); pass++) {
    let moved = false;
    for (const e of edges) {
      const d = Math.min((depth.get(e.from) ?? 0) + 1, 7);
      if (d > (depth.get(e.to) ?? 0)) { depth.set(e.to, d); moved = true; }
    }
    if (!moved) break;
  }
  const levels = [...new Set(depth.values())].sort((a, b) => a - b);
  const columns = levels.map((l) => nodes.filter((n) => depth.get(n.service) === l));
  for (let i = 1; i < columns.length; i++) { // below the services that call them, so that arrows cross as little as possible
    const row = new Map(columns.slice(0, i).flatMap((c) => c.map((n, y) => [n.service, y - (c.length - 1) / 2] as const)));
    const at = (n: Node) => { const from = edges.filter((e) => e.to === n.service && row.has(e.from)).map((e) => row.get(e.from)!); return from.length ? from.reduce((x, y) => x + y, 0) / from.length : 0; };
    columns[i].sort((x, y) => at(x) - at(y));
  }
  // Calls that skip a column are drawn over the top of the boxes, each on its own lane, so they never hide behind a service.
  const column = new Map(levels.map((l, i) => [l, i]));
  const colOf = (s: string) => column.get(depth.get(s) ?? 0) ?? 0;
  const lanes = new Map(edges.filter((e) => colOf(e.to) - colOf(e.from) !== 1).map((e, i) => [`${e.from}>${e.to}`, i]));
  const head = lanes.size ? 14 + lanes.size * 12 : 0;
  const tallest = Math.max(1, ...columns.map((c) => c.length));
  const pos = new Map<string, { x: number; y: number }>();
  columns.forEach((c, x) => {
    const top = ((tallest - c.length) * (H + GAP_Y)) / 2;
    c.forEach((n, y) => pos.set(n.service, { x: 8 + x * (W + GAP_X), y: 8 + head + top + y * (H + GAP_Y) }));
  });
  return { pos, lanes, head, width: columns.length * (W + GAP_X) - GAP_X + 16, height: tallest * (H + GAP_Y) - GAP_Y + 22 + head };
}

/** `details` and `cite` are given for stored telemetry: what is known about the selected service, and links to saved evidence. `all` also draws parts without an arrow. */
export function ServiceMap({ map, diagnosed, items, hasResult, details, cite, all, legend }: { map?: ServiceMapData; diagnosed?: string; items: Item[]; hasResult: boolean; details?: (service: string) => ReactNode; cite?: (ids: string[]) => ReactNode; all?: boolean; legend?: string }) {
  const [picked, setPicked] = useState<string | null>(null);
  const mark = `arrow${useId().replace(/[^a-zA-Z0-9]/g, "")}`; // two maps can stand on one page
  const linked = useMemo(() => new Set((map?.edges ?? []).flatMap((e) => [e.from, e.to])), [map]);
  const drawn = useMemo(() => (map?.nodes ?? []).filter((n) => all || linked.has(n.service)), [map, linked, all]);
  const { pos, lanes, head, width, height } = useMemo(() => layout(drawn, map?.edges ?? []), [drawn, map]);
  const loose = all ? [] : (map?.nodes ?? []).filter((n) => !linked.has(n.service));
  const box = useRef<HTMLDivElement>(null);
  const main = useMemo(() => drawn.find((n) => n.tone === "cause") ?? drawn.find((n) => map?.deepest.includes(n.service)), [drawn, map]);
  const shown = useRef(""); // a map that loads again must not move under the finger
  useEffect(() => { // on a phone the map is wider than the screen: start at the cause, not at the first caller
    const p = main && pos.get(main.service), el = box.current;
    const drawing = el?.querySelector("svg");
    if (main?.service === shown.current) return;
    shown.current = main?.service ?? "";
    if (el && p && drawing && el.scrollWidth > el.clientWidth) el.scrollLeft = ((p.x + W / 2) * drawing.getBoundingClientRect().width) / width - el.clientWidth / 2;
  }, [main, pos, width]);
  const node = map?.nodes.find((n) => n.service === picked);

  return (
    <>
      {!hasResult && <p className="mt-2 text-sm text-ui-ink2">Press “Find the cause” to see which services work together and where it breaks.</p>}
      {hasResult && !map && <p className="mt-2 text-sm text-ui-ink2">The service map needs the AEGIS backend.</p>}
      {map && map.edges.length === 0 && !all && <p className="mt-2 text-sm text-ui-ink2">This incident has no information about which service called which, so no map can be drawn.</p>}
      {map && (map.edges.length > 0 || all) && (
        <>
          <p className={details || !map.edges.length ? "hidden" : "text-[15px] leading-relaxed"}>
            {details ? null : map.source === "inferred" ? (
              <>This incident was collected before service calls were recorded. These links come from request names only, so some are missing.</>
            ) : map.deepest.length > 0 ? (
              <>The trouble goes as deep as <b>{map.deepest.join(", ")}</b>: problems show there, but not in anything it calls. This is a hint, not a diagnosis.</>
            ) : (
              <>No single end point of the trouble stands out.</>
            )}
          </p>
          <div className="mt-4 grid gap-4">
          <div className="min-w-0">
          <div ref={box} className="overflow-x-auto rounded-xl border border-ui-line bg-ui-well p-3 [&_svg]:my-4" tabIndex={0} role="group" aria-label="Service map, scrolls sideways">
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="mx-auto block" style={{ width: "100%", height: "auto", minWidth: Math.round(width * 0.8), maxWidth: Math.round(width * 1.25) }}>
              <defs>
                {[["ok", "var(--color-icon-secondary)"], ["bad", "var(--color-text-error)"]].map(([id, fill]) => (
                  <marker key={id} id={`${mark}-${id}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M0 0L8 4L0 8z" fill={fill} /></marker>
                ))}
              </defs>
              {map.edges.map((e) => {
                const a = pos.get(e.from), b = pos.get(e.to);
                if (!a || !b) return null;
                const lane = lanes.get(`${e.from}>${e.to}`);
                const x1 = a.x + W, x2 = b.x, y1 = a.y + H / 2, y2 = b.y + H / 2, mid = (x1 + x2) / 2;
                const ly = head - 4 - (lane ?? 0) * 12, l = x1 + 34 + (lane ?? 0) * 6, r = x2 - 34 - (lane ?? 0) * 6, dir = r >= l ? 14 : -14;
                const route = lane === undefined
                  ? `M${x1} ${y1}C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`
                  : `M${x1} ${y1 - 10}Q${l} ${y1 - 10} ${l} ${y1 - 24}V${ly + 14}Q${l} ${ly} ${l + dir} ${ly}H${r - dir}Q${r} ${ly} ${r} ${ly + 14}V${y2 - 24}Q${r} ${y2 - 10} ${x2} ${y2 - 10}`;
                const red = broken(e), dim = picked && e.from !== picked && e.to !== picked;
                return (
                  <g key={`${e.from}>${e.to}`} opacity={dim ? 0.2 : 1}>
                    <path d={route} fill="none" stroke={red ? "var(--color-text-error)" : "var(--color-icon-secondary)"} strokeWidth={red ? 2.5 : 1.25} markerEnd={`url(#${mark}-${red ? "bad" : "ok"})`}>
                      <title>{e.note ? `${e.to}: ${e.note}` : `${e.from} calls ${e.to}: ${e.calls} calls, ${e.errors} failed`}</title>
                    </path>
                  </g>
                );
              })}
              {drawn.map((n) => {
                const p = pos.get(n.service)!;
                const bad = n.status === "trouble", look = n.tone && LOOK[n.tone], deep = look ? !!look.dark : map.deepest.includes(n.service);
                const word = n.role ?? (deep ? "Deepest trouble" : bad ? "Trouble" : n.status === "ok" ? "No trouble seen" : "No data");
                return (
                  <g
                    key={n.service}
                    role="button"
                    tabIndex={0}
                    aria-pressed={picked === n.service}
                    aria-label={n.role ? `${n.service}: ${n.role}` : `${n.service}: ${bad ? `trouble, ${n.reasons.join(", ")}` : n.status === "ok" ? "no sign of trouble" : "no telemetry"}`}
                    onClick={() => setPicked(picked === n.service ? null : n.service)}
                    onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); setPicked(picked === n.service ? null : n.service); } }}
                    className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-[4]"
                  >
                    <rect x={p.x} y={p.y + 5} width={W} height={H} rx={14} fill={deep ? "var(--color-border)" : "var(--color-border)"} aria-hidden="true" />
                    <rect x={p.x} y={p.y} width={W} height={H} rx={14} fill={look?.fill ?? (deep ? "var(--color-ui-brand)" : bad ? "var(--ui-bad-soft)" : "var(--color-background-popover)")} stroke={picked === n.service ? "var(--focus-outline-color)" : look?.stroke ?? (bad ? "var(--color-text-error)" : "var(--color-border-control)")} strokeWidth={picked === n.service ? 3 : 1.5} strokeDasharray={look ? look.dash : n.status === "no-data" ? "5 4" : undefined} />
                    <text x={p.x + 12} y={p.y + 27} fontSize={14} fontWeight={700} fill={deep ? "#17131a" : "var(--color-text-primary)"}>{n.service.length > 20 ? `${n.service.slice(0, 19)}…` : n.service}</text>
                    <text x={p.x + 12} y={p.y + 46} fontSize={12} fill={deep ? "#17131a" : "var(--color-text-secondary)"}>{word}{n.changed ? " · changed" : ""}</text>
                  </g>
                );
              })}
            </svg>
          </div>
          <p className="mt-2 text-[13px] text-ui-ink2">{legend ?? <>An arrow points from a service to the one it calls. Red arrows had failed calls.{map.source === "measured" ? details ? " Every call is proven by traces." : " The calls were recorded with the incident." : " The calls are inferred and incomplete."} Select a service for details.</>}<span className="sm:hidden"> Move the map sideways to see everything.</span></p>
          </div>
          <div className="min-w-0">
          {!node && (
            <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 rounded-xl border border-dashed border-ui-line2 px-5 py-4 text-[15px]">
              <p className="min-w-0 leading-relaxed"><b>{all ? "How is a part doing?" : "Ask a service."}</b> <span className="text-ui-ink2">{all ? "Select it in the map. What AEGIS knows about it appears here." : "Select one in the map. What is known about it appears here, with the proof behind it."}</span></p>
              {main && <button type="button" onClick={() => setPicked(main.service)} className="btn-secondary text-sm">Why {main.service}?</button>}
            </div>
          )}
          {node && <div className="flex items-center justify-between gap-3 rounded-t-xl border border-b-0 border-ui-line bg-ui-field px-5 pt-3"><span className="text-[13px] font-semibold text-ui-ink2">{all ? "Selected part" : "Selected service"}</span><button type="button" onClick={() => setPicked(null)} className="btn-quiet px-1 text-sm">Close</button></div>}
          {node && details && <div className="rounded-b-xl border border-t-0 border-ui-line bg-ui-field px-5 pb-5 pt-1 text-[15px] leading-relaxed" role="status">{details(node.service)}</div>}
          {node && !details && (
            <div className="rounded-b-xl border border-t-0 border-ui-line bg-ui-field px-4 pb-4 text-sm leading-relaxed" role="status">
              <p className="font-bold">{node.service}{node.service === diagnosed ? " (the selected diagnosis)" : ""}</p>
              <p className="mt-1">{node.reasons.length ? `Signs of trouble: ${node.reasons.join(", ")}.` : node.status === "ok" ? "No sign of trouble in its data." : "This service sent no data."}</p>
              {node.evidence.length > 0 && (
                <ul className="font-mono-ui mt-2 space-y-1 text-xs">
                  {node.evidence.map((id) => items.find((i) => i.id === id)).map((i) => i && <li key={i.id} className="break-words"><b>{i.id}</b> [{i.kind}] {i.text}{i.value !== undefined ? ` = ${i.value}` : ""}</li>)}
                </ul>
              )}
            </div>
          )}
          </div>
          </div>
          {map.edges.length > 0 && <details className="mt-5 border-t border-ui-line pt-4" open={!all}>
            <summary className="w-fit cursor-pointer text-[15px] font-semibold">All calls</summary>
            <div className="mt-3 overflow-hidden rounded-xl border border-ui-line"><Table label="All calls" head={["Caller", "Calls", "How often", "Failed", cite ? "Proof" : "Slowest"]} min="36rem">
              {map.edges.map((e) => <tr key={`${e.from}>${e.to}`}><th scope="row">{e.from}</th><td>{e.to}</td><td className="figure">{e.note ?? e.calls.toLocaleString("en")}</td><td className={`figure ${broken(e) ? "font-semibold text-ui-bad" : ""}`}>{e.note ? (e.bad ? "Yes" : "No") : e.errors.toLocaleString("en")}{e.errors > 0 && e.calls > 0 && ` (${Math.round((e.errors / e.calls) * 100)}%)`}</td><td>{cite ? cite(e.evidence ?? []) : e.maxMs == null ? "Not known" : `${e.maxMs} ms`}</td></tr>)}
            </Table></div>
          </details>}
          {loose.length > 0 && <p className="mt-3 text-sm text-ui-ink2">Not linked to any recorded call: {loose.map((n) => n.service).join(", ")}.</p>}
        </>
      )}
    </>
  );
}
