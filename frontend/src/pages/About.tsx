export default function About() {
  return (
    <article className="prose-nd max-w-3xl space-y-4">
      <h1 className="font-serif text-3xl">About NivaranDesk</h1>
      <p>
        NivaranDesk is an independent informational drafting tool for people stuck on an Employees&apos;
        Provident Fund claim or a bank / UPI / NBFC complaint. It combines a deterministic procedural
        gate (the EPFO 20-day Citizen&apos;s Charter and the RBI RB-IOS 2026 30-day rule) with retrieval
        over official circulars.
      </p>
      <p>
        It is <strong>not</strong> legal advice, not a law firm, and{" "}
        <strong>not affiliated with EPFO, the Government of India, or the Reserve Bank of India</strong>.
        Always read the official circular linked in the result and file on the government portal yourself.
      </p>
      <h2 className="font-serif text-2xl">What v1 covers</h2>
      <ul className="list-disc pl-5">
        <li>EPFO member claims: Form 19, 10C, 31, Form 13 transfers, KYC / Joint Declaration, EPFiGMS → CPGRAMS → RTI.</li>
        <li>RBI RB-IOS 2026 (effective 1 July 2026), including the superseded 2021 scheme for older complaints.</li>
      </ul>
      <h2 className="font-serif text-2xl">Who built this</h2>
      <p>
        Built by Ekansh Gupta as a public-interest portfolio project. Contact:{" "}
        <a className="underline" href="mailto:ekanshgupta2112@gmail.com">
          ekanshgupta2112@gmail.com
        </a>
        .
      </p>
    </article>
  );
}
