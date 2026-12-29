"use client";

import { useState } from "react";
import { makeApi } from "@/lib/api";
import { copyText } from "@/lib/copy";
import { assistantPrompt, cleanName, collectorFile, collectorRun, connectCommand, type Connection, type Host, HOSTS, type How, HOWS, install, type Language, LANGUAGES, NOTES, PASTE, settings, type SetupState, start, type Way } from "@/lib/setupSteps";
import { REASONS } from "@/lib/telemetryView";

const field = "rounded-xl border border-ui-line bg-ui-field px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-ui-focus";
const small = "!px-4 !py-2 text-[13px] disabled:opacity-60";
const muted = "text-ui-ink2";
const STATE: Record<Connection["state"], string> = {
  waiting: "… Waiting for the first data", silent: "! No data for more than 5 minutes", learning: "● Connected. AEGIS learns what is normal (about 30 minutes)",
  on: "✓ Connected. AEGIS is watching", off: "– Connected, but the automatic check is switched off", "too much data": "! Connected, but it sends too much data",
};

function Code({ label, text, wrap }: { label: string; text: string; wrap?: boolean }) {
  const [said, setSaid] = useState("");
  return (
    <div className="mt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm font-semibold">{label}</p>
        <span className="flex items-center gap-2"><span aria-live="polite" className="text-xs">{said}</span>
          <button type="button" aria-label={`Copy: ${label}`} className={`btn-secondary ${small}`} onClick={() => copyText(text).then(() => setSaid("Copied."), () => setSaid("Could not copy. Select the text."))}>Copy</button></span>
      </div>
      <pre tabIndex={0} aria-label={label} className={`telemetry-viewer mt-2 overflow-x-auto p-4 text-xs ${wrap ? "!whitespace-pre-wrap" : ""}`}>{text}</pre>
    </div>
  );
}

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <fieldset className="mt-4">
      <legend className="text-sm font-semibold">{label}</legend>
      <div className="mt-1.5 flex flex-wrap gap-2">
        {options.map(([v, text]) => (
          <label key={v} className={`cursor-pointer rounded-full border px-4 py-2 text-xs font-bold focus-within:ring-2 focus-within:ring-ui-focus ${v === value ? "border-ui-inv bg-ui-inv text-ui-oninv" : "border-ui-line2"}`}>
            <input type="radio" name={label} className="sr-only" checked={v === value} onChange={() => onChange(v)} />{text}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Arrived({ c }: { c: Connection }) {
  return (
    <li className="rounded-2xl border border-ui-line p-4 text-sm">
      <p className="break-words font-semibold">{STATE[c.state]}</p>
      <p className={`mt-0.5 text-xs ${muted}`}>Name: {c.environment}, {c.source === "live" ? "real data" : "test data"}</p>
      {(c.state !== "waiting") && (
        <>
          <p className="mt-2 flex flex-wrap gap-x-4">{([["logs", "Messages"], ["metrics", "Numbers"], ["traces", "Path of requests"]] as const).map(([k, word]) => <span key={k}>{c.signals[k] ? "✓" : "○"} {word}{!c.signals[k] && (k === "metrics" && c.state === "learning" ? ": not yet, sent once a minute" : ": missing")}</span>)}</p>
          {c.services.length > 0 && <p className="mt-1 break-words">{c.services.length} {c.services.length === 1 ? "part" : "parts"} of your app found: <b>{c.services.join(", ")}</b></p>}
        </>
      )}
      {c.refused.length > 0 && <p className="mt-2 text-xs font-semibold">AEGIS could not accept some data: {c.refused.map((r) => REASONS[r] ?? r).join("; ")}.</p>}
    </li>
  );
}

export function TelemetrySetup({ orgId, state, endpoint, act, busy }: { orgId: string; state: SetupState; endpoint: string; act: (work: () => Promise<string>) => Promise<void>; busy: boolean }) {
  const [form, setForm] = useState<{ environment: string; source: "live" | "synthetic" }>({ environment: "test", source: "synthetic" });
  const [made, setMade] = useState<{ id: string; key: string } | null>(null);
  const [how, setHow] = useState<How>("auto");
  const [host, setHost] = useState<Host>("here");
  const [way, setWay] = useState<Way>("direct");
  const [language, setLanguage] = useState<Language>("node");
  const [service, setService] = useState("");
  const [replacing, setReplacing] = useState<string | null>(null);
  const [more, setMore] = useState(false);

  const list = state.telemetry;
  const open = list.find((c) => c.id === made?.id);
  const target = open && made && { endpoint, key: made.key, environment: open.environment };
  const create = () => act(async () => {
    const r = await makeApi(orgId).send("POST", "/api/telemetry/connections", { name: `Set-up: ${form.environment.trim().toLowerCase()}`, ...form });
    setMade(r); setMore(false);
    return "Ready. Copy the command now: the secret key in it is shown only once.";
  });
  const renew = (id: string) => act(async () => {
    setReplacing(null);
    setMade(await makeApi(orgId).send("POST", `/api/telemetry/connections/${id}/key`));
    return "New key made. The old one no longer works.";
  });

  return (
    <>
      <p className="mt-1 text-sm">This is like a health check for your app. Your app tells AEGIS how it is doing, and AEGIS can say <b>which part is broken</b> and why.</p>
      <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm">
        <li><b>Messages</b> your app writes, for example &quot;payment failed&quot; (logs)</li>
        <li><b>Numbers</b>, for example how fast it answers (metrics)</li>
        <li><b>The path</b> of a request through your app (traces)</li>
      </ul>
      <p className={`mt-2 text-xs ${muted}`}>Engineers call this data &quot;telemetry&quot;. AEGIS only receives it. It cannot enter or change your app.</p>

      {list.length > 0 && <ul className="mt-4 space-y-3" aria-live="polite">{list.map((c) => (
        <Arrived key={c.id} c={c} />
      ))}</ul>}

      {!state.canManage && !list.length && <p className="mt-3 text-sm">An owner or admin can start this step.</p>}

      {state.canManage && (!list.length || more) && (
        <form className="mt-2" onSubmit={(e) => { e.preventDefault(); create(); }}>
          <Choice label="What do you connect?" value={form.source} options={[["synthetic", "A test app, no real customers"], ["live", "Our real app"]]} onChange={(source) => setForm({ source, environment: form.environment === "test" || form.environment === "production" ? (source === "live" ? "production" : "test") : form.environment })} />
          <p className={`mt-1.5 text-xs ${muted}`}>{form.source === "live" ? "AEGIS finds the broken part with fixed rules. The AI agent is not used for real data. Please keep passwords and customer data out of the messages your app writes. AEGIS hides what it recognises, but can miss some." : "Best for a start. The AI agent also helps here: it sends this data to Google Gemini. So choose this only if there is no real customer data in it."}</p>
          <div className="mt-4 flex flex-wrap items-end gap-3">
            <label className="text-sm font-medium">Short name for it<br /><input required maxLength={40} pattern="[a-zA-Z0-9][a-zA-Z0-9._\-]*" title="Letters, digits, dots and dashes" autoCapitalize="none" value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value })} className={`${field} mt-1 w-48 max-w-full`} /></label>
            <button type="submit" disabled={busy} className={`btn-primary ${small}`}>Connect my app</button>
          </div>
        </form>
      )}

      {state.canManage && open && made && (
        <div className="mt-5 border-t border-ui-line pt-4">
          <p className="rounded-2xl bg-ui-hover p-3 text-sm"><b>This contains your secret key.</b> It works like a password and is shown only now. Give it only to your engineer.</p>
          <Choice label="How do you want to connect?" value={how} options={HOWS} onChange={setHow} />
          {how === "auto" && target && (
            <>
              <Code label="Open a terminal in the folder of your app and paste this" text={connectCommand(window.location.origin, target)} />
              <p className={`mt-1.5 text-xs ${muted}`}>It checks your key, installs the free helper, finds the name of your app and changes its start command. It says what it did. Your app has more parts? Run it once in the folder of each part. It needs Node.js 22.15 or newer.</p>
              <Choice label="Where does your app run?" value={host} options={HOSTS} onChange={setHost} />
              {host === "here" ? <p className="mt-2 text-sm">Start your app with the command that you see at the end. That is all.</p> : (
                <>
                  <ol className="mt-2 list-decimal space-y-1 pl-5 text-sm">
                    <li>Push the changed files to your repository. Your key is not in them.</li>
                    <li>{PASTE[host].text}{PASTE[host].link && <> <a href={PASTE[host].link} target="_blank" rel="noopener noreferrer" className="underline">Open {host === "render" ? "Render" : "Vercel"}</a></>}</li>
                    <li>{PASTE[host].last}</li>
                  </ol>
                  <Code label="Your settings" text={settings(target)} />
                </>
              )}
            </>
          )}
          {how === "assistant" && target && (
            <>
              <Code label="Give this to Claude Code, Cursor, Copilot or another assistant" text={assistantPrompt(target.environment)} wrap />
              <Code label="Then add these settings yourself, where your app runs" text={settings(target)} />
              <p className={`mt-1.5 text-xs ${muted}`}>The settings contain your key, so do not paste them into the chat of the assistant. Check what it changed before you use it.</p>
            </>
          )}
          {how === "hand" && (
            <>
              <Choice label="How many parts (services) does your app have?" value={way} options={[["direct", "1 to 5"], ["collector", "More than 5"]]} onChange={setWay} />
              {way === "collector" && (
                <>
                  <p className={`mt-1.5 text-xs ${muted}`}>For a bigger app you start one small free program, the Collector. All parts send to it, and it sends everything to AEGIS. It needs Docker.</p>
                  <Code label="Save this as aegis-collector.yaml" text={collectorFile(endpoint, open.environment)} />
                  <Code label="Start the Collector in the same folder" text={collectorRun(made.key)} />
                  <p className={`mt-1.5 text-xs ${muted}`}>If a part runs on another computer or in a container, write the address of the Collector instead of localhost. Open its port only inside your own network.</p>
                </>
              )}
              <Choice label="Which language is it written in?" value={language} options={LANGUAGES} onChange={setLanguage} />
              <label className="mt-4 block text-sm font-medium">Name of this part<br /><input maxLength={60} autoCapitalize="none" placeholder="payment" value={service} onChange={(e) => setService(e.target.value)} className={`${field} mt-1 w-60 max-w-full`} /></label>
              <p className={`mt-1 text-xs ${muted}`}>Do the next two steps for every part. Give each part its own name{cleanName(service) ? `. This one: ${cleanName(service)}` : ""}.</p>
              <Code label="First: install the free helper (you do not change your code)" text={install(language)} />
              <Code label="Then: start this part with these commands" text={start(language, { way, endpoint, key: made.key, environment: open.environment, service })} />
              <p className={`mt-1.5 text-xs ${muted}`}>{NOTES[language]} The last line starts your app: write your own start command there. The helper is called OpenTelemetry. On Windows, set the same names as environment variables.</p>
            </>
          )}
          <p className="mt-3 text-sm">Now use your app a little. This page notices by itself when data arrives, usually within a minute.</p>
          <p className={`mt-1.5 text-xs ${muted}`}>AEGIS can save about 3,300 requests of a small app (100 MB), each for 7 days. So start small. When the storage is full, this page tells you.</p>
        </div>
      )}

      {state.canManage && list.length > 0 && !open && (
        <div className="mt-4 text-sm">
          {list.filter((c) => c.state === "waiting" || c.state === "silent").map((c) => (
            <p key={c.id} className="mt-2 flex flex-wrap items-center gap-2">
              {replacing === c.id
                ? <><span>The old key of {c.environment} stops at once.</span><button type="button" disabled={busy} className={`btn-ink ${small}`} onClick={() => renew(c.id)}>Yes, make a new key</button><button type="button" className={`btn-secondary ${small}`} onClick={() => setReplacing(null)}>Cancel</button></>
                : <button type="button" disabled={busy} className={`btn-secondary ${small}`} onClick={() => setReplacing(c.id)}>Show the commands for {c.environment} again, with a new key</button>}
            </p>
          ))}
        </div>
      )}
      {state.canManage && list.length > 0 && !more && <button type="button" className="mt-4 text-xs underline" onClick={() => { setMore(true); setMade(null); }}>Connect another app</button>}
    </>
  );
}
