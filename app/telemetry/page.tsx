import { AppHeader } from "@/components/PlatformDashboard";
import { Telemetry } from "@/components/Telemetry";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Telemetry | AEGIS" };
export const dynamic = "force-dynamic";

export default async function TelemetryPage() {
  const s = await getSession();
  requireCompany(s);
  const signedIn = s.mode === "user" ? { user: s.user, org: s.org, orgs: s.orgs } : { user: null };
  return (
    <div className="surface-cream min-h-screen text-[#111827]">
      <AppHeader active="telemetry" {...signedIn} />
      <main className="mx-auto max-w-[1200px] px-5 py-8 md:px-8">
        <h1 className="font-display mb-1 text-2xl md:text-[28px]">What your app tells us</h1>
        <p className="mb-6 max-w-2xl text-sm text-[rgba(17,24,39,0.68)]">Messages (logs), numbers (metrics) and the path of requests (traces). Passwords and email addresses are hidden when AEGIS recognises them.</p>
        {s.mode === "no-backend" ? <p role="status" className="panel px-4 py-3 text-sm">Local mode: telemetry needs the backend and its database. Set BACKEND_URL.</p>
          : s.mode === "error" ? <p role="status" className="panel px-4 py-3 text-sm">The server did not answer ({s.message}). The free API may be waking up: reload in a minute.</p>
          : <Telemetry key={s.mode === "user" ? s.org?.id : "open"} orgId={s.mode === "user" ? s.org?.id : null} intake={`${backendUrl()}/api/otlp`} />}
      </main>
    </div>
  );
}
