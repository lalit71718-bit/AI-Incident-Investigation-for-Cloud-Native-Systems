// One small line-icon set for the platform: 20 px grid, one stroke width, always beside a word or with a name on its button.
const I = ({ d }: { d: string }) => <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={d} /></svg>;
export const DashboardIcon = () => <I d="M3 3.5h6v7H3zM11 3.5h6v4h-6zM11 9.5h6v7h-6zM3 12.5h6v4H3z" />;
export const WorkbenchIcon = () => <I d="M10 3v4M10 13v4M3 10h4M13 10h4M10 13a3 3 0 1 0 0-6 3 3 0 0 0 0 6z" />;
export const TelemetryIcon = () => <I d="M2.5 11h3l2-6 4 11 2.5-7 1 2h2.5" />;
export const MonitoringIcon = () => <I d="M10 17s6.5-3.2 6.5-8V4.800L10 3 3.5 4.800V9c0 4.8 6.5 8 6.5 8zM7.3 9.800l2 2 3.5-3.8" />;
export const CompanyIcon = () => <I d="M3.5 17V4.500h7V17M10.5 8.500h6V17M2.5 17h15M6 7.500h2M6 10.500h2M6 13.500h2M13 11.500h1.500M13 14h1.5" />;
export const SearchIcon = () => <I d="M9 14.500a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11zM13 13l4 4" />;
export const SunIcon = () => <I d="M10 13.200a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.400zM10 2.500v1.500M10 16v1.500M2.5 10H4M16 10h1.500M4.7 4.700l1 1M14.3 14.300l1 1M4.7 15.300l1-1M14.3 5.700l1-1" />;
export const MoonIcon = () => <I d="M16.5 11.700A6.7 6.7 0 0 1 8.3 3.500a6.7 6.7 0 1 0 8.2 8.200z" />;
export const SignOutIcon = () => <I d="M8 3.500H4v13h4M12.5 6.5 16 10l-3.5 3.500M16 10H7.5" />;
export const ArrowIcon = () => <I d="M7.5 4.5 13 10l-5.5 5.5" />;
