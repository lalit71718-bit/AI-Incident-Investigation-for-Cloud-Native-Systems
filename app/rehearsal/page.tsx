import { redirect } from "next/navigation";
import { AppFrame } from "@/components/app/AppFrame";
import { PageHead } from "@/components/app/Shell";
import { Rehearsal } from "@/components/Rehearsal";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Failure rehearsal | AEGIS" };
export const dynamic = "force-dynamic";

export default async function RehearsalPage() {
  const s = await getSession();
  requireCompany(s);
  if (s.mode !== "user" || !s.org) redirect("/dashboard");
  return (
    <AppFrame active="rehearsal" user={s.user} org={s.org} orgs={s.orgs}>
      <div className="mx-auto max-w-[1440px] px-4 pb-12 md:px-7">
        <PageHead title="Failure rehearsal" text="If a service fails tomorrow, will you be able to find the cause? AEGIS adds pretend failures to a copy of your normal data and investigates each one. Nothing in your system is touched." />
        <Rehearsal key={s.org.id} orgId={s.org.id} />
      </div>
    </AppFrame>
  );
}
