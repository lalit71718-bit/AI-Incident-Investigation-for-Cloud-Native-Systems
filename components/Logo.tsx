export function Logo({ className = "h-7", tone = "ink" }: { className?: string; tone?: "ink" | "cream" }) {
  const word = tone === "ink" ? "#111827" : "#ffffff";
  return (
    <svg viewBox="0 0 120 32" className={className} role="img" aria-label="AEGIS">
      <path d="M16 1 29 6v10c0 8-5.5 13.2-13 15C8.5 29.2 3 24 3 16V6L16 1Z" fill="#a3197f" />
      <path d="M10 20 16 9l6 11M12.2 16.5h7.6" stroke="#ffffff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" fill="none" />
      <text
        x="38"
        y="23"
        fill={word}
        fontFamily="var(--font-sans), system-ui, sans-serif"
        fontWeight="700"
        fontSize="20"
        letterSpacing="0.8"
      >
        AEGIS
      </text>
    </svg>
  );
}
