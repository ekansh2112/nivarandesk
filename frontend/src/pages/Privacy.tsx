export default function Privacy() {
  return (
    <article className="max-w-3xl space-y-4">
      <h1 className="font-serif text-3xl">Privacy Policy</h1>
      <p className="text-sm text-ink/60">Last updated: 27 December 2026</p>
      <p>
        NivaranDesk is designed so that we <strong>never store</strong> raw case text, UAN, Aadhaar, PAN,
        phone numbers, email addresses, or bank account numbers in our database or logs.
      </p>
      <h2 className="font-serif text-2xl">What we collect</h2>
      <ul className="list-disc pl-5 space-y-1">
        <li>
          A random first-party device ID in your browser (localStorage). We store only a SHA-256 hash of
          it, salted, to meter three free Escalation Packs per device per calendar month.
        </li>
        <li>
          A SHA-256 hash of your IP address (salted) for the same metering (nine packs per IP per month)
          and for sliding-window rate limits. The raw IP is not stored.
        </li>
        <li>
          Anonymous yes/no feedback. Optional comments are PII-redacted before insert.
        </li>
        <li>Aggregate event counts (gate checks, packs generated) with no personal identifiers.</li>
      </ul>
      <h2 className="font-serif text-2xl">LLM processing</h2>
      <p>
        When you generate an Escalation Pack, a PII redactor strips identifiers before any text is sent
        to Google Gemini. Drafts come back with placeholders such as [INSERT YOUR UAN]. Production
        traffic should run on Gemini Paid Tier (no training on prompts). Ingestion/OCR of public
        circulars is a separate offline pipeline.
      </p>
      <h2 className="font-serif text-2xl">Cookies</h2>
      <p>
        We do not use advertising cookies in Phase 2. The device ID lives in localStorage. If AdSense is
        added later on explainer pages, this policy will be updated with cookie disclosures.
      </p>
      <h2 className="font-serif text-2xl">Contact</h2>
      <p>
        Questions:{" "}
        <a className="underline" href="mailto:ekanshgupta2112@gmail.com">
          ekanshgupta2112@gmail.com
        </a>
        .
      </p>
    </article>
  );
}
