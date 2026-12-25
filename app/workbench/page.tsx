import { Workbench } from "@/components/Workbench";
import { getSession, requireCompany } from "@/lib/session";

export const metadata = { title: "Workbench | AEGIS" };
export const dynamic = "force-dynamic";

export default async function WorkbenchPage() {
  const s = await getSession();
  requireCompany(s);
  return s.mode === "user" ? <Workbench key={s.org?.id} user={s.user} org={s.org} orgs={s.orgs} /> : <Workbench />;
}
