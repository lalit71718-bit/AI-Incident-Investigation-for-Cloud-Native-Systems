"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { makeApi } from "@/lib/api";
import { failureWords, readingOf, score, type Cell, type Kind, type Last, type Target } from "@/lib/rehearsal";

type Data = { last: Last | null; demos: { id: string; name: string; text: string; recorded: string; failures: number }[]; environments: { environment: string; source: string }[]; canRun: boolean };

const KINDS: { id: Kind; title: string }[] = [{ id: "errors", title: "Answers with errors" }, { id: "slow", title: "Becomes slow" }, { id: "down", title: "Stops completely" }];
const LOOK = {
  found: { mark: "✓", word: "Cause found", tone: "text-ui-good", tint: "bg-[color-mix(in_srgb,var(--color-ui-good)_9%,transparent)]" },
  unclear: { mark: "?", word: "Cannot tell", tone: "text-ui-warn", tint: "bg-[color-mix(in_srgb,var(--color-ui-warn)_11%,transparent)]" },
  wrong: { mark: "✕", word: "Wrong service", tone: "text-ui-bad", tint: "bg-[color-mix(in_srgb,var(--color-ui-bad)_9%,transparent)]" },
};
const muted = "text-ui-ink2";
const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const time = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
const nameOf = (service: string) => (service.startsWith("db:") ? `database ${service.slice(3)}` : service);

