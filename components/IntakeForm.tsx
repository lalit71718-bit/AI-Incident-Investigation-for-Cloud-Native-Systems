"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { makeApi } from "@/lib/api";
import type { Overview } from "@/lib/telemetryView";
import { utc } from "@/lib/workbenchView";

const field = "mt-1 w-full rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#f7f5ee] px-3 py-2 outline-none focus:ring-2 focus:ring-[#e048c4]";
const EMPTY = { title: "", alerts: "", telemetryText: "", severity: "", target: "", start: "", end: "" };

/** The entered local time as UTC, the way the rest of the page shows it. */
const InUtc = ({ time }: { time: string }) => (time ? <span className="mt-1 block text-xs font-normal text-[rgba(5,5,5,0.68)]">= {utc(new Date(time).toISOString())}</span> : null);

/** A new incident, either about stored telemetry (time, environment, kind of data) or with pasted text. `stored`: the backend is there, so telemetry can be. */
export function IntakeForm({ api, stored, onSaved }: { api: ReturnType<typeof makeApi>; stored: boolean; onSaved: (id: string) => Promise<void> }) {
  const [paste, setPaste] = useState(!stored);
  const [form, setForm] = useState(EMPTY);
  const [msg, setMsg] = useState("");
  const [bad, setBad] = useState(false);
  const [busy, setBusy] = useState(false);
  const [targets, setTargets] = useState<{ value: string; label: string }[] | null>(null);
  useEffect(() => {
    if (!stored) return;
    let current = true;
    api.get("/api/telemetry/overview").then((o: Overview) => {
      if (!current) return;
      const seen = new Map(o.connections.filter((c) => c.lastReceivedAt).map((c) => [`${c.environment}|${c.source}`, `${c.environment}, ${o.classes[c.source] ?? c.source}`]));
      setTargets([...seen].map(([value, label]) => ({ value, label })));
      if (seen.size === 1) setForm((f) => ({ ...f, target: [...seen.keys()][0] }));
    }, () => { if (current) setTargets([]); });
    return () => { current = false; };
  }, [api, stored]);
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setMsg("");
    setBusy(true);
    try {
      const [environment, source] = form.target.split("|");
      const scope = { start: form.start && new Date(form.start).toISOString(), end: form.end ? new Date(form.end).toISOString() : null, environment, source };
      const d = await api.send("POST", "/api/incidents", { title: form.title, alerts: form.alerts, ...(form.severity ? { severity: form.severity } : {}), ...(paste ? { telemetryText: form.telemetryText } : { telemetryScope: scope }) });
      await onSaved(d.incident.id);
      setBad(false);
      setMsg(paste ? `Saved. ${d.parsedItems} telemetry line(s) parsed, ${d.skippedLines} skipped.${d.warning ? " " + d.warning : ""}` : "Saved. You can run the investigation now.");
      setForm({ ...EMPTY, target: form.target });
    } catch (err) {
      setBad(true);
      setMsg((err as Error).message);
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="mt-3 space-y-3 text-sm">
      {stored && (
        <fieldset><legend className="font-medium">Where is the telemetry?</legend>
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            <label className="flex items-center gap-2"><input type="radio" name="kind" checked={!paste} onChange={() => setPaste(false)} /> Stored in AEGIS</label>
            <label className="flex items-center gap-2"><input type="radio" name="kind" checked={paste} onChange={() => setPaste(true)} /> I paste text</label>
          </div>
        </fieldset>
      )}
      <label className="block font-medium">Title
        <input required maxLength={120} value={form.title} onChange={set("title")} className={field} />
      </label>
      <label className="block font-medium">Alerts (one per line)
        <textarea required rows={3} value={form.alerts} onChange={set("alerts")} className={field} />
      </label>
      {stored && <label className="block font-medium">Severity
        <select value={form.severity} onChange={set("severity")} className={field}><option value="">Not known</option>{["Critical", "High", "Medium", "Low"].map((s) => <option key={s} value={s.toLowerCase()}>{s}</option>)}</select>
      </label>}
      {paste ? <>
        <label className="block font-medium">Telemetry (optional)
          <textarea rows={5} placeholder="10:02:14 [log] paymentservice: ERROR upstream timeout&#10;10:03 [metric] paymentservice: p95_latency_ms = 2890" value={form.telemetryText} onChange={set("telemetryText")} className={`${field} font-mono-ui text-xs`} />
        </label>
        <p className="text-xs text-[rgba(5,5,5,0.68)]">Format: <code>[HH:MM:SS ][kind] service: text [= number]</code>, kind is log, metric, span or event. Secrets are redacted before analysis. What you save is stored in this demo&apos;s database, and when the model is used it is sent to Google Gemini on a free tier, where inputs may be used by Google to improve its products. Do not paste real, client or employer data.</p>
      </> : <>
        <label className="block font-medium">Environment and kind of data
          <select required value={form.target} onChange={set("target")} className={field}><option value="" disabled>{targets === null ? "Loading…" : "Choose"}</option>{targets?.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</select>
        </label>
        {targets?.length === 0 && <p role="note" className="text-xs font-semibold">No telemetry has arrived yet. <Link href="/telemetry" className="underline">Connect a source</Link> or paste text.</p>}
        <div className="grid gap-3 [grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr))]">
          <label className="block font-medium">Began<input required type="datetime-local" step={1} value={form.start} onChange={set("start")} className={field} /><InUtc time={form.start} /></label>
          <label className="block font-medium">Ended<input type="datetime-local" step={1} value={form.end} onChange={set("end")} className={field} /><InUtc time={form.end} /></label>
        </div>
        <p className="text-xs text-[rgba(5,5,5,0.68)]">Enter your local time; every other time on this page is UTC. 1 minute to 6 hours. Leave the end empty while the incident is still going on. Fixed rules compare this time with the time before. No AI model is used.</p>
      </>}
      <button type="submit" disabled={busy} className="btn-primary !px-5 !py-2.5 text-sm disabled:opacity-60">Save alert</button>
      {msg && <p role={bad ? "alert" : "status"} className="text-xs font-semibold">{msg}</p>}
    </form>
  );
}
