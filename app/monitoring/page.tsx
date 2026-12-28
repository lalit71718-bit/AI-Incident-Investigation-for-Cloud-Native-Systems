import { redirect } from "next/navigation";
import { Monitoring } from "@/components/Monitoring";
import { AppHeader } from "@/components/PlatformDashboard";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Monitoring | AEGIS" };
export const dynamic = "force-dynamic";

export default async function MonitoringPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <div className="surface-cream min-h-screen text-[#050505]">
      <AppHeader active="monitoring" user={s.user} org={s.org} orgs={s.orgs} />
      <main className="mx-auto max-w-[900px] px-5 py-8 md:px-8">
        <span className="badge badge-ink">MONITORING</span>
        <h1 className="font-display mb-2 mt-3 text-3xl md:text-4xl">Is your platform working?</h1>
        <p className="mb-6 max-w-2xl text-sm text-[rgba(5,5,5,0.68)]">AEGIS looks from outside, from inside, and at your code changes. When something breaks it opens an incident and tells your team.</p>
        <Monitoring key={s.org.id} orgId={s.org.id} server={backendUrl() ?? ""} />
      </main>
    </div>
  );
}