export function Rehearsal({ orgId }: { orgId: string }) {
  const api = useMemo(() => makeApi(orgId), [orgId]);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const details = useRef<HTMLElement>(null);
  const last = data?.last ?? null, running = last?.state === "running";

  const load = useCallback(async () => {
    try { setData(await api.get("/api/monitoring/rehearsal")); setError(""); } catch (e) { setError((e as Error).message); }
  }, [api]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!running) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [running, load]);

  async function start(body: object) {
    setBusy(true);
    setError("");
    if (!("real" in body)) setChosen(null);
    try {
      const d = await api.send("POST", "/api/monitoring/rehearsal", body);
      setData((old) => old && { ...old, last: d.last });
    } catch (e) { setError((e as Error).message); }
    setBusy(false);
  }
  const wait = busy || running;
  const cell = last?.cells.find((c) => `${c.target}|${c.kind}` === chosen) ?? null;
  const demo = data?.demos.find((d) => d.id === last?.demo);
  const n = last ? score(last.cells) : null;

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-5">
      <div aria-live="polite" className="empty:hidden">{error && <p role="alert" className="panel border-ui-bad px-4 py-3 text-sm font-semibold text-ui-bad">{error}</p>}</div>
      {!data && !error && <p role="status" className="text-sm">Loading…</p>}
      {data && (
        <section aria-labelledby="choose" className="panel p-6">
          <h2 id="choose" className="font-display text-xl">What do you want to rehearse?</h2>
          <ul className="mt-3 divide-y divide-ui-line">
            {data.environments.map((e) => (
              <Choice key={`${e.environment} ${e.source}`} title={`Your environment “${e.environment}”`} text={`Uses the newest 30 minutes of your ${e.source === "live" ? "live" : "dummy"} telemetry. They have to be normal.`} label="Rehearse" off={wait || !data.canRun} go={() => start(e)} />
            ))}
            {data.demos.map((d) => <Choice key={d.id} title={d.name} tag="Dummy data" text={d.text} label="Rehearse" off={wait || !data.canRun} go={() => start({ demo: d.id })} />)}
          </ul>
          {!data.environments.length && <p className={`mt-2 text-sm ${muted}`}>To rehearse your own services, connect them first on the <a href="/telemetry" className="font-semibold underline">Telemetry</a> page.</p>}
          {!data.canRun && <p className={`mt-2 text-sm ${muted}`}>Your role can see the results but cannot start a rehearsal.</p>}
        </section>
      )}
      {last && (
        <section aria-labelledby="result" className="panel p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h2 id="result" className="font-display text-xl">{demo ? demo.name : `Environment “${last.environment}”`}</h2>
              <p className={`mt-1 text-sm ${muted}`}>{demo ? `Dummy data: a test shop with invented orders, recorded on ${demo.recorded}.` : `Started ${time(last.at)}. The result is kept until the server restarts.`}</p>
            </div>
            {n && last.state === "done" && n.all > 0 && <p className="sm:text-right"><span className="font-display text-3xl">{n.found} of {n.all}</span><br /><span className={`text-sm ${muted}`}>failures: AEGIS would find the cause</span></p>}
          </div>
          {running && (
            <div role="status" className="mt-4">
              <p className="text-sm font-semibold">{last.phase === "real" ? "Reading the recordings of the really broken shop…" : last.total ? `Investigating pretend failure ${Math.min(last.done + 1, last.total)} of ${last.total}…` : "Copying the normal data…"}</p>
              <div aria-hidden className="mt-2 h-2 overflow-hidden rounded-full bg-ui-hover"><div className="h-full rounded-full bg-ui-good transition-[width]" style={{ width: `${last.total ? (last.done / last.total) * 100 : 4}%` }} /></div>
            </div>
          )}
          {last.problem && <p role="alert" className="mt-4 rounded-xl border border-ui-line2 px-4 py-3 text-sm">{last.problem}</p>}
          {last.targets.length > 0 && last.cells.length > 0 && (
            <>
              <div className="mt-5 overflow-x-auto">
                <table className="w-full min-w-[640px] border-separate border-spacing-1.5 text-left text-sm">
                  <caption className="sr-only">For each service and each kind of failure: would AEGIS find the cause?</caption>
                  <thead><tr><th scope="col" className={`w-1/4 px-2 font-semibold ${muted}`}>If this fails…</th>{KINDS.map((k) => <th key={k.id} scope="col" className={`px-2 font-semibold ${muted}`}>{k.title}</th>)}</tr></thead>
                  <tbody>{last.targets.map((t) => <Row key={t.name} target={t} cells={last.cells} chosen={chosen} compared={last.compared} choose={(id) => { setChosen(id); requestAnimationFrame(() => details.current?.focus({ preventScroll: false })); }} />)}</tbody>
                </table>
              </div>
              <p className={`mt-3 text-sm ${muted}`}>Click a box to see what AEGIS would say, and which missing data would help.</p>
            </>
          )}
          {cell && <Details cell={cell} box={details} />}
          {demo && last.state === "done" && last.cells.length > 0 && !last.compared && (
            <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-ui-line pt-5">
              <p className="max-w-[70ch] text-sm"><b>Were these predictions right?</b> We really broke this test shop in {demo.failures} ways and recorded it. AEGIS now investigates those recordings, and you can compare.</p>
              <button type="button" disabled={wait || !data?.canRun} onClick={() => start({ demo: demo.id, real: true })} className={`btn-primary ${small}`}>Compare with the real failures</button>
            </div>
          )}
          {last.compared && <Compared cells={last.cells} />}
          <p className={`mt-5 border-t border-ui-line pt-4 text-[13px] ${muted}`}>A pretend failure is simpler than a real one. A green box means that your data is good enough for this kind of failure. It is not a promise.</p>
        </section>
      )}
    </div>
  );
}

function Choice({ title, tag, text, label, off, go }: { title: string; tag?: string; text: string; label: string; off: boolean; go: () => void }) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
      <span className="min-w-0 max-w-[75ch]"><b>{title}</b>{tag && <span className="ml-2 whitespace-nowrap rounded-full border border-ui-line2 px-2 py-0.5 text-xs">{tag}</span>}<br /><span className={muted}>{text}</span></span>
      <button type="button" disabled={off} onClick={go} aria-label={`${label}: ${title}`} className={`btn-secondary ${small}`}>{label}</button>
    </li>
  );
}

