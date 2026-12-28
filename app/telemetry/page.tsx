import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
import { Telemetry } from "@/components/Telemetry";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Telemetry | AEGIS" };
export const dynamic = "force-dynamic";

export default async function TelemetryPage() {
  const s = await getSession();
  requireCompany(s);
  const signedIn = s.mode === "user" ? { user: s.user, org: s.org, orgs: s.orgs } : { user: null };
  return (
    <AppFrame active="telemetry" {...signedIn}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7">
        <PageHead title="What your app tells us" text="Messages (logs), numbers (metrics) and the path of requests (traces). Passwords and email addresses are hidden when AEGIS recognises them." />
        {s.mode === "no-backend" ? <p role="status" className="panel px-4 py-3 text-sm">Local mode: telemetry needs the backend and its database. Set BACKEND_URL.</p>
          : s.mode === "error" ? <p role="status" className="panel px-4 py-3 text-sm">The server did not answer ({s.message}). The free API may be waking up: reload in a minute.</p>
          : <Telemetry key={s.mode === "user" ? s.org?.id : "open"} orgId={s.mode === "user" ? s.org?.id : null} intake={`${backendUrl()}/api/otlp`} />}
      </div>
    </AppFrame>
  );
}
