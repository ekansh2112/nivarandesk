import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import WakeBanner from "../components/WakeBanner";
import {
  type CreditsOut,
  type DraftOut,
  type GateOut,
  type GatePayload,
  type Track,
  getCredits,
  pingHealth,
  postDraft,
  postFeedback,
  postFollowup,
  postGate,
} from "../lib/api";
import { trackEvent } from "../lib/analytics";

type ClaimStatus = "pending" | "rejected" | "settled" | "not_filed";

export default function Home() {
  const [track, setTrack] = useState<Track>("EPFO");
  const [summary, setSummary] = useState("");
  const [credits, setCredits] = useState<CreditsOut | null>(null);
  const [busy, setBusy] = useState<"gate" | "draft" | "follow" | null>(null);
  // Synchronous re-entry guard: state updates are async, so a fast double click could start two requests.
  const busyRef = useRef(false);
  const [error, setError] = useState<string | null>(null);
  const [gate, setGate] = useState<GateOut | null>(null);
  const [pack, setPack] = useState<DraftOut | null>(null);
  const [followup, setFollowup] = useState("");
  const [followupNotice, setFollowupNotice] = useState<string | null>(null);
  const [followupUsed, setFollowupUsed] = useState(false);
  const [feedbackSent, setFeedbackSent] = useState(false);

  const [claimType, setClaimType] = useState("form19");
  const [claimStatus, setClaimStatus] = useState<ClaimStatus>("pending");
  const [claimFiled, setClaimFiled] = useState("");
  const [kyc, setKyc] = useState<"yes" | "no" | "unknown">("unknown");
  const [doe, setDoe] = useState<"yes" | "no" | "unknown">("unknown");
  const [fatherMismatch, setFatherMismatch] = useState(false);
  const [epfigmsClosed, setEpfigmsClosed] = useState(false);

  const [entity, setEntity] = useState("bank");
  const [bankDate, setBankDate] = useState("");
  const [reply, setReply] = useState(false);
  const [replyDate, setReplyDate] = useState("");
  const [causeDate, setCauseDate] = useState("");
  const [alreadyAtOmbudsman, setAlreadyAtOmbudsman] = useState(false);

  useEffect(() => {
    pingHealth().catch(() => undefined);
    getCredits()
      .then(setCredits)
      .catch(() => undefined);
  }, []);

  const payload: GatePayload = useMemo(() => {
    const base: GatePayload = { track, summary: summary.slice(0, 2000) };
    if (track === "EPFO") {
      base.claim_type = claimType;
      base.claim_status = claimStatus;
      if (claimFiled) base.claim_filed_date = claimFiled;
      if (kyc !== "unknown") base.kyc_seeded = kyc === "yes";
      if (doe !== "unknown") base.doe_present = doe === "yes";
      base.father_name_mismatch = fatherMismatch;
      base.epfigms_closed_unsatisfactory = epfigmsClosed;
    } else {
      base.entity_type = entity;
      if (bankDate) base.bank_complaint_date = bankDate;
      base.bank_reply_received = reply;
      if (replyDate) base.bank_reply_date = replyDate;
      if (causeDate) base.cause_of_action_date = causeDate;
      if (alreadyAtOmbudsman) base.already_at_ombudsman = true;
    }
    return base;
  }, [
    track,
    summary,
    claimType,
    claimStatus,
    claimFiled,
    kyc,
    doe,
    fatherMismatch,
    epfigmsClosed,
    entity,
    bankDate,
    reply,
    replyDate,
    causeDate,
    alreadyAtOmbudsman,
  ]);

  async function runGate() {
    if (busyRef.current) return;
    busyRef.current = true;
    trackEvent("gate_started", { track, action: "gate" });
    setError(null);
    setBusy("gate");
    try {
      const out = await postGate(payload);
      setGate(out);
      setPack(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Eligibility check failed");
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  }

  async function runDraft() {
    if (busyRef.current) return;
    busyRef.current = true;
    trackEvent("gate_started", { track, action: "draft" });
    setError(null);
    setFollowupNotice(null);
    setBusy("draft");
    try {
      const out = await postDraft(payload);
      setPack(out);
      setFollowupUsed(false);
      if (out.gate) setGate(out.gate);
      if (out.credits) setCredits(out.credits);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Draft failed");
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  }

  async function runFollowup() {
    if (!pack || busyRef.current) return;
    busyRef.current = true;
    setError(null);
    setFollowupNotice(null);
    setBusy("follow");
    try {
      const out = await postFollowup(pack.pack_id, followup);
      if (out.gate?.reason_code?.startsWith("INPUT_")) {
        // Screened question: keep the draft on screen and the text in the box for editing.
        setFollowupNotice(out.diagnosis);
        return;
      }
      setPack(out);
      if (out.gate) setGate(out.gate);
      setFollowup("");
      setFollowupUsed(true);
    } catch (err) {
      setFollowupNotice(err instanceof Error ? err.message : "Follow-up failed");
    } finally {
      busyRef.current = false;
      setBusy(null);
    }
  }

  const [copied, setCopied] = useState(false);
  const [fbVote, setFbVote] = useState<boolean | null>(null);
  const [fbComment, setFbComment] = useState("");

  function copyText(text: string) {
    void navigator.clipboard.writeText(text);
    trackEvent("copy_draft", { track, target: "draft" });
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  }

  function downloadTxt() {
    if (!pack) return;
    const blob = new Blob(
      [
        `${pack.diagnosis}\n\n${pack.draft_body}\n\nCHECKLIST\n- ${(pack.evidence_checklist ?? []).join("\n- ")}\n\nLADDER\n- ${(pack.escalation_ladder ?? []).join("\n- ")}\n\n${pack.rti_draft ?? ""}\n\n${pack.disclaimer}\n`,
      ],
      { type: "text/plain" },
    );
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nivarandesk-escalation-pack.txt";
    a.click();
    URL.revokeObjectURL(url);
    trackEvent("download", { track, format: "txt" });
  }

  const statusColor: Record<string, string> = {
    eligible: "bg-emerald-100 text-emerald-900 border-emerald-300",
    wait: "bg-amber-100 text-amber-900 border-amber-300",
    prerequisite_missing: "bg-orange-100 text-orange-900 border-orange-300",
    out_of_scope: "bg-slate-200 text-slate-800 border-slate-300",
  };

  return (
    <div>
      <WakeBanner />
      <p className="text-xs uppercase tracking-[0.2em] text-saffron">Independent copilot</p>
      <h1 className="mt-2 font-serif text-3xl md:text-4xl">
        Draft an EPFO or RBI grievance without guessing the circular.
      </h1>
      <p className="mt-3 max-w-2xl text-ink/80">
        NivaranDesk checks the 20-day EPFO Citizen&apos;s Charter and the RBI RB-IOS 2026 30-day
        rule in code, then drafts a copy-ready complaint with official citations. Free eligibility
        checks are unlimited. Full packs: {credits?.packs_remaining ?? "—"} of{" "}
        {credits?.device_limit ?? 3} left this month.
      </p>

      <div className="mt-6 grid gap-3 sm:grid-cols-2">
        {(["EPFO", "RBI"] as Track[]).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => {
              if (t !== track) setSummary("");
              setTrack(t);
              setGate(null);
              setPack(null);
            }}
            className={`rounded-2xl border px-4 py-4 text-left ${
              track === t ? "border-ink bg-ink text-paper" : "border-ink/15 bg-white"
            }`}
          >
            <div className="font-serif text-xl">{t === "EPFO" ? "EPFO / PF / EPS" : "Bank, UPI, NBFC"}</div>
            <div className="mt-1 text-sm opacity-80">
              {t === "EPFO"
                ? "Form 19, 10C, 31, transfer, KYC, Joint Declaration"
                : "Complaints about banks, UPI, cards and NBFCs"}
            </div>
          </button>
        ))}
      </div>

      <form
        className="mt-6 space-y-4 rounded-2xl border border-ink/10 bg-white p-4 md:p-6"
        onSubmit={(e) => {
          e.preventDefault();
          void runGate();
        }}
      >
        {track === "EPFO" ? (
          <>
            <Field label="What did you file?">
              <select
                className="input"
                value={claimType}
                onChange={(e) => setClaimType(e.target.value)}
              >
                <option value="form19">Form 19 — PF final settlement</option>
                <option value="form10c">Form 10C — EPS withdrawal / scheme certificate</option>
                <option value="form31">Form 31 — advance (illness / housing)</option>
                <option value="transfer">Form 13 — transfer</option>
                <option value="eps">EPS / Form 10D pension</option>
                <option value="kyc">KYC / UAN / Joint Declaration</option>
                <option value="other">Other member claim</option>
              </select>
            </Field>
            <Field label="Claim status">
              <select
                className="input"
                value={claimStatus}
                onChange={(e) => setClaimStatus(e.target.value as ClaimStatus)}
              >
                <option value="not_filed">Not filed yet</option>
                <option value="pending">Pending</option>
                <option value="rejected">Rejected</option>
                <option value="settled">Settled (but incomplete)</option>
              </select>
            </Field>
            <Field label="Date you filed the claim">
              <input
                type="date"
                className="input"
                value={claimFiled}
                onChange={(e) => setClaimFiled(e.target.value)}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Aadhaar + bank KYC seeded?">
                <select
                  className="input"
                  value={kyc}
                  onChange={(e) => setKyc(e.target.value as "yes" | "no" | "unknown")}
                >
                  <option value="unknown">Not sure</option>
                  <option value="yes">Yes</option>
                  <option value="no">No</option>
                </select>
              </Field>
              <Field label="Date of Exit present (transfers)?">
                <select
                  className="input"
                  value={doe}
                  onChange={(e) => setDoe(e.target.value as "yes" | "no" | "unknown")}
                >
                  <option value="unknown">Not sure / N.A.</option>
                  <option value="yes">Yes</option>
                  <option value="no">No — missing</option>
                </select>
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={fatherMismatch}
                onChange={(e) => setFatherMismatch(e.target.checked)}
              />
              Father / husband name mismatch vs Aadhaar
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={epfigmsClosed}
                onChange={(e) => setEpfigmsClosed(e.target.checked)}
              />
              EPFiGMS already closed with a copy-paste reply
            </label>
          </>
        ) : (
          <>
            <Field label="Regulated entity">
              <select className="input" value={entity} onChange={(e) => setEntity(e.target.value)}>
                <option value="bank">Bank / UPI / credit card</option>
                <option value="nbfc">NBFC</option>
                <option value="ppi">Prepaid / wallet</option>
                <option value="cic">Credit information company</option>
                <option value="hfc">Housing finance company</option>
                <option value="other">Other (Insurance, Broker, Tax, etc.)</option>
              </select>
            </Field>
            <Field label="Date you complained to the bank / NBFC">
              <input
                type="date"
                className="input"
                value={bankDate}
                onChange={(e) => setBankDate(e.target.value)}
              />
            </Field>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={reply} onChange={(e) => setReply(e.target.checked)} />
              I have received a written reply
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={alreadyAtOmbudsman}
                onChange={(e) => setAlreadyAtOmbudsman(e.target.checked)}
              />
              RBI Ombudsman already closed / passed an Award (Appeal under Clause 17)
            </label>
            {reply && (
              <Field label="Reply date">
                <input
                  type="date"
                  className="input"
                  value={replyDate}
                  onChange={(e) => setReplyDate(e.target.value)}
                />
              </Field>
            )}
            <Field label="Date of the original transaction / cause (optional)">
              <input
                type="date"
                className="input"
                value={causeDate}
                onChange={(e) => setCauseDate(e.target.value)}
              />
            </Field>
          </>
        )}

        <Field label="What happened? (no UAN, Aadhaar, PAN or account numbers — we strip them anyway)">
          <textarea
            className="input min-h-28"
            maxLength={2000}
            value={summary}
            onChange={(e) => {
              setSummary(e.target.value);
              void pingHealth();
            }}
            placeholder={
              track === "EPFO"
                ? "Short facts only. Example: Form 19 pending 28 days after resignation; employer KYC approved."
                : "Short facts only. Example: ATM did not dispense Rs 5,000 but my account was debited; complained to the bank 35 days ago, no reply."
            }
          />
          <div className="mt-1 text-right text-xs text-ink/50">{summary.length}/2000</div>
        </Field>

        {error && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800" role="alert">
            {error}
          </p>
        )}

        <div className="flex flex-wrap gap-3">
          <button
            type="submit"
            disabled={busy !== null}
            className="rounded-full bg-ink px-5 py-2.5 text-paper disabled:opacity-50"
          >
            {busy === "gate" ? "Checking…" : "Free eligibility check"}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={() => void runDraft()}
            className="rounded-full bg-saffron px-5 py-2.5 text-white disabled:opacity-50"
          >
            {busy === "draft" ? "Drafting…" : "Generate Escalation Pack"}
          </button>
        </div>
        <p className="text-xs text-ink/60">
          Packs remaining this month: {credits?.packs_remaining ?? "—"}. Eligibility checks stay free even
          when packs or the monthly LLM budget are exhausted.
        </p>
      </form>

      {gate && (
        <section className="mt-6 rounded-2xl border border-ink/10 bg-white p-4 md:p-6">
          <div
            className={`inline-block rounded-full border px-3 py-1 text-sm font-medium ${statusColor[gate.status] ?? "bg-slate-100"}`}
          >
            {(gate.status ?? "").replace(/_/g, " ")} · {gate.applicable_scheme}
          </div>
          <h2 className="mt-3 font-serif text-2xl">Eligibility check</h2>
          <p className="mt-2">{gate.reason}</p>
          <p className="mt-2 text-sm text-ink/70">
            {gate.rule_ref}
            {gate.days_remaining != null ? ` · ${gate.days_remaining} day(s) remaining` : ""}
            {gate.days_elapsed != null ? ` · ${gate.days_elapsed} day(s) elapsed` : ""}
          </p>
          <p className="mt-3">
            Next: {gate.next_action}{" "}
            {gate.portal_url ? (
              <a className="text-teal underline" href={gate.portal_url} target="_blank" rel="noreferrer">
                {gate.portal_name}
              </a>
            ) : (
              gate.portal_name
            )}
          </p>
          {(gate.warnings ?? []).map((w) => (
            <p key={w} className="mt-2 text-sm text-amber-800">
              {w}
            </p>
          ))}
          <CitationList citations={gate.citations} />
        </section>
      )}

      {pack && (
        <section className="mt-6 space-y-4 rounded-2xl border border-ink/10 bg-white p-4 md:p-6">
          <h2 className="font-serif text-2xl">Escalation pack</h2>
          {pack.warning && <p className="rounded-lg bg-amber-50 p-3 text-sm">{pack.warning}</p>}
          {pack.degraded && (
            <p className="text-sm text-ink/70">
              Checklist mode — official rules and a template draft, no LLM prose.
            </p>
          )}
          <h3 className="font-medium">Diagnosis</h3>
          <p>{pack.diagnosis}</p>
          <h3 className="font-medium">Copy-ready draft</h3>
          <pre className="whitespace-pre-wrap rounded-xl bg-paper p-4 text-sm">{pack.draft_body}</pre>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              className="rounded-full border border-ink px-4 py-2 text-sm"
              onClick={() => copyText(pack.draft_body)}
            >
              {copied ? "Copied!" : "Copy draft"}
            </button>
            <button
              type="button"
              className="rounded-full border border-ink px-4 py-2 text-sm"
              onClick={downloadTxt}
            >
              Download .txt
            </button>
          </div>
          <h3 className="font-medium">Evidence checklist</h3>
          <ul className="list-disc pl-5 text-sm">
            {(pack.evidence_checklist ?? []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <h3 className="font-medium">Escalation ladder</h3>
          <ol className="list-decimal pl-5 text-sm">
            {(pack.escalation_ladder ?? []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ol>
          {pack.rti_draft && (
            <>
              <h3 className="font-medium">RTI draft (optional)</h3>
              <pre className="whitespace-pre-wrap rounded-xl bg-paper p-4 text-sm">{pack.rti_draft}</pre>
            </>
          )}
          <CitationList citations={pack.citations} />

          <div className="border-t border-ink/10 pt-4">
            <h3 className="font-medium">One free follow-up</h3>
            {followupUsed ? (
              <p className="mt-2 text-sm text-ink/70">
                Follow-up used: the draft above has been updated. Generate a new pack to start again.
              </p>
            ) : (
              <>
                <textarea
                  className="input mt-2 min-h-20"
                  maxLength={800}
                  value={followup}
                  onChange={(e) => setFollowup(e.target.value)}
                  placeholder={`Paste the reply you received from ${track === "EPFO" ? "EPFO" : "the bank"}, or ask for an edit (for example, make the letter shorter).`}
                />
                <button
                  type="button"
                  disabled={busy !== null || followup.trim().length < 4}
                  onClick={() => void runFollowup()}
                  className="mt-2 rounded-full bg-teal px-4 py-2 text-sm text-white disabled:opacity-50"
                >
                  {busy === "follow" ? "Refining…" : "Refine once"}
                </button>
              </>
            )}
            {followupNotice && (
              <p className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-sm" role="alert">
                {followupNotice}
              </p>
            )}
          </div>

          {!feedbackSent && (
            <div className="space-y-2 border-t border-ink/10 pt-4 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span>Was this useful?</span>
                <button
                  type="button"
                  aria-pressed={fbVote === true}
                  className={`rounded-full border px-3 py-1 ${fbVote === true ? "border-teal bg-teal/10" : ""}`}
                  onClick={() => setFbVote(true)}
                >
                  👍 Yes
                </button>
                <button
                  type="button"
                  aria-pressed={fbVote === false}
                  className={`rounded-full border px-3 py-1 ${fbVote === false ? "border-saffron bg-saffron/10" : ""}`}
                  onClick={() => setFbVote(false)}
                >
                  👎 No
                </button>
              </div>
              {fbVote !== null && (
                <div className="space-y-2">
                  <textarea
                    className="input min-h-16"
                    maxLength={200}
                    value={fbComment}
                    onChange={(e) => setFbComment(e.target.value)}
                    placeholder="Optional: tell us what worked or what was missing (no personal details)"
                    aria-label="Optional feedback comment"
                  />
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      className="rounded-full bg-ink px-4 py-1.5 text-white"
                      onClick={() => {
                        void postFeedback(track, fbVote, fbComment.trim() || undefined).catch(
                          () => undefined,
                        );
                        setFeedbackSent(true);
                      }}
                    >
                      Send feedback
                    </button>
                    <span className="text-xs text-ink/50">{fbComment.length}/200</span>
                  </div>
                </div>
              )}
            </div>
          )}
          {feedbackSent && <p className="text-sm text-teal">Thank you. Votes are anonymous.</p>}
        </section>
      )}
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
    </label>
  );
}

function CitationList({
  citations,
}: {
  citations?: { circular_no: string; clause_ref: string; quote: string; source_url: string; effective_from: string; title: string }[];
}) {
  if (!citations?.length) return null;
  return (
    <div className="mt-4">
      <h3 className="font-medium">Verified official citations</h3>
      <ul className="mt-2 space-y-2">
        {citations.map((c) => (
          <li key={`${c.circular_no}-${c.clause_ref}-${c.source_url}`} className="rounded-lg bg-paper p-3 text-sm">
            <a
              href={c.source_url}
              target="_blank"
              rel="noreferrer"
              className="font-medium text-teal underline"
            >
              {c.circular_no}
            </a>{" "}
            <span className="text-ink/60">
              {c.clause_ref} · effective {c.effective_from}
            </span>
            <p className="mt-1 text-ink/80">{c.quote}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
