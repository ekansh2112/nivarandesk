# NivaranDesk

Independent informational drafting tool for **Indian EPFO / PF** and **RBI RB-IOS 2026** grievances.

It is **not legal advice** and is **not affiliated with EPFO, the Government of India, or the Reserve Bank of India**. Contact: [ekanshgupta2112@gmail.com](mailto:ekanshgupta2112@gmail.com).

v1 tracks: **EPFO** (Form 19 / 10C / 31, Joint Declaration, KYC/UAN, Date of Exit, EPFiGMS → CPGRAMS → RTI) and **RBI** (30-day RE complaint rule, 1 July 2026 scheme cutoff, Clause 14 summary closure, CMS portal).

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

ONLINE  (< 150 MB RSS on Render Free 512 MB, 1 Uvicorn worker)
  Cloudflare Pages  ──GET /healthz pre-warm──►  FastAPI
       │                                         │
       │  PII redactor (UAN, Aadhaar, PAN, phone,  │
       │  bank, IFSC, email) before any LLM call   │
       │                                         │
       ├─ POST /api/v1/gate     zero LLM           │
       │    deterministic gate + hybrid retrieval  │
       ├─ POST /api/v1/draft    free credit        │
       │    hybrid RAG + Gemini JSON + verifier    │
       └─ Neon tables: credit_usage, llm_spend_ledger
            (reserved/settled/released), rate_limits,
            response_cache (24h). No Redis required.
```

Hybrid retrieval is one SQL CTE: vector top-30 + lexical top-30, fused with **Reciprocal Rank Fusion (k = 60)**, then parent-clause expansion. Temporal pre-filter:

`effective_from <= case_date AND (effective_to IS NULL OR effective_to >= case_date)`

so **RB-IOS 2021** (`effective_to = 2026-06-30`, `status = superseded`) is retrieved for June 2026 cases and **hard-excluded** for complaints on/after 1 July 2026.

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

`GET /healthz` and `POST /api/v1/gate` work with **zero LLM calls**. Drafts fall back to a deterministic checklist pack when `GEMINI_API_KEY` is unset, credits are exhausted, or the monthly spend cap is hit.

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
```

CI gates: Recall@5 ≥ 0.85, MRR ≥ 0.75, superseded leakage **0%**, citation validity **100%**, procedural gate accuracy **100%**.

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
| `POST` | `/api/v1/gate` | no | Rate-limited 5/IP/hour, 15/IP/day |
| `POST` | `/api/v1/draft` | yes, if credits + budget | 3 packs/device/month, 9/IP/month |
| `POST` | `/api/v1/followup` | yes | 1 follow-up per pack |
| `GET` | `/api/v1/credits` | no | Remaining packs |
| `POST` | `/api/v1/feedback` | no | Anonymous, comment redacted |
| `GET` | `/api/v1/metrics` | no | Aggregates only |

Send `X-Device-Id` (first-party UUID). Identifiers are stored only as `SHA-256(salt \|\| value)`.

## Privacy

No table stores raw case text, UAN, Aadhaar, PAN, phone, email, or account numbers. Drafts use `[INSERT YOUR UAN]`-style placeholders. See `/privacy` on the site.

## Repo layout

```text
backend/     FastAPI (api, gates, rag, verify, privacy, credits, budget)
frontend/     Cloudflare Pages app (Vite + React + Tailwind)
ingest/       python -m ingest.run --mode seed|live
corpus/seed/  Curated EPFO + RBI JSON (includes superseded RB-IOS 2021)
evals/        Anonymised cases + metrics runner
db/migrations/  Idempotent Postgres + pgvector schema
```
