import type { PageId } from "../workbench/pages";

// One small line-icon set for the platform: 20 px grid, one stroke width, always beside a word or with a name on its button.
const I = ({ d }: { d: string }) => <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
export const DashboardIcon = () => <I d="M3 3.5h6v7H3zM11 3.5h6v4h-6zM11 9.5h6v7h-6zM3 12.5h6v4H3z" />;
export const TelemetryIcon = () => <I d="M2.5 11h3l2-6 4 11 2.5-7 1 2h2.5" />;
export const MonitoringIcon = () => <I d="M10 17s6.5-3.2 6.5-8V4.800L10 3 3.5 4.800V9c0 4.8 6.5 8 6.5 8zM7.3 9.800l2 2 3.5-3.8" />;
export const RehearsalIcon = () => <I d="M3 3.5h5v5H3zM12 3.5h5v5h-5zM3 11.5h5v5H3zM12.5 14l1.700 1.700 3-3.400" />;
export const CompanyIcon = () => <I d="M3.5 17V4.500h7V17M10.5 8.500h6V17M2.5 17h15M6 7.500h2M6 10.500h2M6 13.500h2M13 11.500h1.500M13 14h1.5" />;
export const SearchIcon = () => <I d="M9 14.500a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11zM13 13l4 4" />;
export const SunIcon = () => <I d="M10 13.200a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.400zM10 2.500v1.500M10 16v1.500M2.5 10H4M16 10h1.500M4.7 4.700l1 1M14.3 14.300l1 1M4.7 15.300l1-1M14.3 5.700l1-1" />;
export const MoonIcon = () => <I d="M16.5 11.700A6.7 6.7 0 0 1 8.3 3.500a6.7 6.7 0 1 0 8.2 8.200z" />;
export const SignOutIcon = () => <I d="M8 3.500H4v13h4M12.5 6.5 16 10l-3.5 3.500M16 10H7.5" />;
export const ArrowIcon = () => <I d="M7.5 4.5 13 10l-5.5 5.5" />;
const PAGE: Record<PageId, string> = {
  incident: "M10 3 17.500 16.500H2.500zM10 8v4M10 14.300v.1",
  "service-map": "M4 5.500a1.800 1.800 0 1 0 0-3.600 1.800 1.800 0 0 0 0 3.600zM16 11.800a1.800 1.800 0 1 0 0-3.600 1.800 1.800 0 0 0 0 3.600zM5 18a1.800 1.800 0 1 0 0-3.600A1.800 1.800 0 0 0 5 18zM5.700 4.700l8.700 4.500M6.600 15.300l7.900-4.500",
  timeline: "M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM10 6v4l2.800 1.800",
  investigation: "M9 14.500a5.500 5.500 0 1 0 0-11 5.500 5.500 0 0 0 0 11zM13 13l4 4M9 6.500v5M6.500 9h5",
  evidence: "M5 2.500h7l3.500 3.500v11.500H5zM12 2.500V6h3.500M7.500 10h5M7.500 13.500h5",
  "ai-agent": "M10 2.500l1.700 4.800 4.800 1.700-4.800 1.700L10 15.500l-1.700-4.800L3.500 9l4.800-1.700zM15.500 13.500v4M13.500 15.500h4",
  approval: "M10 17a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM6.800 10.200l2.200 2.200 4.200-4.600",
  remediation: "M12.500 3.200a4 4 0 0 0-3.900 5.300l-5.400 5.400a1.700 1.700 0 0 0 2.400 2.400l5.400-5.400a4 4 0 0 0 5.300-4.700l-2.400 2.200-2.100-.5-.5-2.100 2.200-2.300a4 4 0 0 0-1-.3z",
  related: "M8 3.500h8.500V12H8zM12 12v4.500H3.500V8H8",
  "audit-log": "M7 5h9.500M7 10h9.500M7 15h9.500M3.500 5h.1M3.500 10h.1M3.500 15h.1",
  evaluation: "M3 17h14M5 17v-5M10 17V4M15 17V8.500",
};
export const PageIcon = ({ id }: { id: PageId }) => <I d={PAGE[id]} />;
