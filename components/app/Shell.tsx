"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { AppShell } from "@astryxdesign/core/AppShell";
import { CommandPalette } from "@astryxdesign/core/CommandPalette";
import { LinkProvider } from "@astryxdesign/core/Link";
import { SideNav, SideNavItem, SideNavSection } from "@astryxdesign/core/SideNav";
import { Theme } from "@astryxdesign/core/theme";
import { createStaticSource } from "@astryxdesign/core/Typeahead";
import { makeApi } from "@/lib/api";
import type { Org, OrgRef } from "@/lib/session";
import { aegisTheme } from "@/theme/aegis";
import { Logo } from "../Logo";
import { SetupHint } from "@/components/SetupHint";
import { OrgSwitcher } from "../OrgSwitcher";
import { hrefOf, MENU, pageOf, PHASES } from "../workbench/pages";
import { CompanyIcon, DashboardIcon, MonitoringIcon, MoonIcon, PageIcon, RehearsalIcon, SearchIcon, SignOutIcon, SunIcon, TelemetryIcon } from "./icons";

export type Page = "dashboard" | "workbench" | "telemetry" | "monitoring" | "rehearsal" | "company" | "start";
type Entry = { label: string; href: string; icon: React.ReactNode; company?: boolean };
const GROUPS: { title: string; items: Entry[] }[] = [
  { title: "", items: [{ label: "Dashboard", href: "/dashboard", icon: <DashboardIcon /> }] },
  ...PHASES.map((title) => ({ title, items: MENU.filter((p) => p.phase === title).map((p) => ({ label: p.label, href: hrefOf(p.id), icon: <PageIcon id={p.id} /> })) })),
  { title: "Platform", items: [{ label: "Telemetry", href: "/telemetry", icon: <TelemetryIcon /> }, { label: "Monitoring", href: "/monitoring", icon: <MonitoringIcon />, company: true }, { label: "Rehearsal", href: "/rehearsal", icon: <RehearsalIcon />, company: true }, { label: "Company", href: "/company", icon: <CompanyIcon />, company: true }] },
];

type Mode = "light" | "dark";
type Found = { id: string; label: string; auxiliaryData: { group: string } };

/** Pages, incidents and the theme, from the keyboard. The incidents are asked for only when somebody opens it. */
function QuickSearch({ open, onOpen, org, pages, mode, onMode }: { open: boolean; onOpen: (open: boolean) => void; org: Org | null; pages: Entry[]; mode: Mode; onMode: () => void }) {
  const router = useRouter();
  const [incidents, setIncidents] = useState<{ id: string; title: string; source: string }[]>([]);
  useEffect(() => {
    if (!open) return;
    let live = true;
    makeApi(org?.id).get("/api/investigate").then((d) => { if (live) setIncidents(d.incidents); }, () => {}); // without incidents the pages can still be found
    return () => { live = false; };
  }, [open, org?.id]);
  useEffect(() => { // Enter opens the first result when nobody has moved to another one with the arrow keys
    if (!open) return;
    const enter = (e: KeyboardEvent) => {
      const field = e.target as HTMLInputElement;
      if (e.key !== "Enter" || e.isComposing || field.getAttribute?.("role") !== "combobox" || !field.value.trim() || field.getAttribute("aria-activedescendant")) return;
      const first = field.closest("dialog, [role=dialog]")?.querySelector<HTMLElement>("[role=option]");
      if (first) { e.preventDefault(); e.stopPropagation(); first.click(); }
    };
    document.addEventListener("keydown", enter, true);
    return () => document.removeEventListener("keydown", enter, true);
  }, [open]);
  const source = useMemo(() => createStaticSource<Found>([
    ...pages.map((p) => ({ id: p.href, label: p.label, auxiliaryData: { group: "Page" } })),
    { id: "theme", label: mode === "dark" ? "Use the light theme" : "Use the dark theme", auxiliaryData: { group: "Setting" } },
    ...incidents.map((i) => ({ id: `/workbench?incident=${i.id}`, label: i.title, auxiliaryData: { group: i.source === "submitted" ? "Incident" : "Sample" } })),
  ]), [pages, incidents, mode]);
  return (
    <CommandPalette isOpen={open} onOpenChange={onOpen} searchSource={source} label="Quick search" emptySearchText="Nothing found. Try a service or a page."
      renderItem={(item) => <span className="flex w-full items-center justify-between gap-4"><span className="truncate">{item.label}</span><span className="shrink-0 text-[13px] text-ui-ink2">{item.auxiliaryData?.group}</span></span>}
      onValueChange={(id) => { onOpen(false); if (id === "theme") onMode(); else if (id) router.push(id); }} />
  );
}

