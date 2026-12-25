import { redirect } from "next/navigation";
import { PlatformDashboard, type Platform } from "@/components/PlatformDashboard";
import { backendJson, backendUrl, getSession } from "@/lib/session";

export const metadata = { title: "Dashboard | AEGIS" };
export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  // Asked at the same time: waiting for one before the other doubled the delay.
  const [s, platform] = await Promise.all([getSession(), backendUrl() ? backendJson<Platform>("/api/platform") : null]);
  if (s.mode === "anon") redirect("/login");

  if (s.mode === "no-backend") {
    return <PlatformDashboard user={null} platform={null} notice="Local mode: no backend is connected, so there is no login and no platform confidence data. Set BACKEND_URL to see them. The workbench still works with its built-in offline analyzer." />;
  }
  if (s.mode === "error") {
    return <PlatformDashboard user={null} platform={null} notice={`The server did not answer (${s.message}). The free API may be waking up: reload in a minute.`} />;
  }
  return <PlatformDashboard user={s.mode === "user" ? s.user : null} platform={platform} />;
}
