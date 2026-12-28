"use client";

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Tone } from "@/lib/workbenchView";

type Node = { service: string; status: "trouble" | "ok" | "no-data"; reasons: string[]; evidence: string[]; changed: boolean; role?: string; tone?: Tone }; // role and tone: the impact found in stored telemetry
type Edge = { from: string; to: string; calls: number; errors: number; maxMs: number | null; evidence?: string[] };
export type ServiceMapData = { source: "measured" | "inferred" | "none"; nodes: Node[]; edges: Edge[]; deepest: string[] };
type Item = { id: string; kind: string; service: string; ts: string; text: string; value?: number };

// Never by colour alone: every box also carries its label.
const LOOK: Record<Tone, { fill: string; stroke: string; dash?: string; dark?: boolean }> = {
  cause: { fill: "#050505", stroke: "#050505", dark: true }, direct: { fill: "#f1b3e1", stroke: "#b3207f" }, indirect: { fill: "#f6d3ec", stroke: "#b3207f" }, possible: { fill: "#fffdf6", stroke: "#b3207f", dash: "5 4" },
  separate: { fill: "#fffdf6", stroke: "#050505", dash: "2 3" }, ok: { fill: "#fffdf6", stroke: "#b9b4a6" }, unknown: { fill: "#ece8dc", stroke: "#77736a", dash: "5 4" },
};
const W = 172, H = 56, GAP_X = 96, GAP_Y = 22;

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
  return { pos, lanes, head, width: columns.length * (W + GAP_X) - GAP_X + 16, height: tallest * (H + GAP_Y) - GAP_Y + 16 + head };
}