function Row({ target, cells, chosen, compared, choose }: { target: Target; cells: Cell[]; chosen: string | null; compared: boolean; choose: (id: string) => void }) {
  return (
    <tr>
      <th scope="row" className="break-words px-2 py-2 align-middle font-semibold">{nameOf(target.name)}{target.hidden && <span className={`block text-xs font-normal ${muted}`}>is called, but sends no data itself</span>}</th>
      {KINDS.map((k) => {
        const c = cells.find((x) => x.target === target.name && x.kind === k.id), id = `${target.name}|${k.id}`;
        if (!c) return <td key={k.id} className={`rounded-xl border border-dashed border-ui-line px-3 py-3 ${muted}`}>{target.database && k.id === "errors" ? "not rehearsed" : "…"}</td>;
        const look = LOOK[c.verdict];
        return (
          <td key={k.id} className="p-0">
            <button type="button" onClick={() => choose(id)} aria-pressed={chosen === id} className={`min-h-[4.75rem] w-full rounded-xl border px-3 py-2.5 text-left hover:border-ui-ink ${look.tint} focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ui-focus ${chosen === id ? "border-ui-ink ring-1 ring-ui-ink" : "border-ui-line2"}`}>
              <span className={`font-bold ${look.tone}`}><span aria-hidden>{look.mark} </span>{look.word}</span>
              {c.fix && <span className="block text-xs">✓ can be fixed</span>}
              {compared && c.real && <span className="block text-xs">{c.real.same ? "Real failure: same answer" : "Real failure: different answer"}</span>}
            </button>
          </td>
        );
      })}
    </tr>
  );
}

function Details({ cell, box }: { cell: Cell; box: React.RefObject<HTMLElement | null> }) {
  return (
    <section ref={box} tabIndex={-1} aria-label="The chosen box" className="mt-4 rounded-xl border border-ui-line2 p-5 text-sm outline-none">
      <h3 className="text-base font-bold">{failureWords(nameOf(cell.target), cell.kind)}</h3>
      <p className="mt-2"><span className={`font-bold ${LOOK[cell.verdict].tone}`}>{LOOK[cell.verdict].word}.</span> {readingOf(cell, nameOf)}</p>
      {cell.fix && <div className="mt-3"><p className="font-semibold">Data that is missing</p><ul className="mt-1 list-disc pl-5">{cell.fix.map((f) => <li key={f.id}>{f.text}</li>)}</ul><p className="mt-2 text-ui-good"><b>Tested:</b> with this data, AEGIS names {nameOf(cell.target)}.</p></div>}
      {cell.sign && <div className="mt-3"><p className="font-semibold">Data that would help a little</p><p className="mt-1">{cell.sign.text}</p><p className="mt-2"><b>Tested:</b> AEGIS still names no cause, but it shows for {nameOf(cell.target)}: “{cell.sign.shows}”.</p></div>}
      {cell.verdict !== "found" && !cell.fix && !cell.sign && <p className={`mt-3 ${muted}`}>None of the additions that AEGIS can try would change this answer.</p>}
      {cell.real && <p className="mt-3 border-t border-ui-line pt-3"><b>What really happened:</b> {cell.real.what} {cell.real.said ? <>AEGIS named <b>{nameOf(cell.real.said.service)}</b>.</> : "AEGIS named no cause."} {cell.real.same ? "The prediction was right." : "The prediction was different."}</p>}
    </section>
  );
}

function Compared({ cells }: { cells: Cell[] }) {
  const real = cells.filter((c) => c.real), same = real.filter((c) => c.real?.same).length;
  const said = (s: Cell["said"]) => (s ? nameOf(s.service) : "no cause");
  return (
    <div className="mt-6 border-t border-ui-line pt-5">
      <h3 className="font-display text-lg">Prediction and reality: {same} of {real.length} the same</h3>
      <div className="mt-3 overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className={muted}><tr>{["What we really did", "Real cause", "AEGIS was expected to name", "AEGIS really named", ""].map((h, n) => <th key={n} scope="col" className="py-2 pr-4 font-semibold">{h || <span className="sr-only">Same or different</span>}</th>)}</tr></thead>
          <tbody className="divide-y divide-ui-line">{real.map((c) => <tr key={c.target + c.kind}><td className="py-2.5 pr-4">{c.real?.what}</td><td className="py-2.5 pr-4 font-semibold">{nameOf(c.target)}</td><td className="py-2.5 pr-4">{said(c.said)}</td><td className="py-2.5 pr-4">{said(c.real?.said ?? null)}</td><td className={`whitespace-nowrap py-2.5 font-bold ${c.real?.same ? "text-ui-good" : "text-ui-bad"}`}>{c.real?.same ? "✓ same" : "✕ different"}</td></tr>)}</tbody>
        </table>
      </div>
    </div>
  );
}
