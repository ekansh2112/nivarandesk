-- NivaranDesk initial schema (idempotent)
-- Neon Postgres 18 + pgvector. No table stores raw user case text,
-- UAN, Aadhaar, PAN, phone, email, or bank account numbers.

CREATE EXTENSION IF NOT EXISTS vector;

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'document_status') THEN
    CREATE TYPE document_status AS ENUM ('active', 'superseded', 'partially_amended');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'regulator_code') THEN
    CREATE TYPE regulator_code AS ENUM ('EPFO', 'RBI');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'subject_kind') THEN
    CREATE TYPE subject_kind AS ENUM ('device', 'ip');
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'ledger_status') THEN
    CREATE TYPE ledger_status AS ENUM ('reserved', 'settled', 'released');
  END IF;
END
$$;

CREATE TABLE IF NOT EXISTS documents (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  regulator       TEXT NOT NULL CHECK (regulator IN ('EPFO', 'RBI')),
  circular_no     TEXT NOT NULL,
  title           TEXT NOT NULL,
  source_url      TEXT NOT NULL,
  effective_from  DATE NOT NULL,
  effective_to    DATE,
  status          TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'partially_amended')),
  supersedes_id   UUID REFERENCES documents(id),
  sha256          TEXT NOT NULL UNIQUE,
  ocr_used        BOOLEAN NOT NULL DEFAULT FALSE,
  ingested_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT documents_dates_chk CHECK (effective_to IS NULL OR effective_to >= effective_from),
  CONSTRAINT documents_source_url_chk CHECK (
    source_url ~* '^https?://([^/]*\.)?(gov\.in|org\.in|nic\.in|epfindia\.gov\.in|rbi\.org\.in|rbidocs\.rbi\.org\.in|epfigms\.gov\.in|pgportal\.gov\.in|cms\.rbi\.org\.in)/'
    OR source_url ~* '^https?://(www\.)?(epfindia\.gov\.in|rbi\.org\.in|rbidocs\.rbi\.org\.in|m\.rbi\.org\.in|pmvbry\.epfindia\.gov\.in|unifiedportal-mem\.epfindia\.gov\.in|epfigms\.gov\.in|pgportal\.gov\.in|cms\.rbi\.org\.in|rtionline\.gov\.in)'
  )
);

CREATE INDEX IF NOT EXISTS documents_temporal_idx
  ON documents (regulator, status, effective_from, effective_to);
CREATE INDEX IF NOT EXISTS documents_circular_idx
  ON documents (circular_no);

CREATE TABLE IF NOT EXISTS chunks (
  id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id       UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  parent_chunk_id   UUID REFERENCES chunks(id) ON DELETE CASCADE,
  section_ref       TEXT,
  page_no           INTEGER,
  content           TEXT NOT NULL,
  embedding         vector(768),
  fts               tsvector GENERATED ALWAYS AS (
                      setweight(to_tsvector('english', coalesce(section_ref, '')), 'A') ||
                      setweight(to_tsvector('english', coalesce(content, '')), 'B')
                    ) STORED,
  created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS chunks_document_idx ON chunks (document_id);
CREATE INDEX IF NOT EXISTS chunks_parent_idx ON chunks (parent_chunk_id);
CREATE INDEX IF NOT EXISTS chunks_fts_gin_idx ON chunks USING gin (fts);
-- HNSW cosine index; iterative scans (pgvector >= 0.8) used at query time.
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw_idx
  ON chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE TABLE IF NOT EXISTS chunk_amendments (
  target_chunk_id    UUID NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
  amending_chunk_id  UUID NOT NULL REFERENCES chunks(id) ON DELETE CASCADE,
  effective_from     DATE NOT NULL,
  PRIMARY KEY (target_chunk_id, amending_chunk_id)
);

CREATE TABLE IF NOT EXISTS credit_usage (
  subject_hash    TEXT NOT NULL,
  subject_type    TEXT NOT NULL CHECK (subject_type IN ('device', 'ip')),
  period          TEXT NOT NULL CHECK (period ~ '^[0-9]{4}-[0-9]{2}$'),
  packs_used      INTEGER NOT NULL DEFAULT 0 CHECK (packs_used >= 0),
  followups_used  INTEGER NOT NULL DEFAULT 0 CHECK (followups_used >= 0),
  updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (subject_hash, subject_type, period)
);

CREATE TABLE IF NOT EXISTS llm_spend_ledger (
  id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
  period          TEXT NOT NULL CHECK (period ~ '^[0-9]{4}-[0-9]{2}$'),
  endpoint        TEXT NOT NULL,
  model           TEXT NOT NULL,
  input_tokens    INTEGER NOT NULL DEFAULT 0 CHECK (input_tokens >= 0),
  output_tokens   INTEGER NOT NULL DEFAULT 0 CHECK (output_tokens >= 0),
  cost_inr        NUMERIC(12, 6) NOT NULL CHECK (cost_inr >= 0),
  status          TEXT NOT NULL CHECK (status IN ('reserved', 'settled', 'released'))
);

CREATE INDEX IF NOT EXISTS llm_spend_ledger_period_idx
  ON llm_spend_ledger (period, status);

CREATE TABLE IF NOT EXISTS response_cache (
  cache_key     TEXT PRIMARY KEY,
  payload       JSONB NOT NULL,
  expires_at    TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS response_cache_expires_idx ON response_cache (expires_at);

CREATE TABLE IF NOT EXISTS rate_limits (
  key           TEXT NOT NULL,
  window_start  TIMESTAMPTZ NOT NULL,
  count         INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
  PRIMARY KEY (key, window_start)
);

CREATE TABLE IF NOT EXISTS eval_runs (
  id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  git_sha               TEXT NOT NULL,
  run_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
  recall_at_5           NUMERIC(6, 4),
  mrr                   NUMERIC(6, 4),
  superseded_leakage    NUMERIC(6, 4),
  citation_validity     NUMERIC(6, 4),
  gate_accuracy         NUMERIC(6, 4),
  passed                BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS feedback (
  id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  track       TEXT NOT NULL CHECK (track IN ('EPFO', 'RBI')),
  helpful     BOOLEAN NOT NULL,
  comment     TEXT
);

CREATE TABLE IF NOT EXISTS events_daily (
  day     DATE NOT NULL,
  event   TEXT NOT NULL CHECK (event IN (
            'gate_check', 'pack_generated', 'draft_downloaded', 'citation_clicked'
          )),
  count   INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
  PRIMARY KEY (day, event)
);

-- Housekeeping helper used by the API (safe to re-run).
CREATE OR REPLACE FUNCTION gc_expired_cache() RETURNS INTEGER
LANGUAGE plpgsql AS $$
DECLARE
  deleted INTEGER;
BEGIN
  DELETE FROM response_cache WHERE expires_at < now();
  GET DIAGNOSTICS deleted = ROW_COUNT;
  RETURN deleted;
END;
$$;