/** `details` and `cite` are given for stored telemetry: what is known about the selected service, and links to saved evidence. */
export function ServiceMap({ map, diagnosed, items, hasResult, details, cite }: { map?: ServiceMapData; diagnosed?: string; items: Item[]; hasResult: boolean; details?: (service: string) => ReactNode; cite?: (ids: string[]) => ReactNode }) {
  const [picked, setPicked] = useState<string | null>(null);
  const linked = useMemo(() => new Set((map?.edges ?? []).flatMap((e) => [e.from, e.to])), [map]);
  const drawn = useMemo(() => (map?.nodes ?? []).filter((n) => linked.has(n.service)), [map, linked]);
  const { pos, lanes, head, width, height } = useMemo(() => layout(drawn, map?.edges ?? []), [drawn, map]);
  const loose = (map?.nodes ?? []).filter((n) => !linked.has(n.service));
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { // on a phone the map is wider than the screen: start at the cause, not at the first caller
    const main = drawn.find((n) => n.tone === "cause") ?? drawn.find((n) => map?.deepest.includes(n.service));
    const p = main && pos.get(main.service), el = box.current;
    if (el && p && el.scrollWidth > el.clientWidth) el.scrollLeft = p.x + W / 2 - el.clientWidth / 2;
  }, [drawn, map, pos]);
  const node = map?.nodes.find((n) => n.service === picked);

  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="panel-header font-display text-xl">Service map</h2>
        {map && map.source !== "none" && <span className="badge">{map.source === "measured" ? details ? "CALLS PROVEN BY TRACES" : "CALLS RECORDED WITH THE INCIDENT" : "CALLS INFERRED · INCOMPLETE"}</span>}
      </div>
      {!hasResult && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">Run an investigation to see which services call each other and where the failures are.</p>}
      {hasResult && !map && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">The service map needs the AEGIS backend.</p>}
      {map && map.edges.length === 0 && <p className="mt-2 text-sm text-[rgba(5,5,5,0.68)]">This incident has no information about which service called which, so no map can be drawn.</p>}
      {map && map.edges.length > 0 && (
        <>
          <p className="mt-2 text-sm">
            {details ? <>The labels show what the stored requests prove. Failures travel from the called service back to its callers.</> : map.source === "inferred" ? (
              <>This incident was collected before service calls were recorded. These links come from request names only, so some are missing.</>
            ) : map.deepest.length > 0 ? (
              <>The trouble goes as deep as <b>{map.deepest.join(", ")}</b>: problems show there, but not in anything it calls. This is a hint, not a diagnosis.</>
            ) : (
              <>No single end point of the trouble stands out.</>
            )}
          </p>
          <div ref={box} className="mt-4 overflow-x-auto rounded-2xl border border-[rgba(5,5,5,0.09)] bg-[#f7f5ee] p-2" tabIndex={0} role="group" aria-label="Service map, scrolls sideways">
            <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} className="mx-auto block">
              <defs>
                {[["ok", "#77736a"], ["bad", "#b3207f"]].map(([id, fill]) => (
                  <marker key={id} id={`arrow-${id}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse" markerUnits="userSpaceOnUse"><path d="M0 0L8 4L0 8z" fill={fill} /></marker>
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
                const dim = picked && e.from !== picked && e.to !== picked;
                return (
                  <g key={`${e.from}>${e.to}`} opacity={dim ? 0.2 : 1}>
                    <path d={route} fill="none" stroke={e.errors ? "#b3207f" : "#77736a"} strokeWidth={e.errors ? 2.5 : 1.25} markerEnd={`url(#arrow-${e.errors ? "bad" : "ok"})`}>
                      <title>{`${e.from} calls ${e.to}: ${e.calls} calls, ${e.errors} failed`}</title>
                    </path>
                  </g>
                );
              })}
              {drawn.map((n) => {
                const p = pos.get(n.service)!;
                const bad = n.status === "trouble", look = n.tone && LOOK[n.tone], deep = look ? !!look.dark : map.deepest.includes(n.service);
                const word = n.role ?? (deep ? "Deepest trouble" : bad ? "Trouble" : n.status === "ok" ? "No trouble seen" : "No telemetry");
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
                    <rect x={p.x} y={p.y} width={W} height={H} rx={14} fill={look?.fill ?? (deep ? "#050505" : bad ? "#f6d3ec" : "#fffdf6")} stroke={picked === n.service ? "#e048c4" : look?.stroke ?? (bad ? "#b3207f" : "#b9b4a6")} strokeWidth={picked === n.service ? 3 : 1.5} strokeDasharray={look ? look.dash : n.status === "no-data" ? "5 4" : undefined} />
                    <text x={p.x + 14} y={p.y + 24} fontSize={13} fontWeight={700} fill={deep ? "#ece8dc" : "#050505"}>{n.service.length > 20 ? `${n.service.slice(0, 19)}…` : n.service}</text>
                    <text x={p.x + 14} y={p.y + 42} fontSize={11} fill={deep ? "#ece8dc" : "#4a4740"}>{word}{n.changed ? " · changed" : ""}</text>
                  </g>
                );
              })}
            </svg>
          </div>
          <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Arrows point from the caller to the service it calls. Thick pink arrows had failed calls. Select a service for details.<span className="sm:hidden"> Move the map sideways to see every service.</span></p>
          {node && details && <div className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.09)] p-4 text-sm" role="status">{details(node.service)}</div>}
          {node && !details && (
            <div className="mt-3 rounded-2xl border border-[rgba(5,5,5,0.09)] p-4 text-sm" role="status">
              <p className="font-bold">{node.service}{node.service === diagnosed ? " (the selected diagnosis)" : ""}</p>
              <p className="mt-1">{node.reasons.length ? `Signs of trouble: ${node.reasons.join(", ")}.` : node.status === "ok" ? "No sign of trouble in its telemetry." : "No telemetry was collected from this service."}</p>
              {node.evidence.length > 0 && (
                <ul className="font-mono-ui mt-2 space-y-1 text-xs">
                  {node.evidence.map((id) => items.find((i) => i.id === id)).map((i) => i && <li key={i.id} className="break-words"><b>{i.id}</b> [{i.kind}] {i.text}{i.value !== undefined ? ` = ${i.value}` : ""}</li>)}
                </ul>
              )}
            </div>
          )}
          <details className="mt-3 text-xs">
            <summary className="cursor-pointer font-semibold">All calls as a table</summary>
            <div className="overflow-x-auto"><table className="font-mono-ui mt-2 w-full max-w-2xl text-left">
              <thead><tr><th scope="col" className="p-1">Caller</th><th scope="col" className="p-1">Called</th><th scope="col" className="p-1">Calls</th><th scope="col" className="p-1">Failed</th><th scope="col" className="p-1">{cite ? "Evidence" : "Slowest"}</th></tr></thead>
              <tbody>{map.edges.map((e) => <tr key={`${e.from}>${e.to}`}><td className="p-1">{e.from}</td><td className="p-1">{e.to}</td><td className="p-1">{e.calls}</td><td className="p-1">{e.errors}</td><td className="p-1">{cite ? cite(e.evidence ?? []) : e.maxMs == null ? "n/a" : `${e.maxMs} ms`}</td></tr>)}</tbody>
            </table></div>
          </details>
          {loose.length > 0 && <p className="mt-2 text-xs text-[rgba(5,5,5,0.68)]">Not linked to any recorded call: {loose.map((n) => n.service).join(", ")}.</p>}
        </>
      )}
    </>
  );
}
