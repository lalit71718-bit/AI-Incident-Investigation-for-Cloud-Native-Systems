import Link from "next/link";

/** What an engineer sees after a search. An example, and it says so. */
function ExampleIncident() {
  const services = [["website", "Has trouble because of it", "badge-warn"], ["orders", "Has trouble because of it", "badge-warn"], ["payment", "Likely cause", "badge-bad"]];
  return (
    <figure className="panel min-w-0 overflow-hidden shadow-[0_24px_48px_-28px_rgba(17,24,39,0.35)]">
      <figcaption className="flex items-center justify-between gap-3 border-b border-line px-5 py-3 text-xs text-ink-muted"><span>Incident</span><span className="badge">Example</span></figcaption>
      <div className="space-y-5 p-5 text-sm">
        <div>
          <p className="text-base font-semibold">Customers cannot pay</p>
          <p className="mt-0.5 text-xs text-ink-muted">Started 10:42. The team got a message in Slack.</p>
        </div>
        <ol className="space-y-2">
          {services.map(([name, word, look]) => (
            <li key={name} className="flex items-center justify-between gap-3 rounded-lg border border-line px-3 py-2"><span className="font-medium">{name}</span><span className={`badge ${look}`}>{word}</span></li>
          ))}
        </ol>
        <div>
          <p className="font-semibold">Proof</p>
          <ul className="mt-1.5 space-y-1.5 text-ink-muted">
            <li>42 of 42 requests that failed ended in payment.</li>
            <li>The first error message came from payment.</li>
            <li>payment was changed 3 minutes before.</li>
          </ul>
        </div>
        <p className="rounded-lg bg-accent-soft px-3 py-2.5"><b>Next step:</b> take back the last change of payment. A person has to approve it.</p>
      </div>
    </figure>
  );
}

export function Hero() {
  return (
    <section className="border-b border-line bg-white px-5 py-16 md:px-8 md:py-24">
      <div className="mx-auto grid max-w-[1160px] items-center gap-12 lg:grid-cols-[1.1fr_1fr] [&>*]:min-w-0">
        <div>
          <h1 className="font-display text-4xl leading-[1.1] md:text-[54px]">When your app breaks, know which part broke it.</h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-ink-muted">
            A modern app has many small parts. When one breaks, others fail too, and engineers search for hours. AEGIS watches the app, names the likely cause and shows the proof.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/dashboard" className="btn-primary">Open AEGIS</Link>
            <a href="#how" className="btn-secondary">See how it works</a>
          </div>
        </div>
        <ExampleIncident />
      </div>
    </section>
  );
}
