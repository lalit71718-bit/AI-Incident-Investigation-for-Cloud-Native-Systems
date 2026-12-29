"use client";

import { mapOf, type Analysis } from "@/lib/workbenchView";
import { LiveMap } from "../LiveMap";
import { ImpactList } from "../IncidentTimeline";
import { Cite } from "../SavedEvidence";
import { ServiceMap } from "../ServiceMap";
import { useWorkbench } from "./state";
import { Card, Empty, Pill, short } from "./ui";

const names = (all: string[]) => all.map((s, i) => <span key={s}>{i > 0 && (i === all.length - 1 ? " and " : ", ")}<b>{s}</b></span>);

/** The map in one sentence, from the labels that the investigation gave to the services. */
function InShort({ a }: { a: Analysis }) {
  const of = (label: string) => a.impact.filter((i) => i.label === label).map((i) => i.service);
  const cause = of("suspected cause"), hit = [...of("direct"), ...of("indirect")], fine = of("no observed fault");
  return <p className="font-display max-w-[44ch] text-[1.375rem] leading-snug [&_b]:font-bold">
    {!cause.length ? <span>{a.answer === "no fault found" ? "Nothing inside the system was found to be broken." : "No service stands out as the start of the failure."}</span> : <>The failure probably starts in {names(cause)}{hit.length > 0 ? <> and travels back to {names(hit)}.</> : "."}</>}
    {fine.length > 0 && <span className="mt-1.5 block text-[15px] font-normal tracking-normal text-ui-ink2" style={{ fontFamily: "var(--font-sans)" }}>No fault was observed in {names(fine)}.</span>}
  </p>;
}

function IncidentMap() {
  const { analysis, result, sel, hyp, opening, loading } = useWorkbench();
  if (!result) return <Empty title={opening || loading ? "Loading the map…" : "No map yet"}>{!opening && !loading && "Press “Find the cause” to see which services work together and where it breaks."}</Empty>;
  return (
    <div id="service-map" className="grid gap-4">
      {analysis ? <>
        <Card aria-label="The map in short"><InShort a={analysis} />
          <div className="mt-5"><ServiceMap key={result.investigationId} map={mapOf(analysis)} items={[]} hasResult cite={(ids) => <Cite ids={ids} />} details={(name) => {
            const i = analysis.impact.find((x) => x.service === name), seen = analysis.observed.filter((o) => o.service === name);
            return <><p className="text-lg font-bold">{name}</p><p className="mt-1">{i ? <>{i.text} <Cite ids={i.evidence} /></> : "It sent no data itself. Only its callers name it."}</p>
              {i && i.path.length > 1 && <p className="mt-2"><span className="block text-[13px] text-ui-ink2">Way of the failure</span>{[...i.path].reverse().join(" → ")}</p>}
              {seen.length > 0 && <div className="mt-3"><p className="text-[13px] text-ui-ink2">Observed</p><ul className="mt-1 space-y-1.5">{seen.map((o) => <li key={o.signal}>{o.text} <Cite ids={o.evidence} /></li>)}</ul></div>}</>;
          }} /></div>
        </Card>
        <ImpactList a={analysis} />
      </> : <Card><ServiceMap key={`${sel}-${result.latencyMs}`} map={result.serviceMap} diagnosed={hyp?.service} items={result.telemetry} hasResult /></Card>}
    </div>
  );
}

/** First the company's own platform as it is now, then the map of the chosen incident. */
export function MapPage() {
  const { api, incident } = useWorkbench();
  return (
    <div className="grid gap-4">
      <LiveMap api={api} incidentHref={(id) => `/workbench/investigation?incident=${encodeURIComponent(id)}`} />
      {incident && <>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1.5"><h2 className="min-w-0 text-[17px] font-semibold">In the incident: {short(incident.title)}</h2>{incident.source !== "submitted" && <Pill>Sample, not your platform</Pill>}</div>
        <IncidentMap />
      </>}
    </div>
  );
}
