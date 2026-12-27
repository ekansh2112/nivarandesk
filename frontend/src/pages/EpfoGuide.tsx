import { Link } from "react-router-dom";

const CODES = [
  {
    title: "Father / husband name mismatch",
    body: "EPFO FAQ Q.278: if father/husband name in UAN differs from Aadhaar, the claim is likely to be rejected until a Joint Declaration is filed through the employer (or an authorised official for a closed establishment).",
    href: "https://www.epfindia.gov.in/site_en/FAQ.php",
  },
  {
    title: "Date of Exit missing (Form 13 transfer)",
    body: "FAQ Q.185–186: DoE of the previous employment is mandatory for online transfer. Mark Exit on the Member Portal after two months of leaving, via Aadhaar OTP. DoE cannot be changed once submitted.",
    href: "https://unifiedportal-mem.epfindia.gov.in/memberinterface/",
  },
  {
    title: "KYC / UAN not seeded",
    body: "FAQ Q.113 and Q.183: online Form 19, 10C, 31 and Form 13 need an activated UAN with Aadhaar and bank KYC approved by the employer.",
    href: "https://www.epfindia.gov.in/site_en/FAQ.php",
  },
  {
    title: "Pending beyond 20 days",
    body: "FAQ Q.128 / EPF Scheme: claims complete in all respects are to be settled within 20 days. After that, file EPFiGMS. Penal interest at 12% p.a. may apply for delay without sufficient cause.",
    href: "https://www.epfindia.gov.in/site_en/FAQ.php",
  },
  {
    title: "EPFiGMS closed without reasons",
    body: "Next channels: CPGRAMS (pgportal.gov.in) and an RTI under Section 6(1) to the CPIO seeking file notings.",
    href: "https://epfigms.gov.in/",
  },
];

export default function EpfoGuide() {
  return (
    <article className="max-w-3xl space-y-4">
      <p className="text-xs uppercase tracking-widest text-saffron">Explainer · zero LLM cost</p>
      <h1 className="font-serif text-3xl">Top EPFO rejection and stuck reasons</h1>
      <p>
        These pages summarise official EPFO FAQs and the Citizen&apos;s Charter. They are not a
        substitute for the circular.{" "}
        <Link className="underline" to="/">
          Check your dates
        </Link>{" "}
        with the free procedural gate.
      </p>
      <ul className="space-y-4">
        {CODES.map((c) => (
          <li key={c.title} className="rounded-2xl border border-ink/10 bg-white p-4">
            <h2 className="font-serif text-xl">{c.title}</h2>
            <p className="mt-2 text-sm">{c.body}</p>
            <a className="mt-2 inline-block text-sm text-teal underline" href={c.href}>
              Official source
            </a>
          </li>
        ))}
      </ul>
      <p className="disclaimer">
        Independent informational page. Not legal advice. Not affiliated with EPFO.
      </p>
    </article>
  );
}
