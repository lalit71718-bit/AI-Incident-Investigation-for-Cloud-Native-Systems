"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";
import { copyText } from "@/lib/copy";
import { cleanName, collectorFile, collectorRun, type Connection, install, type Language, LANGUAGES, NOTES, type SetupState, start, type Way } from "@/lib/setupSteps";
import { REASONS } from "@/lib/telemetryView";

const field = "rounded-xl border border-[rgba(5,5,5,0.15)] bg-[#fffdf6] px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-[#e048c4]";
const small = "!px-4 !py-2 text-xs disabled:opacity-60";
const muted = "text-[rgba(5,5,5,0.68)]";
const STATE: Record<Connection["state"], string> = {
  waiting: "… Waiting for the first data", silent: "! No data for more than 5 minutes", learning: "● Connected. Learning what is normal, about 30 minutes",
  on: "✓ Connected and watched", off: "– Connected, but the detection is switched off", "too much data": "! Connected, but too much data to watch",
};

function Code({ label, text }: { label: string; text: string }) {
  const [said, setSaid] = useState("");
  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold">{label}</p>
        <span className="flex items-center gap-2"><span aria-live="polite" className="text-xs">{said}</span>
          <button type="button" aria-label={`Copy: ${label}`} className={`btn-secondary ${small}`} onClick={() => copyText(text).then(() => setSaid("Copied."), () => setSaid("Could not copy. Select the text."))}>Copy</button></span>
      </div>
      <pre tabIndex={0} aria-label={label} className="telemetry-viewer mt-2 overflow-x-auto p-4 text-xs">{text}</pre>
    </div>
  );
}

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-semibold">{label}</legend>
      <div className="mt-1.5 flex flex-wrap gap-2">
        {options.map(([v, text]) => (
          <label key={v} className={`cursor-pointer rounded-full border px-4 py-2 text-xs font-bold focus-within:ring-2 focus-within:ring-[#e048c4] ${v === value ? "border-[#050505] bg-[#050505] text-[#ece8dc]" : "border-[rgba(5,5,5,0.3)]"}`}>
            <input type="radio" name={label} className="sr-only" checked={v === value} onChange={() => onChange(v)} />{text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Arrived({ c }: { c: Connection }) {
  return (
    <li className="rounded-2xl border border-[rgba(5,5,5,0.15)] p-4 text-sm">
      <p className="break-words font-semibold">{STATE[c.state]}</p>
      <p className={`mt-0.5 text-xs ${muted}`}>System: {c.environment}, {c.source === "live" ? "real data" : "made-up test data"}</p>
      {(c.state !== "waiting") && (
        <>
          <p className="mt-2 flex flex-wrap gap-x-4">{(["traces", "logs", "metrics"] as const).map((k) => <span key={k}>{c.signals[k] ? "✓" : "○"} {k}{!c.signals[k] && (k === "metrics" && c.state === "learning" ? " not yet, sent once a minute" : " missing")}</span>)}</p>
          {c.services.length > 0 && <p className="mt-1 break-words">{c.services.length} {c.services.length === 1 ? "service" : "services"}: <b>{c.services.join(", ")}</b></p>}
        </>
      )}
      {c.refused.length > 0 && <p className="mt-2 text-xs font-semibold">Some data was refused: {c.refused.map((r) => REASONS[r] ?? r).join("; ")}.</p>}
    </li>
  );
}

export function TelemetrySetup({ orgId, state, endpoint, act, busy }: { orgId: string; state: SetupState; endpoint: string; act: (work: () => Promise<string>) => Promise<void>; busy: boolean }) {
  const [form, setForm] = useState<{ environment: string; source: "live" | "synthetic" }>({ environment: "test", source: "synthetic" });
  const [made, setMade] = useState<{ id: string; key: string } | null>(null);
  const [way, setWay] = useState<Way>("direct");
  const [language, setLanguage] = useState<Language>("node");
  const [service, setService] = useState("");
  const [replacing, setReplacing] = useState<string | null>(null);
  const [more, setMore] = useState(false);

  const list = state.telemetry;
  const open = list.find((c) => c.id === made?.id);
  const create = () => act(async () => {
    const r = await makeApi(orgId).send("POST", "/api/telemetry/connections", { name: `Set-up: ${form.environment.trim().toLowerCase()}`, ...form });
    setMade(r); setMore(false);
    return "Your settings are ready. Copy them now: the key is shown only once.";
  });
  const renew = (id: string) => act(async () => {
    setReplacing(null);
    setMade(await makeApi(orgId).send("POST", `/api/telemetry/connections/${id}/key`));
    return "New key made. The old one no longer works.";
  });

  return (
    <>
      <p className="mt-1 text-sm">Your services send AEGIS their logs, metrics and traces. Only then can it tell you <b>which service</b> is broken and why. AEGIS only receives data: it cannot enter or change your systems.</p>

      {list.length > 0 && <ul className="mt-4 space-y-3" aria-live="polite">{list.map((c) => (
        <Arrived key={c.id} c={c} />
      ))}</ul>}

      {!state.canManage && !list.length && <p className="mt-3 text-sm">An owner or admin can start this step.</p>}

      {state.canManage && (!list.length || more) && (
        <form className="mt-2" onSubmit={(e) => { e.preventDefault(); create(); }}>
          <Choice label="What do you connect?" value={form.source} options={[["synthetic", "A test system with made-up data"], ["live", "A system with real data"]]} onChange={(source) => setForm({ source, environment: form.environment === "test" || form.environment === "production" ? (source === "live" ? "production" : "test") : form.environment })} />
          <p className={`mt-1.5 text-xs ${muted}`}>{form.source === "live" ? "The AI agent is not used for real data. The fixed rules find the service. Do not write passwords or customer data into your logs; AEGIS hides what it recognises, but can miss some." : "We suggest to start here. The AI agent works too: it sends test data to Google Gemini. Choose this only if no real customer data is in it."}</p>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <label className="text-sm font-medium">Name of this system<br /><input required maxLength={40} pattern="[a-zA-Z0-9][a-zA-Z0-9._\-]*" title="Letters, digits, dots and dashes" autoCapitalize="none" value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value })} className={`${field} mt-1 w-48 max-w-full`} /></label>
            <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Make my settings</button>
          </div>
        </form>
      )}

      {state.canManage && open && made && (
        <div className="mt-5 border-t border-[rgba(5,5,5,0.12)] pt-4">
          <p className="rounded-2xl bg-[rgba(224,72,196,0.14)] p-3 text-sm"><b>These commands contain your secret key.</b> It is shown only now. Give them only to your engineer, and never put them into Git.</p>
          <Choice label="How many services?" value={way} options={[["direct", "Up to 5: send directly"], ["collector", "More: use a Collector"]]} onChange={setWay} />
          {way === "collector" && (
            <>
              <p className={`mt-1.5 text-xs ${muted}`}>The Collector is one small free program. All services send to it, and only it knows the key. It needs Docker.</p>
              <Code label="Save this as aegis-collector.yaml" text={collectorFile(endpoint, open.environment)} />
              <Code label="Start the Collector in the same folder" text={collectorRun(made.key)} />
              <p className={`mt-1.5 text-xs ${muted}`}>Services on other computers or in containers: put the address of the Collector in the place of localhost, and open its port only inside your own network.</p>
            </>
          )}
          <Choice label="Language of the service" value={language} options={LANGUAGES} onChange={setLanguage} />
          <label className="mt-4 block text-sm font-medium">Name of the service<br /><input maxLength={60} autoCapitalize="none" placeholder="payment" value={service} onChange={(e) => setService(e.target.value)} className={`${field} mt-1 w-60 max-w-full`} /></label>
          <p className={`mt-1 text-xs ${muted}`}>Repeat the next two steps for every service, each with its own name{cleanName(service) ? `. This one: ${cleanName(service)}` : ""}.</p>
          <Code label="Install OpenTelemetry (your code does not change)" text={install(language)} />
          <Code label="Start the service with these settings" text={start(language, { way, endpoint, key: made.key, environment: open.environment, service })} />
          <p className={`mt-1.5 text-xs ${muted}`}>{NOTES[language]} Put your own start command in the last line. On Windows, set the same names as environment variables.</p>
          <p className="mt-3 text-sm">Then use your app a little. This page shows by itself when data arrives, usually within a minute.</p>
          <p className={`mt-1.5 text-xs ${muted}`}>AEGIS keeps at most 100 MB per company for 7 days. One request through three services needs about 30 KB, so start with a small system. When the storage is full, this page says so.</p>
        </div>
      )}

      {state.canManage && list.length > 0 && !open && (
        <div className="mt-4 text-sm">
          {list.filter((c) => c.state === "waiting" || c.state === "silent").map((c) => (
            <p key={c.id} className="mt-2 flex flex-wrap items-center gap-2">
              {replacing === c.id
                ? <><span>The old key of {c.environment} stops at once.</span><button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => renew(c.id)}>Yes, make a new key</button><button type="button" className={`btn-secondary ${small}`} onClick={() => setReplacing(null)}>Cancel</button></>
                : <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setReplacing(c.id)}>Show the steps for {c.environment} again, with a new key</button>}
            </p>
          ))}
        </div>
      )}
      {state.canManage && list.length > 0 && !more && <button type="button" className="mt-4 text-xs underline" onClick={() => { setMore(true); setMade(null); }}>Connect another system</button>}
    </>
  );
}
