import { redirect } from "next/navigation";
import { Workbench } from "@/components/Workbench";
import { getSession } from "@/lib/session";

export const metadata = { title: "Workbench | AEGIS" };
export const dynamic = "force-dynamic";

export default async function WorkbenchPage() {
  const s = await getSession();
  if (s.mode === "anon") redirect("/login");
  return <Workbench user={s.mode === "user" ? s.user : null} />;
}
