import { analyticsHeaders } from "./analytics";
import { getDeviceId } from "./device";

export const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

export type Track = "EPFO" | "RBI";

export type GateOut = {
  status: "eligible" | "wait" | "prerequisite_missing" | "out_of_scope";
  track: Track;
  reason_code: string;
  reason: string;
  rule_ref: string;
  source_clause: string;
  source_url: string;
  portal_url: string;
  portal_name: string;
  applicable_scheme: string;
  recommended_channel: string;
  days_elapsed: number | null;
  days_remaining: number | null;
  next_action: string;
  eligible_now: boolean;
  warnings: string[];
  citations: Citation[];
  disclaimer: string;
  degraded: boolean;
};

export type Citation = {
  chunk_id: string;
  circular_no: string;
  clause_ref: string;
  quote: string;
  source_url: string;
  effective_from: string;
  title: string;
  verified: boolean;
};

export type CreditsOut = {
  period: string;
  packs_remaining: number;
  device_remaining: number;
  ip_remaining: number;
  device_limit: number;
  ip_limit: number;
  followups_per_pack: number;
  budget_exhausted: boolean;
  budget_warning: boolean;
  free_packs_available: boolean;
};

export type DraftOut = {
  pack_id: string;
  gate: GateOut;
  diagnosis: string;
  draft_body: string;
  evidence_checklist: string[];
  escalation_ladder: string[];
  rti_draft: string | null;
  citations: Citation[];
  credits: CreditsOut;
  degraded: boolean;
  warning: string | null;
  llm_used: boolean;
  disclaimer: string;
};

export type GatePayload = {
  track: Track;
  summary: string;
  today?: string;
  claim_type?: string;
  claim_filed_date?: string;
  claim_status?: string;
  epfigms_filed?: boolean;
  epfigms_closed_unsatisfactory?: boolean;
  kyc_seeded?: boolean | null;
  doe_present?: boolean | null;
  father_name_mismatch?: boolean;
  bank_complaint_date?: string;
  bank_reply_received?: boolean;
  bank_reply_date?: string;
  cause_of_action_date?: string;
  entity_type?: string;
  already_at_ombudsman?: boolean;
};

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-Device-Id", getDeviceId());
  for (const [k, v] of Object.entries(analyticsHeaders())) headers.set(k, v);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    if (res.status === 429) {
      let detail = "";
      try {
        const body = (await res.json()) as { detail?: string };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        /* ignore */
      }
      if (detail.startsWith("Busy right now") || detail.startsWith("Daily limit reached")) {
        throw new Error(detail);
      }
      const retryAfter = res.headers.get("Retry-After");
      const waitHint = retryAfter ? ` Please retry in about ${retryAfter}s.` : " Please try again later.";
      throw new Error(`Busy right now / daily limit reached.${waitHint}`);
    }
    if (res.status === 502 || res.status === 503 || res.status === 504) {
      throw new Error("Server is waking up on free tier — please click again in 10–15 seconds.");
    }
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await res.json()) as T;
}

export function pingHealth(): Promise<{ status: string; rss_mb: number | null }> {
  return req("/healthz");
}

export function getCredits(): Promise<CreditsOut> {
  return req("/api/v1/credits");
}

export function postGate(payload: GatePayload): Promise<GateOut> {
  return req("/api/v1/gate", { method: "POST", body: JSON.stringify(payload) });
}

export function postDraft(payload: GatePayload): Promise<DraftOut> {
  return req("/api/v1/draft", { method: "POST", body: JSON.stringify(payload) });
}

export function postFollowup(packId: string, question: string): Promise<DraftOut> {
  return req("/api/v1/followup", {
    method: "POST",
    body: JSON.stringify({ pack_id: packId, question }),
  });
}

export function postFeedback(track: Track, helpful: boolean, comment?: string): Promise<void> {
  return req("/api/v1/feedback", {
    method: "POST",
    body: JSON.stringify({ track, helpful, comment }),
  });
}
