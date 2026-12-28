import { redirect } from "next/navigation";
import { Monitoring } from "@/components/Monitoring";
import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
import { backendUrl, getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Monitoring | AEGIS" };
export const dynamic = "force-dynamic";

export default async function MonitoringPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <AppFrame active="monitoring" user={s.user} org={s.org} orgs={s.orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7">
        <PageHead title="Monitoring" text="AEGIS looks from outside, from inside, and at your code changes. When something breaks, it opens an incident and tells your team." />
        <Monitoring key={s.org.id} orgId={s.org.id} server={backendUrl() ?? ""} />
      </div>
    </AppFrame>
  );
}
