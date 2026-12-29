-- Privacy-safe product analytics (idempotent).
-- Stores only allowlisted event names, random browser ids, and small categorical
-- properties. Never stores complaint text, names, phone numbers, account numbers,
-- emails, or raw IP addresses. A salted *daily* IP hash may be kept in
-- properties.ip_day_hash for de-duplication only (it rotates every UTC day).

CREATE TABLE IF NOT EXISTS analytics_events (
  id          BIGSERIAL PRIMARY KEY,
  ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
  event       TEXT NOT NULL CHECK (char_length(event) <= 40),
  visitor_id  TEXT CHECK (visitor_id IS NULL OR char_length(visitor_id) <= 64),
  session_id  TEXT CHECK (session_id IS NULL OR char_length(session_id) <= 64),
  properties  JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS analytics_events_ts_idx ON analytics_events (ts);
CREATE INDEX IF NOT EXISTS analytics_events_event_idx ON analytics_events (event);
CREATE INDEX IF NOT EXISTS analytics_events_visitor_idx ON analytics_events (visitor_id);
