# NivaranDesk

**Know whether you can escalate your EPFO or banking grievance, then draft the complaint with citations to the rules that apply today.**

NivaranDesk is a live web app for Indian provident fund (EPFO / PF) and banking, UPI, and credit-card grievances under the Reserve Bank–Integrated Ombudsman Scheme (RB-IOS) 2026. It checks the procedural rules first, removes personal identifiers, and generates a copy-ready escalation pack grounded in official documents.

**[Live App](https://nivarandesk.pages.dev)** · **[Voiced Demo Video (Google Drive)](https://drive.google.com/file/d/1KIaX1qcHPtCFbcSFSyz9COivu3nZrN81/view?usp=sharing)** · **[Source Code](https://github.com/ekansh2112/nivarandesk)**

## Why NivaranDesk exists

Millions of Indian citizens file EPFO and banking or UPI grievances every year. Many complaints are closed on procedural grounds without the underlying dispute ever being examined.

- **Banking and UPI:** RBI's [Annual Report of Ombudsman Scheme, 2024-25](https://rbi.org.in/SCRIPts/PublicationsView.aspx?id=23441) recorded **13.34 lakh** complaints under the Reserve Bank–Integrated Ombudsman Scheme. Of the 9,11,384 complaints received at its Centralised Receipt and Processing Centre, **7,76,336 (about 85%) were closed as non-complaints or non-maintainable**. One way to lose a complaint this way is to approach the Ombudsman before contacting the bank, or before the 30-day waiting period ends without a reply.
- **Provident fund:** In FY 2024–25, EPFO received **15.75 lakh** new grievances on EPFiGMS and rejected **21.9%** of its overall claims workload, according to the [EPFO Annual Report 2024-25](https://pmvbry-cdn.epfindia.gov.in/wp-content/uploads/2025/08/Annual-Report-2024-25.pdf). Members are often left with a vague rejection and no clear next step.

Generic AI chatbots can make this worse. They may cite repealed clauses from RB-IOS 2021 (RB-IOS 2026 took effect on **1 July 2026**), skip the eligibility check, copy card, Aadhaar, PAN, or UAN numbers into a draft, or invent circular numbers. NivaranDesk puts deterministic checks around the model to address each of these risks.

## What NivaranDesk does

1. **Checks eligibility before drafting.** A free, deterministic gate applies the statutory and procedural rules and returns `eligible`, `wait`, `prerequisite_missing`, or `out_of_scope`, along with the next action and the official portal. The decision itself uses no LLM, so users can find out that they need to wait before spending a drafting credit.
2. **Redacts personal information automatically.** The backend detects 16-digit card numbers, Aadhaar, PAN, UAN, phone numbers, email addresses, bank account numbers, and IFSC codes. It replaces them with redaction tokens before any model call, and the resulting draft uses placeholders such as `[INSERT YOUR UAN]` that the user fills in locally.
3. **Retrieves the rules in force for the case.** Hybrid RAG combines pgvector semantic search and PostgreSQL full-text search over **15 curated documents based on official EPFO and RBI sources**. For current cases, **12 are active and 3 superseded documents are filtered out** by effective date. Embeddings use `gemini-embedding-001` (768 dimensions), and `gemini-3.5-flash-lite` writes the draft.
4. **Verifies citations.** The verifier removes citations that do not map to a retrieved chunk, replaces quotes that are not found in the cited chunk with text from that chunk, strips unrecognized clause and circular mentions, and takes source URLs only from the corpus.
5. **Prepares the whole escalation.** An escalation pack contains a diagnosis, the complaint draft, an evidence checklist, the escalation path, and, for EPFO cases, an RTI draft. If the bank or EPFO rejects the complaint, one follow-up generates a rebuttal grounded in the same retrieved sources.

Supported tracks include EPFO Form 19 / 10C / 31, transfers, Joint Declaration, KYC/UAN, Date of Exit, and the EPFiGMS → CPGRAMS → RTI path, as well as RBI's 30-day rule, the 1 July 2026 scheme cutoff, summary closure, and the CMS portal.

## Real-world cases from the demo

The [voiced demo](https://drive.google.com/file/d/1KIaX1qcHPtCFbcSFSyz9COivu3nZrN81/view?usp=sharing) uses scenarios adapted from these public Reddit threads, written the way the complainants described them, with no sample ID or card numbers:

| Step | Original thread | What NivaranDesk shows |
|---|---|---|
| Premature complaint (< 30 days) | [Navi UPI deducted ₹200, payment failed, no refund](https://www.reddit.com/r/UPI/comments/1udcg80/navi_upi_deducted_200_payment_failed_no_refund/) | Returns `wait` and tells the user how many days remain before approaching the RBI Ombudsman. |
| Eligible credit-card fraud escalation | [Credit Card Fraud – Bank rejected my dispute despite immediate reporting](https://www.reddit.com/r/CreditCardsIndia/comments/1w9mzv7/credit_card_fraud_bank_rejected_my_dispute/) | Returns `eligible` and generates an RB-IOS 2026 escalation with redacted identifiers, official citations, and an evidence checklist. |
| Follow-up rebuttal | [Disputed Axis Bank credit card fraud while RBI Ombudsman complaint is pending](https://www.reddit.com/r/CreditCardsIndia/comments/1vbj9c1/my_friend_paid_a_disputed_axis_bank_credit_card/) | Responds to the bank's claim that "the transactions were OTP authenticated, so you are liable" with a rebuttal requesting authentication logs and the investigation record. |

## Measured quality and engineering

Live evaluation with `python -m evals.run --live` across **26 cases**:

| Metric | Result |
|---|---|
| Recall@5 | **0.9615** |
| MRR | **0.9808** |
| Superseded-law leakage | **0.0%** |
| Citation validity | **100%** |
| Eligibility-gate accuracy | **100%** |

These results come from the project's curated evaluation set; they measure retrieval, citation checks, and procedural decisions, not the outcome of real complaints.

The automated test suite has **252 offline tests passing**, including tests built on [41 real-world scenarios](backend/tests/scenarios/real_world_scenarios.json). An additional live Gemini scenario suite is opt-in and runs only when `RUN_LIVE_GEMINI_SCENARIOS=1` and `GEMINI_API_KEY` are set.

### Free-tier stack

| Layer | Technology |
|---|---|
| Frontend | React, Vite, and TypeScript on Cloudflare Pages |
| Backend | FastAPI and Python on Render |
| Database and retrieval | Neon Postgres 18 with pgvector and full-text search |
| AI | Gemini 3.5 Flash-Lite and `gemini-embedding-001` |
| Cost control | Postgres-backed INR spend ledger, per-device and per-IP credit limits, and rate limits |

## Architecture

```text
OFFLINE (GitHub Actions — never on Render)
  epfindia.gov.in/circulars + rbi.org.in HTML + corpus/rbi PDFs
       │
       ▼
  SHA-256 dedupe → digital text (pdftotext/PyMuPDF)
                 → scanned PDF OCR (pdftoppm + Gemini Vision / Tesseract)
       │
       ▼
  Clause-aware parent-child chunker + temporal tags (active / superseded)
       │
       ▼
  Gemini gemini-embedding-001 (768-d) → Neon Postgres
       pgvector HNSW (cosine) + generated tsvector GIN

ONLINE  (Render Free 512 MB, 1 Uvicorn worker)
  Cloudflare Pages  ──GET /healthz pre-warm──►  FastAPI
       │                                         │
       │  PII redactor before any LLM call       │
       │                                         │
       ├─ POST /api/v1/gate     free eligibility check + hybrid retrieval
       ├─ POST /api/v1/draft    free credit
       │    hybrid RAG + Gemini JSON + citation verifier
       ├─ POST /api/v1/followup grounded rebuttal
       └─ Neon tables: credit_usage, llm_spend_ledger
            (reserved/settled/released), rate_limits,
            response_cache (24h). No Redis required.
```

Hybrid retrieval is one SQL CTE: vector top-30 + lexical top-30, fused with **Reciprocal Rank Fusion (k = 60)**, followed by reranking and parent-clause expansion. The temporal filter runs before retrieval:

`effective_from <= case_date AND (effective_to IS NULL OR effective_to >= case_date)`

so **RB-IOS 2021** (`effective_to = 2026-06-30`, `status = superseded`) remains available for historical cases and is **excluded** for complaints on or after 1 July 2026.

## Local development

Python 3.12+, Node 22+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev,ingest]"
cp .env.example .env          # add DATABASE_URL / GEMINI_API_KEY when you have them

# Offline API (in-memory corpus from corpus/seed — no Neon, no Gemini)
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# Frontend
cd frontend && npm install && npm run dev
```

`GET /healthz` and the eligibility decision work without Gemini. The `/api/v1/gate` endpoint is free; when Gemini is configured, it uses embeddings and reranking to find supporting citations for uncached queries. Drafts fall back to a deterministic checklist pack when `GEMINI_API_KEY` is unset, credits are exhausted, or the monthly spend cap is hit.

### Seed Neon

```bash
python -m ingest.run --mode seed
# or weekly live scrape + OCR (CI):
python -m ingest.run --mode live
```

Apply `db/migrations/001_initial_schema.sql` on Neon (SQL editor) once. Enable the `vector` extension (the migration does `CREATE EXTENSION IF NOT EXISTS vector`).

## Tests & evals

```bash
ruff check backend ingest evals
pytest -q                          # fully offline, no secrets
python -m evals.run                # gate + PII + citation gates
python -m evals.run --live         # + Neon/Gemini retrieval metrics

# Opt-in live scenario tests (uses Gemini quota; default limit: 3 scenarios)
RUN_LIVE_GEMINI_SCENARIOS=1 GEMINI_API_KEY=... pytest -q -m live_scenarios backend/tests/test_real_world_scenarios.py
```

Evaluation thresholds: Recall@5 ≥ 0.85, MRR ≥ 0.75, superseded leakage **0%**, citation validity **100%**, procedural gate accuracy **100%**.

## Deploy

| Piece | Where | Notes |
|---|---|---|
| API | Render Free web service (`plan: free`, 0.1 CPU / 512 MB) | `render.yaml` + `backend/Dockerfile`. Bind `0.0.0.0:$PORT`. Health check `/healthz`. |
| DB | Neon Postgres 18 + `pgvector` | `DATABASE_URL`. Counters live in Postgres, not Redis. |
| Web | Cloudflare Pages | Root `frontend/`, build `npm run build`, output `dist`. Set `VITE_API_BASE_URL`. SPA `_redirects`. |

Render env vars (Dashboard or Blueprint `sync: false`): `DATABASE_URL`, `GEMINI_API_KEY`, `ALLOWED_ORIGINS` (your `*.pages.dev` origin), `CREDIT_SALT` (auto-generated in the Blueprint). Optional: `MONTHLY_BUDGET_INR` (default `750`).

### Free → paid Gemini swap

All model names are env vars. No code change:

| Variable | Default (verified live) | Swap example |
|---|---|---|
| `GEMINI_API_KEY` | unset (gate still works) | Paid-tier key |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | `gemini-3.5-flash` / future alias |
| `GEMINI_EMBEDDING_MODEL` | `gemini-embedding-001` | same family |
| `GEMINI_EMBEDDING_DIM` | `768` | keep 768 unless you rebuild HNSW |

Production user prompts should use **Paid Tier** so Google does not train on them. The PII redactor still runs first.

## API

| Method | Path | LLM? | Notes |
|---|---|---|---|
| `GET` | `/healthz` | no | Pre-warm + RSS |
| `POST` | `/api/v1/gate` | retrieval only | Rate-limited 5/IP/hour, 15/IP/day |
| `POST` | `/api/v1/draft` | yes, if credits + budget | 3 packs/device/month, 9/IP/month |
| `POST` | `/api/v1/followup` | yes | 1 follow-up per pack |
| `GET` | `/api/v1/credits` | no | Remaining packs |
| `POST` | `/api/v1/feedback` | no | Anonymous, comment redacted |
| `GET` | `/api/v1/metrics` | no | Aggregates only |

Send `X-Device-Id` (first-party UUID). Identifiers are stored only as `SHA-256(salt \|\| value)`.

## Privacy

No table stores raw case text, UAN, Aadhaar, PAN, phone, email, or account numbers. Drafts use `[INSERT YOUR UAN]`-style placeholders. See the [privacy page](https://nivarandesk.pages.dev/privacy).

## Repo layout

```text
backend/     FastAPI (api, gates, rag, verify, privacy, credits, budget)
frontend/     Cloudflare Pages app (Vite + React + Tailwind)
ingest/       python -m ingest.run --mode seed|live
corpus/seed/  Curated EPFO + RBI JSON (includes superseded RB-IOS 2021)
evals/        Anonymised cases + metrics runner
db/migrations/  Idempotent Postgres + pgvector schema
```

## Disclaimer

NivaranDesk is an **independent informational drafting tool**. It is **not legal advice** and is **not affiliated with EPFO, the Government of India, or the Reserve Bank of India**. Review every draft and confirm the current rules on the official portal before submitting anything.

Contact: [ekanshgupta2112@gmail.com](mailto:ekanshgupta2112@gmail.com).

## License

[MIT](LICENSE)
