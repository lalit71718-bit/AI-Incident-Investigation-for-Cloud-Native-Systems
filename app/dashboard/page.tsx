import { redirect } from "next/navigation";
import { PlatformDashboard, type Platform } from "@/components/PlatformDashboard";
import { backendJson, getSession } from "@/lib/session";

export const metadata = { title: "Dashboard | AEGIS" };
export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  const s = await getSession();
  if (s.mode === "anon") redirect("/login");

  if (s.mode === "no-backend") {
    return <PlatformDashboard user={null} platform={null} notice="Local mode: no backend is connected, so there is no login and no platform confidence data. Set BACKEND_URL to see them. The workbench still works with its built-in offline analyzer." />;
  }
  if (s.mode === "error") {
    return <PlatformDashboard user={null} platform={null} notice={`The server did not answer (${s.message}). The free API may be waking up: reload in a minute.`} />;
  }
  const platform = await backendJson<Platform>("/api/platform");
  return <PlatformDashboard user={s.mode === "user" ? s.user : null} platform={platform} />;
}
