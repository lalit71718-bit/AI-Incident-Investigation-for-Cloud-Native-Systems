"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { Tone } from "@/lib/workbenchView";
import type { makeApi } from "@/lib/api";
import { Picker } from "./app/Picker";
import { ServiceMap, type ServiceMapData } from "./ServiceMap";
import { Card, Go } from "./workbench/ui";

type Kind = "visitors" | "website" | "service" | "database" | "queue" | "other";
type Part = { id: string; name?: string; kind: Kind; state: "trouble" | "ok" | "quiet"; short: string; text: string; requests: number; last: string | null };
type Place = { environment: string; source: string };
export type LiveMapData = {
  at: string; nodes: Part[]; edges: { from: string; to: string; calls: number; errors: number; ms: number | null; bad: boolean }[]; deepest: string[]; incidentId: string | null;
  shortened: boolean; place: Place | null; places: Place[]; data: "none" | "arriving" | "stopped"; traces: boolean;
};

const KIND: Record<Kind, string> = { visitors: "From outside", website: "Website", service: "Service", database: "Database", queue: "Queue", other: "External" };
const ABOUT: Partial<Record<Kind, string>> = { database: "A database. It sends no data itself, so this is what the services that use it see.", queue: "A queue between services. This is what the services that use it see.", other: "It sends no data to AEGIS, so this is what the services that call it see." };
const PRODUCT: Record<string, string> = { postgresql: "PostgreSQL", mongodb: "MongoDB", mysql: "MySQL", mariadb: "MariaDB", redis: "Redis", mssql: "SQL Server", "microsoft.sql_server": "SQL Server", oracle: "Oracle", "oracle.db": "Oracle", sqlite: "SQLite", elasticsearch: "Elasticsearch", dynamodb: "DynamoDB", "aws.dynamodb": "DynamoDB", cassandra: "Cassandra", kafka: "Kafka", rabbitmq: "RabbitMQ" };
const and = (all: string[]) => all.map((s, i) => <span key={s}>{i > 0 && (i === all.length - 1 ? " and " : ", ")}<b>{s}</b></span>);
const clock = (at: string) => `${new Date(at).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "UTC" })} UTC`; // like every other time in the workbench
const idOf = (p: Place) => `${p.environment}|${p.source}`;

/** The name of a part on the map. Two parts never get the same one. */
function namesOf(nodes: Part[]) {
  const names = new Map<string, string>(), used = new Set(nodes.filter((n) => n.kind === "service").map((n) => n.id));
  for (const n of nodes) {
    const raw = n.id.replace(/^(db|queue):/, "");
    let name = n.kind === "service" ? n.id : n.kind === "visitors" ? "Visitors" : n.name ?? PRODUCT[raw] ?? raw;
    if (n.kind !== "service" && used.has(name)) name = `${name} (${KIND[n.kind].toLowerCase()})`;
    for (let i = 2, first = name; n.kind !== "service" && used.has(name); i++) name = `${first} ${i}`;
    used.add(name);
    names.set(n.id, name);
  }
  return names;
}

function drawn(d: LiveMapData, names: Map<string, string>): ServiceMapData {
  const name = (id: string) => names.get(id) ?? id, first = new Set(d.deepest);
  return {
    source: "measured", deepest: d.deepest.map(name),
    nodes: d.nodes.map((n) => {
      const tone: Tone = n.state === "trouble" ? (first.has(n.id) ? "cause" : "direct") : n.state === "ok" ? "ok" : "unknown";
      return { service: name(n.id), status: n.state === "trouble" ? "trouble" : n.state === "ok" ? "ok" : "no-data", reasons: [], evidence: [], changed: false, tone, role: n.kind === "visitors" ? KIND.visitors : `${first.has(n.id) ? "Look here" : KIND[n.kind]} · ${n.short}` };
    }),
    edges: d.edges.map((e) => ({ from: name(e.from), to: name(e.to), calls: e.calls, errors: e.errors, maxMs: e.ms, bad: e.bad, note: e.to.startsWith("website:") ? "Checked once a minute" : undefined })),
  };
}