export function Shell({ active, user, org, orgs, initialMode, children }: { active: Page; user: { name: string; email: string } | null; org: Org | null; orgs: OrgRef[]; initialMode: Mode; children: React.ReactNode }) {
  const [mode, setMode] = useState<Mode>(initialMode);
  const [search, setSearch] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const path = usePathname(), here = active === "workbench" ? hrefOf(pageOf(path).id) : `/${active}`;
  const incident = useSearchParams().get("incident"), about = active === "workbench" && incident ? `?incident=${encodeURIComponent(incident)}` : ""; // the other pages open with the same incident
  const change = () => setMode((m) => {
    const next = m === "dark" ? "light" : "dark";
    document.cookie = `aegis-theme=${next}; path=/; max-age=31536000; samesite=lax`;
    return next;
  });
  useEffect(() => { document.documentElement.style.colorScheme = mode; return () => { document.documentElement.style.colorScheme = ""; }; }, [mode]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch((s) => !s); } };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  async function leave() {
    setLeaving(true);
    try { await fetch("/api/auth/logout", { method: "POST" }); } finally { window.location.assign("/login"); }
  }
  const groups = GROUPS.map((g) => ({ ...g, items: g.items.filter((i) => org || !i.company) })).filter((g) => g.items.length);
  const nav = (
    <SideNav
      header={<Link href="/" aria-label="AEGIS landing page" className="mx-2 my-1 inline-flex w-fit rounded-md"><Logo className="h-7" tone={mode === "dark" ? "cream" : undefined} /></Link>}
      topContent={<div className="flex flex-col gap-2"><OrgSwitcher org={org} orgs={orgs} /><button type="button" onClick={() => setSearch(true)} aria-keyshortcuts="Meta+K Control+K" className="flex h-9 w-full items-center gap-2 rounded-lg border border-ui-line bg-ui-panel px-2.5 text-sm text-ui-ink2 hover:border-ui-line2 hover:text-ui-ink"><SearchIcon /> <span className="flex-1 text-left">Search</span><kbd className="font-sans text-xs">⌘K</kbd></button></div>}
      footer={(
        <div className="flex items-center gap-1 border-t border-ui-line px-2 py-2.5 text-sm">
          {user && <p className="min-w-0 flex-1 px-1 leading-snug"><span className="block truncate font-semibold">{user.name}</span><span className="block truncate text-[13px] text-ui-ink2" title={user.email}>{org ? org.roleLabel : user.email}</span></p>}
          <button type="button" onClick={change} aria-label={mode === "dark" ? "Light theme" : "Dark theme"} title={mode === "dark" ? "Light theme" : "Dark theme"} className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-ui-ink2 hover:bg-ui-hover hover:text-ui-ink">{mode === "dark" ? <SunIcon /> : <MoonIcon />}</button>
          {user && <button type="button" onClick={leave} disabled={leaving} aria-label="Sign out" title="Sign out" className="grid h-9 w-9 shrink-0 place-items-center rounded-lg text-ui-ink2 hover:bg-ui-hover hover:text-ui-ink disabled:opacity-60"><SignOutIcon /></button>}
        </div>
      )}>
      {groups.map((g) => {
        const items = g.items.map((i) => <SideNavItem key={i.href} label={i.label} href={i.href.startsWith("/workbench") ? i.href + about : i.href} icon={i.icon} isSelected={i.href === here} />);
        return g.title ? <SideNavSection key={g.title} title={g.title}>{items}</SideNavSection> : items;
      })}
    </SideNav>
  );
  return (
    <Theme theme={aegisTheme} mode={mode}>
      <LinkProvider component={Link}>
        <div className="aegis-app min-h-screen bg-ui-bg text-ui-ink">
          <AppShell height="auto" variant="section" sideNav={nav} mobileNav={{ breakpoint: "lg" }}>{org && active !== "start" && <SetupHint key={org.id} orgId={org.id} />}{children}</AppShell>
        </div>
        <QuickSearch open={search} onOpen={setSearch} org={org} pages={groups.flatMap((g) => g.items)} mode={mode} onMode={change} />
      </LinkProvider>
    </Theme>
  );
}

/** Title, short text and the actions of a page: the same place and the same size everywhere. */
export function PageHead({ title, text, children }: { title: string; text?: React.ReactNode; children?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-4 pb-5 pt-6">
      <div className="min-w-0"><h1 className="font-display text-[1.75rem] leading-tight">{title}</h1>{text && <p className="mt-1 max-w-[70ch] text-[15px] leading-relaxed text-ui-ink2">{text}</p>}</div>
      {children && <div className="flex flex-wrap items-center gap-2">{children}</div>}
    </div>
  );
}
