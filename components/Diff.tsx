/** The changed lines of a program. The sign at the start says old or new, so that nobody has to see the colours. */
export function Diff({ text }: { text: string }) {
  return (
    <pre tabIndex={0} aria-label="Changed lines" className="font-mono-ui mt-2 max-h-72 overflow-auto rounded-lg border border-[rgba(17,24,39,0.15)] p-3 text-xs leading-5">
      <code className="block w-max min-w-full">{text.split("\n").map((l, i) => {
        const head = l.startsWith("+++") || l.startsWith("---") || l.startsWith("@@");
        return <span key={i} className={`block px-1 ${head ? "text-[rgba(17,24,39,0.68)]" : l[0] === "+" ? "bg-[rgba(29,107,67,0.16)]" : l[0] === "-" ? "bg-[rgba(163,38,28,0.14)]" : ""}`}>{l || " "}</span>;
      })}</code>
    </pre>
  );
}
