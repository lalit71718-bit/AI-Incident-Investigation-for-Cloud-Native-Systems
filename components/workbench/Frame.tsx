"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { PageHead } from "../app/Shell";
import type { Incident } from "./incident";
import { PAGES, pageOf } from "./pages";
import { useWorkbench } from "./state";
import { capital, Empty, Go, Pill, short, type Tone } from "./ui";

// UTC, like every other time in the workbench
const day = (i: Incident) => { const at = i.scope?.start ?? i.createdAt; return at ? `, ${new Date(at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" })} UTC` : ""; };

/** Which incident all pages are about. It stays in the same place, so that nobody loses it on the way. */
function IncidentBar() {
  const { incidents, incident, sel, select, loading, run, can, gate, status, result } = useWorkbench();
  const own = incidents.filter((i) => i.source === "submitted"), samples = incidents.filter((i) => i.source !== "submitted");
  const tone: Tone = gate === "rejected" ? "bad" : gate === "no-diagnosis" ? (result ? "warn" : "quiet") : "good";
  const options = (rows: Incident[]) => rows.map((i) => <option key={i.id} value={i.id}>{short(i.title)}{day(i)}{i.source === "submitted" && !i.scope ? " (pasted text)" : ""}</option>);
  return (
    <div id="incident-bar" className="z-20 border-b border-ui-line bg-ui-panel lg:sticky lg:top-0">
      <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-3 gap-y-2 px-4 py-2.5 md:px-7">
        <label className="flex min-w-0 flex-[1_1_18rem] items-center gap-3 text-sm font-medium text-ui-ink2"><span className="shrink-0">Incident</span>
          <select value={sel} onChange={(e) => select(e.target.value)} disabled={loading || !incidents.length} className="h-10 w-full min-w-0 max-w-[34rem] text-ellipsis rounded-lg border border-ui-line2 bg-ui-field px-3 text-[15px] font-semibold text-ui-ink outline-none focus:ring-2 focus:ring-ui-focus disabled:opacity-60">
            {own.length > 0 && <optgroup label="Your company">{options(own)}</optgroup>}
            {samples.length > 0 && <optgroup label="Samples">{options(samples)}</optgroup>}
          </select>
        </label>
        {incident?.severity && <Pill tone={incident.severity === "critical" || incident.severity === "high" ? "bad" : "quiet"}>{capital(incident.severity)}</Pill>}
        {incident && (loading ? <Pill tone="warn" sign="…">Investigation running</Pill> : <Pill tone={tone}>{status}</Pill>)}
        <button type="button" onClick={run} disabled={loading || !sel || !can("investigate")} className={`${result ? "btn-secondary" : "btn-primary"} !min-h-10 !px-4 !py-2 text-sm`}>{loading ? "Investigating…" : "Run Investigation"}</button>
      </div>
    </div>
  );
}

/** The page before and the page after this one, in the order in which an incident is worked on. */
function Pager({ at }: { at: number }) {
  const { linkTo } = useWorkbench();
  const [back, next] = [PAGES[at - 1], PAGES[at + 1]];
  const box = "group flex min-w-0 flex-1 basis-60 flex-col rounded-xl border border-ui-line px-5 py-3.5 hover:border-ui-line2 hover:bg-ui-hover";
  return (
    <nav aria-label="Previous and next page" className="mt-8 flex flex-wrap gap-3">
      {back && <Link href={linkTo(back.id)} className={box}><span className="text-[13px] text-ui-ink2">Back</span><span className="font-semibold">{back.label}</span></Link>}
      {next && <Link href={linkTo(next.id)} className={`${box} sm:items-end sm:text-right`}><span className="text-[13px] text-ui-ink2">Next</span><span className="font-semibold">{next.label}</span></Link>}
    </nav>
  );
}

/** Title, one sentence, the actions of the page, and what everybody on it has to know first. */
export function PageTop({ children }: { children?: ReactNode }) {
  const { error, org, can, old, loading, loadRuns, sel } = useWorkbench();
  const page = pageOf(usePathname());
  return (
    <>
      <PageHead title={page.label} text={page.text}>{children}</PageHead>
      {page.id !== "evaluation" && error && <p role="alert" className="mb-4 rounded-xl border border-ui-bad bg-ui-panel px-4 py-3 text-[15px] font-semibold">{error}</p>}
      {page.id === "incident" && !can("investigate") && <p className="mb-4 text-[15px]">Your role ({org?.roleLabel}) can read incidents and their history, but not start an investigation.</p>}
      {!loading && old && !["investigation", "approval", "related", "remediation", "audit-log", "evaluation"].includes(page.id) && (
        <p role="status" className="mb-4 rounded-xl border border-ui-line2 px-4 py-3 text-[15px]"><b>This page shows an earlier investigation.</b> <button type="button" onClick={() => loadRuns(sel)} className="font-semibold underline">Show the newest</button></p>
      )}
    </>
  );
}

/** The frame of every workbench page: the incident, the title with one sentence, the content, and the way on. */
export function WorkbenchFrame({ children }: { children: ReactNode }) {
  const { incident, listed, error, linkTo } = useWorkbench();
  const page = pageOf(usePathname()), free = page.id === "evaluation" || page.id === "incident"; // these two have something to show without an incident
  return (
    <>
      <a href="#main" className="sr-only z-50 rounded-lg bg-ui-inv px-4 py-2 text-sm font-bold text-ui-oninv focus:not-sr-only focus:fixed focus:left-3 focus:top-3">Skip to the content</a>
      {page.id !== "evaluation" && <IncidentBar />}
      <div id="main" tabIndex={-1} className="mx-auto w-full min-w-0 max-w-[1240px] break-words px-4 pb-12 outline-none md:px-7">
        {page.id !== "incident" && <PageTop />}
        {free ? children
          : !incident ? !listed ? <Empty title="Loading the incident…" /> : !error && <Empty title="No incident yet" action={<Go to={linkTo("incident")}>Report an incident</Go>}>AEGIS opens one when an alert arrives. You can also report one yourself.</Empty>
          : page.telemetryOnly && !incident.scope ? <Empty title={`${page.label}: only with stored telemetry`} action={<Go to={linkTo("investigation")}>Open the investigation</Go>}>This incident consists of {incident.source === "submitted" ? "pasted text" : "a sample file"}. Choose an incident of your company with stored telemetry to see this page.</Empty>
          : children}
        <Pager at={PAGES.indexOf(page)} />
      </div>
    </>
  );
}
