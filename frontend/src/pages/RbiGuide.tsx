import { Link } from "react-router-dom";

export default function RbiGuide() {
  return (
    <article className="max-w-3xl space-y-4">
      <p className="text-xs uppercase tracking-widest text-saffron">Explainer · zero LLM cost</p>
      <h1 className="font-serif text-3xl">RBI RB-IOS 2026: the 30-day rule</h1>
      <p>
        The Reserve Bank – Integrated Ombudsman Scheme, 2026 came into force on{" "}
        <strong>1 July 2026</strong> and replaced RB-IOS, 2021 for new complaints. Complaints
        received before that date stay on the 2021 scheme.
      </p>
      <ol className="list-decimal space-y-3 pl-5">
        <li>
          Complain in writing to the bank / NBFC / PPI / CIC first and keep the acknowledgement
          (Clause 10(1)(e)).
        </li>
        <li>
          Wait <strong>30 days</strong> (or a longer RBI / NPCI / card-network timeline) unless you
          already have an unsatisfactory reply (Clause 10(1)(f)).
        </li>
        <li>
          File on{" "}
          <a className="underline" href="https://cms.rbi.org.in">
            cms.rbi.org.in
          </a>{" "}
          within 90 days of that timeline or the last communication from the bank / NBFC (Clause 10(1)(g)).
        </li>
        <li>
          Your complaint to the bank / NBFC itself must be within the Limitation Act, 1963 (Clause 10(1)(l)).
        </li>
      </ol>
      <p>
        Proceedings are summary (Clause 14). The Ombudsman may close a complaint on the grounds in
        Clause 14(8), including settlement, withdrawal, or objections without merit.
      </p>
      <p>
        Official scheme:{" "}
        <a
          className="underline"
          href="https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf"
        >
          SCHEME16012026_A.pdf
        </a>
        . FAQ (1 July 2026):{" "}
        <a
          className="underline"
          href="https://m.rbi.org.in/commonperson/English/Scripts/FAQs.aspx?Id=3407"
        >
          RBI FAQ Id=3407
        </a>
        .
      </p>
      <p>
        <Link className="underline" to="/">
          Run the free 30-day calculator
        </Link>{" "}
        — it does not call an LLM.
      </p>
      <p className="disclaimer">
        Independent informational page. Not legal advice. Not affiliated with RBI.
      </p>
    </article>
  );
}
