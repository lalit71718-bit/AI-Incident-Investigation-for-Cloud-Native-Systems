import Link from "next/link";

export type NowIncident = { id: string; title: string; source: string; createdAt?: string; severity?: string | null; ack?: { by: string; at: string } | null; scope?: { environment: string; source: string } };
export type NowMonitoring = {
  checks: { state: "up" | "down" | "waiting" }[];
  detection: { state: string }[];
  alerts: { email: boolean; slack: boolean; emailReady: boolean };
};

const WEEK = 7 * 24 * 3600 * 1000;

function State({ title, value, look, text, href, link }: { title: string; value: string; look?: "good" | "warn" | "bad"; text: string; href: string; link: string }) {
  const dot = { good: "bg-[#1d7a4a]", warn: "bg-[#b7791f]", bad: "bg-[#c02626]" };
  return (
    <div className="flex flex-col p-5">
      <h3 className="text-sm text-ink-muted">{title}</h3>
      <p className="mt-1.5 flex items-center gap-2 text-lg font-semibold">{look && <span aria-hidden="true" className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot[look]}`} />}{value}</p>
      <p className="mb-3 mt-1 text-xs text-ink-muted">{text}</p>
      <Link href={href} className="mt-auto py-1 text-xs font-semibold text-accent underline-offset-4 hover:underline">{link}</Link>
    </div>
  );
}

/** What is happening in the company's own app, before anything about AEGIS itself. */
export function DashboardNow({ incidents, monitoring: m, now }: { incidents: NowIncident[] | null; monitoring: NowMonitoring | null; now: number }) {
  const mine = incidents?.filter((i) => i.createdAt);
  const recent = mine?.filter((i) => now - Date.parse(i.createdAt!) < WEEK) ?? [], unseen = recent.filter((i) => !i.ack).length;
  const down = m?.checks.filter((c) => c.state === "down").length ?? 0, up = m?.checks.filter((c) => c.state === "up").length ?? 0;
  const trouble = m?.detection.filter((d) => d.state === "trouble").length ?? 0, fine = m?.detection.filter((d) => d.state === "ok").length ?? 0;
  const channels = m ? [m.alerts.email && m.alerts.emailReady && "Email", m.alerts.slack && "Slack"].filter(Boolean).join(" and ") : "";
  return (
    <section aria-labelledby="now" className="space-y-4">
      <h2 id="now" className="font-display text-xl">Your app now</h2>
      <div className="panel grid divide-y divide-line sm:grid-cols-2 sm:divide-y-0 lg:grid-cols-4 lg:divide-x">
        {m && <State title="Website" href="/monitoring" link={m.checks.length ? "See the checks" : "Add your website"}
          value={!m.checks.length ? "Not checked" : down ? "Not answering" : up === m.checks.length ? "Working" : "First check soon"} look={!m.checks.length ? undefined : down ? "bad" : up === m.checks.length ? "good" : "warn"}
          text={m.checks.length ? `${up} of ${m.checks.length} addresses answer.` : "No address is entered yet."} />}
        {m && <State title="Inside the app" href="/monitoring" link="See the state"
          value={!m.detection.length ? "Not connected" : trouble ? "Trouble" : fine === m.detection.length ? "Nothing unusual" : "Not fully watched"} look={!m.detection.length ? undefined : trouble ? "bad" : fine === m.detection.length ? "good" : "warn"}
          text={m.detection.length ? `${fine} of ${m.detection.length} connected apps look normal.` : "The app sends no data yet."} />}
        {mine && <State title="Problems in the last 7 days" href="/workbench" link="Open the Workbench" value={String(recent.length)} look={unseen ? "warn" : undefined} text={recent.length ? `${unseen} not taken by anybody yet.` : "No incident was opened."} />}
        {m && <State title="Alarm" href="/monitoring" link="Change it" value={channels || "Nobody is told"} look={channels ? "good" : "warn"} text={channels ? "Your team gets a message when something serious breaks." : "Connect Slack or email."} />}
      </div>
      {mine && mine.length > 0 && (
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[620px] text-left text-sm">
            <caption className="px-5 pb-2 pt-4 text-left font-semibold">Latest incidents</caption>
            <thead><tr className="border-b border-line text-xs text-ink-muted"><th scope="col" className="px-5 py-2 font-medium">Problem</th><th scope="col" className="py-2 pr-4 font-medium">How serious</th><th scope="col" className="py-2 pr-4 font-medium">Opened (UTC)</th><th scope="col" className="py-2 pr-5 font-medium">Who takes care</th></tr></thead>
            <tbody>
              {mine.slice(0, 5).map((i) => (
                <tr key={i.id} className="border-b border-line last:border-0">
                  <th scope="row" className="px-5 py-3 font-medium"><Link href={`/workbench?incident=${encodeURIComponent(i.id)}`} className="underline-offset-4 hover:underline">{i.title}</Link>{i.scope?.source === "synthetic" && <span className="badge ml-2">Test data</span>}</th>
                  <td className="py-3 pr-4">{i.severity ? <span className={`badge ${/crit|high/i.test(i.severity) ? "badge-bad" : ""}`}>{i.severity[0].toUpperCase() + i.severity.slice(1)}</span> : "-"}</td>
                  <td className="whitespace-nowrap py-3 pr-4 text-ink-muted">{i.createdAt!.slice(0, 16).replace("T", " ")}</td>
                  <td className="py-3 pr-5">{i.ack ? i.ack.by : <span className="text-ink-muted">Nobody yet</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