/** The company's whole platform as it is now, whatever it consists of. It draws itself from the data that arrives. */
export function LiveMap({ api, incidentHref }: { api: ReturnType<typeof makeApi>; incidentHref: (id: string) => string }) {
  const [place, setPlace] = useState(""), [d, setD] = useState<LiveMapData | null>(null), [error, setError] = useState("");
  const load = useCallback(() => {
    const [environment, source] = place.split("|");
    return api.get(`/api/telemetry/map${place ? `?${new URLSearchParams({ environment, source })}` : ""}`) as Promise<LiveMapData>;
  }, [api, place]);
  useEffect(() => {
    let current = true;
    const next = () => load().then((x) => { if (current) { setD(x); setError(""); } }, (e) => current && setError((e as Error).message));
    next();
    const t = setInterval(() => { if (!document.hidden) next(); }, 20_000);
    return () => { current = false; clearInterval(t); };
  }, [load]);
  const names = useMemo(() => namesOf(d?.nodes ?? []), [d]);
  const map = useMemo(() => d && drawn(d, names), [d, names]);

  if (!d || !map) return <Card title="Your platform now"><p role={error ? "alert" : "status"} className="text-[15px]">{error || "Loading the map…"}</p></Card>;
  const said = (ids: string[]) => and(ids.map((id) => names.get(id) ?? id));
  const also = d.nodes.filter((n) => n.state === "trouble" && !d.deepest.includes(n.id)).map((n) => n.id);
  const setup = <Go to="/start">Open the set-up</Go>;
  return (
    <Card id="live-map" title="Your platform now" note="Every part that AEGIS can see, and how it is doing. The map draws itself from your data, for any kind of platform."
      action={d.places.length > 1 && d.place ? <Picker label="Environment" value={idOf(d.place)} onPick={setPlace} className="w-60" groups={[{ items: d.places.map((p) => ({ id: idOf(p), label: `${p.environment}${p.source === "live" ? "" : " (demo)"}` })) }]} /> : undefined}>
      {!d.nodes.length ? (
        <div className="text-[15px] leading-relaxed"><p><b>AEGIS does not know your platform yet.</b> Add your website and connect your app. Then your services, databases and other parts appear here by themselves.</p><div className="mt-4">{setup}</div></div>
      ) : <>
        <div role="status">
          <p className="font-display max-w-[44ch] text-[1.375rem] leading-snug [&_b]:font-bold">
            {d.deepest.length ? <>{said(d.deepest)} {d.deepest.length > 1 ? "have" : "has"} trouble. Look there first.</> : d.data === "stopped" ? "No data arrives from your app at the moment." : d.data === "none" ? "AEGIS sees only your website." : "Everything that AEGIS sees is working."}
          </p>
          {also.length > 0 && <p className="mt-1.5 text-[15px] text-ui-ink2">Also in trouble, perhaps because of it: {said(also)}.</p>}
        </div>
        {d.incidentId && <div className="mt-3"><Go to={incidentHref(d.incidentId)}>Open the incident</Go></div>}
        {d.data === "none" && <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 text-[15px]"><p className="max-w-[62ch] leading-relaxed text-ui-ink2">Connect your app, and its services, databases and other parts appear here by themselves.</p>{setup}</div>}
        {d.data !== "none" && !d.traces && <p className="mt-3 max-w-[68ch] text-[15px] leading-relaxed text-ui-ink2">Your app sends no traces, so AEGIS cannot see who calls whom. That is why there are no arrows.</p>}
        <div className="mt-5"><ServiceMap map={map} items={[]} hasResult all legend="Arrows show the way of a request. A red arrow means that many requests fail there. The numbers are from the last 5 minutes. Select a part for details." details={(name) => {
          const n = d.nodes.find((x) => names.get(x.id) === name);
          return n ? <><p className="text-lg font-bold">{name}</p><p className="mt-1">{n.text}</p>{ABOUT[n.kind] && <p className="mt-2 text-ui-ink2">{ABOUT[n.kind]}</p>}{n.state !== "ok" && n.last && <p className="mt-2 text-ui-ink2">Last seen at {clock(n.last)}.</p>}</> : <p>This part is no longer on the map.</p>;
        }} /></div>
        {d.shortened && <p className="mt-3 text-sm text-ui-ink2">There is very much data. The map uses the newest part of it.</p>}
        <p className="mt-3 text-[13px] text-ui-ink2">{error ? `Not up to date: ${error}` : `Updated at ${clock(d.at)}. A new part appears after its first request and stays for 30 minutes after its last one.`}</p>
      </>}
    </Card>
  );
}
