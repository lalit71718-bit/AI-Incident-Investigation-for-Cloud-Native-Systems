import { AppFrame } from "@/components/app/AppFrame";
import { Workbench } from "@/components/Workbench";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Workbench | AEGIS" };
export const dynamic = "force-dynamic";

export default async function WorkbenchPage({ searchParams }: { searchParams: Promise<{ incident?: string | string[] }> }) {
  const [s, { incident }] = await Promise.all([getSession(), searchParams]);
  const start = typeof incident === "string" ? incident : undefined; // from the link in an alert
  requireCompany(s, start && `/workbench?incident=${start}`);
  return s.mode === "user" ? <AppFrame active="workbench" user={s.user} org={s.org} orgs={s.orgs}><Workbench key={s.org?.id} user={s.user} org={s.org} orgs={s.orgs} start={start} /></AppFrame>
    : <AppFrame active="workbench" user={null}><Workbench start={start} /></AppFrame>;
}
