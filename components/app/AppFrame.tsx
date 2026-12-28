import { cookies } from "next/headers";
import type { Org, OrgRef } from "@/lib/session";
import { Shell, type Page } from "./Shell";

/** The frame of every page of the platform. The chosen theme comes with the request, so the first paint is already right. */
export async function AppFrame(props: { active: Page; user: { name: string; email: string } | null; org?: Org | null; orgs?: OrgRef[]; children: React.ReactNode }) {
  const mode = (await cookies()).get("aegis-theme")?.value === "dark" ? "dark" : "light";
  return <Shell {...props} org={props.org ?? null} orgs={props.orgs ?? []} initialMode={mode} />;
}
