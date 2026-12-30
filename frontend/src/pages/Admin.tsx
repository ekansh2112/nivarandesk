import { useCallback, useEffect, useMemo, useState } from "react";
import { API_BASE } from "../lib/api";

type Row = { key: string; count: number; share_pct: number | null };
type Day = {
  day: string;
  visitors: number;
  sessions: number;
  page_views: number;
  gate_completed: number;
  drafts_succeeded: number;
  drafts_failed: number;
};
type Metrics = {
  days: number;
  generated_at: string;
  totals: {
    events: number;
    unique_visitors: number;
    sessions: number;
    page_views: number;
    new_visitors: number;
    returning_visitors: number;
    drafts_succeeded: number;
    drafts_failed: number;
  };
  daily: Day[];
  weekly: { week_start: string; visitors: number; sessions: number }[];
  funnel: {
    step: string;
    visitors: number;
    events: number;
    conversion_from_prev_pct: number | null;
    drop_off_from_prev_pct: number | null;
    conversion_from_top_pct: number | null;
  }[];
  gate: {
    completed: number;
    by_track: Row[];
    by_status: Row[];
    by_reason_code: Row[];
    by_channel: Row[];
    out_of_scope_pct: number | null;
    wait_pct: number | null;
  };
  drafts: {
    requested: number;
    succeeded: number;
    failed: number;
    success_rate_pct: number | null;
    error_rate_pct: number | null;
    latency_p50_ms: number | null;
    latency_p95_ms: number | null;
    provider_share: Row[];
    fallback_share_pct: number | null;
    validator_retry_rate_pct: number | null;
    failures_by_class: Row[];
    avg_citations: number | null;
  };
  followups: { requested: number; succeeded: number; failed: number; usage_rate_pct: number | null };
  friction: {
    rate_limited: number;
    rate_limited_by_kind: Record<string, number>;
    cold_starts: number;
    cold_start_avg_wait_seconds: number | null;
    frontend_errors: number;
    frontend_errors_by_kind: Row[];
  };
  feedback: {
    total: number;
    up: number;
    down: number;
    up_rate_pct: number | null;
    recent_comments: { ts: string; helpful: boolean | null; track: string | null; comment: string }[];
  };
  acquisition: { referrers: Row[]; utm_sources: Row[]; utm_campaigns: Row[] };
  output_usage: { copy_draft: number; download: number };
};

const TOKEN_KEY = "nd_admin_token";
const STEP_LABELS: Record<string, string> = {
  visit: "Visited",
  gate_started: "Started a check",
  gate_completed: "Gate completed",
  draft_requested: "Draft requested",
  draft_succeeded: "Draft succeeded",
  copied_or_downloaded: "Copied / downloaded",
  feedback: "Gave feedback",
};

function fmt(v: number | null | undefined, suffix = ""): string {
  if (v === null || v === undefined) return "—";
  return `${v.toLocaleString("en-IN")}${suffix}`;
}

function Card({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-2xl border border-ink/10 bg-white p-4 shadow-sm">
      <div className="text-xs uppercase tracking-wider text-ink/50">{label}</div>
      <div className="mt-1 font-serif text-2xl text-ink">{value}</div>
      {hint && <div className="mt-1 text-xs text-ink/60">{hint}</div>}
    </div>
  );
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-2xl border border-ink/10 bg-white p-4 shadow-sm md:p-5">
      <h2 className="mb-3 font-serif text-lg">{title}</h2>
      {children}
    </section>
  );
}

const PALETTE = ["#1B6B6B", "#D9772F", "#2F5D50", "#7C3AED"];

function LineChart({ data, series }: { data: Day[]; series: { key: keyof Day; label: string }[] }) {
  const W = 640;
  const H = 220;
  const pad = { l: 36, r: 12, t: 12, b: 28 };
  const max = Math.max(1, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0)));
  const x = (i: number) => pad.l + (data.length <= 1 ? 0 : (i * (W - pad.l - pad.r)) / (data.length - 1));
  const y = (v: number) => H - pad.b - (v / max) * (H - pad.t - pad.b);
  const ticks = [0, 0.5, 1].map((f) => Math.round(max * f));
  const labelEvery = Math.max(1, Math.ceil(data.length / 7));
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="Trend over time">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#0B1F33" strokeOpacity={0.08} />
            <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" fontSize={10} fill="#0B1F33" fillOpacity={0.5}>
              {t}
            </text>
          </g>
        ))}
        {series.map((s, si) => {
          const pts = data.map((d, i) => `${x(i)},${y(Number(d[s.key]) || 0)}`).join(" ");
          return (
            <g key={String(s.key)}>
              <polyline points={pts} fill="none" stroke={PALETTE[si % PALETTE.length]} strokeWidth={2} />
              {data.map((d, i) => (
                <circle key={i} cx={x(i)} cy={y(Number(d[s.key]) || 0)} r={2.5} fill={PALETTE[si % PALETTE.length]}>
                  <title>{`${d.day}: ${d[s.key]} ${s.label}`}</title>
                </circle>
              ))}
            </g>
          );
        })}
        {data.map((d, i) =>
          i % labelEvery === 0 ? (
            <text key={d.day} x={x(i)} y={H - 8} textAnchor="middle" fontSize={10} fill="#0B1F33" fillOpacity={0.6}>
              {d.day.slice(5)}
            </text>
          ) : null,
        )}
      </svg>
      <div className="mt-2 flex flex-wrap gap-4 text-xs text-ink/70">
        {series.map((s, si) => (
          <span key={String(s.key)} className="flex items-center gap-1">
            <span className="inline-block h-2 w-3 rounded" style={{ background: PALETTE[si % PALETTE.length] }} />
            {s.label}
          </span>
        ))}
      </div>
    </div>
  );
}

function Funnel({ steps }: { steps: Metrics["funnel"] }) {
  const max = Math.max(1, ...steps.map((s) => s.visitors));
  return (
    <ol className="space-y-2">
      {steps.map((s, i) => (
        <li key={s.step}>
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
            <span className="font-medium">{STEP_LABELS[s.step] ?? s.step}</span>
            <span className="text-ink/70">
              {s.visitors} visitor{s.visitors === 1 ? "" : "s"}
              {i > 0 && s.conversion_from_prev_pct !== null && (
                <>
                  {" · "}
                  {s.conversion_from_prev_pct}% from previous
                  {s.drop_off_from_prev_pct !== null && s.drop_off_from_prev_pct > 0 && (
                    <span className="text-saffron"> · {s.drop_off_from_prev_pct}% drop-off</span>
                  )}
                </>
              )}
            </span>
          </div>
          <div className="mt-1 h-5 w-full rounded bg-paper">
            <div
              className="h-5 rounded bg-teal/80"
              style={{ width: `${Math.max(s.visitors ? 2 : 0, (100 * s.visitors) / max)}%` }}
            />
          </div>
        </li>
      ))}
    </ol>
  );
}

function Breakdown({ title, rows }: { title: string; rows: Row[] }) {
  const max = Math.max(1, ...rows.map((r) => r.count));
  return (
    <div>
      <h3 className="mb-2 text-sm font-medium text-ink/80">{title}</h3>
      {rows.length === 0 ? (
        <p className="text-sm text-ink/50">No data yet.</p>
      ) : (
        <table className="w-full text-sm">
          <tbody>
            {rows.map((r) => (
              <tr key={r.key} className="border-t border-ink/5">
                <td className="py-1.5 pr-2 align-middle">
                  <div className="break-all">{r.key}</div>
                  <div className="mt-1 h-1.5 rounded bg-paper">
                    <div className="h-1.5 rounded bg-saffron/70" style={{ width: `${(100 * r.count) / max}%` }} />
                  </div>
                </td>
                <td className="w-12 py-1.5 text-right tabular-nums">{r.count}</td>
                <td className="w-14 py-1.5 text-right tabular-nums text-ink/60">
                  {r.share_pct === null ? "—" : `${r.share_pct}%`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export default function Admin() {
  const [token, setToken] = useState<string>(() => {
    try {
      return sessionStorage.getItem(TOKEN_KEY) || "";
    } catch {
      return "";
    }
  });
  const [input, setInput] = useState("");
  const [days, setDays] = useState<7 | 30 | 90>(7);
  const [data, setData] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex, nofollow";
    document.head.appendChild(meta);
    const prev = document.title;
    document.title = "NivaranDesk admin";
    return () => {
      meta.remove();
      document.title = prev;
    };
  }, []);

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/v1/admin/metrics?days=${days}`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.status === 401) {
        setError("Invalid admin token.");
        setData(null);
        try {
          sessionStorage.removeItem(TOKEN_KEY);
        } catch {
          /* ignore */
        }
        setToken("");
        return;
      }
      if (!res.ok) throw new Error(`Request failed (${res.status})`);
      setData((await res.json()) as Metrics);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load metrics");
    } finally {
      setLoading(false);
    }
  }, [token, days]);

  useEffect(() => {
    void load();
  }, [load]);

  const rlKinds = useMemo(
    () =>
      Object.entries(data?.friction.rate_limited_by_kind ?? {}).map(([key, count]) => ({
        key,
        count,
        share_pct: null,
      })),
    [data],
  );

  if (!token) {
    return (
      <div className="mx-auto mt-10 max-w-sm rounded-2xl border border-ink/10 bg-white p-6 shadow-sm">
        <h1 className="font-serif text-2xl">NivaranDesk admin</h1>
        <p className="mt-2 text-sm text-ink/70">Enter the admin token to view product metrics.</p>
        <form
          className="mt-4 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            const t = input.trim();
            if (!t) return;
            try {
              sessionStorage.setItem(TOKEN_KEY, t);
            } catch {
              /* ignore */
            }
            setToken(t);
            setInput("");
          }}
        >
          <input
            type="password"
            className="input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Admin token"
            autoComplete="current-password"
          />
          <button type="submit" className="w-full rounded-full bg-ink px-4 py-2 text-paper">
            Open dashboard
          </button>
        </form>
        {error && <p className="mt-3 text-sm text-red-700">{error}</p>}
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-serif text-2xl md:text-3xl">Product analytics</h1>
          <p className="text-xs text-ink/60">
            Anonymous usage only · days in IST
            {data ? ` · updated ${new Date(data.generated_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {([7, 30, 90] as const).map((d) => (
            <button
              key={d}
              type="button"
              onClick={() => setDays(d)}
              className={`rounded-full border px-3 py-1 text-sm ${days === d ? "border-ink bg-ink text-paper" : "border-ink/20"}`}
            >
              {d}d
            </button>
          ))}
          <button type="button" onClick={() => void load()} className="rounded-full border border-ink/20 px-3 py-1 text-sm">
            {loading ? "…" : "Refresh"}
          </button>
          <button
            type="button"
            className="rounded-full border border-ink/20 px-3 py-1 text-sm"
            onClick={() => {
              try {
                sessionStorage.removeItem(TOKEN_KEY);
              } catch {
                /* ignore */
              }
              setToken("");
              setData(null);
            }}
          >
            Sign out
          </button>
        </div>
      </div>
      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Card label="Unique visitors" value={fmt(data.totals.unique_visitors)} hint={`${data.totals.new_visitors} new · ${data.totals.returning_visitors} returning`} />
            <Card label="Sessions" value={fmt(data.totals.sessions)} hint={`${fmt(data.totals.page_views)} page views`} />
            <Card label="Drafts succeeded" value={fmt(data.drafts.succeeded)} hint={`${fmt(data.drafts.success_rate_pct, "%")} success · ${fmt(data.drafts.failed)} failed`} />
            <Card label="Useful 👍 rate" value={fmt(data.feedback.up_rate_pct, "%")} hint={`${data.feedback.up} 👍 · ${data.feedback.down} 👎`} />
            <Card label="Draft latency p50 / p95" value={`${fmt(data.drafts.latency_p50_ms)} / ${fmt(data.drafts.latency_p95_ms)} ms`} />
            <Card label="Fallback-served drafts" value={fmt(data.drafts.fallback_share_pct, "%")} hint="LLM drafts not served by any Gemini key" />
            <Card label="Validator retry rate" value={fmt(data.drafts.validator_retry_rate_pct, "%")} hint={`avg ${fmt(data.drafts.avg_citations)} citations`} />
            <Card label="Follow-up usage" value={fmt(data.followups.usage_rate_pct, "%")} hint={`${data.followups.requested} follow-ups requested`} />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="Visitors & sessions per day">
              <LineChart
                data={data.daily}
                series={[
                  { key: "visitors", label: "Visitors" },
                  { key: "sessions", label: "Sessions" },
                  { key: "page_views", label: "Page views" },
                ]}
              />
            </Panel>
            <Panel title="Checks & drafts per day">
              <LineChart
                data={data.daily}
                series={[
                  { key: "gate_completed", label: "Gate completed" },
                  { key: "drafts_succeeded", label: "Drafts succeeded" },
                  { key: "drafts_failed", label: "Drafts failed" },
                ]}
              />
            </Panel>
          </div>

          <Panel title="Funnel (distinct visitors)">
            <Funnel steps={data.funnel} />
          </Panel>

          <div className="grid gap-4 md:grid-cols-2">
            <Panel title="Weekly uniques">
              {data.weekly.length === 0 ? (
                <p className="text-sm text-ink/50">No data yet.</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase text-ink/50">
                    <tr>
                      <th className="py-1">Week starting</th>
                      <th className="py-1 text-right">Visitors</th>
                      <th className="py-1 text-right">Sessions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.weekly.map((w) => (
                      <tr key={w.week_start} className="border-t border-ink/5">
                        <td className="py-1.5">{w.week_start}</td>
                        <td className="py-1.5 text-right tabular-nums">{w.visitors}</td>
                        <td className="py-1.5 text-right tabular-nums">{w.sessions}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Panel>
            <Panel title="Friction">
              <div className="grid grid-cols-2 gap-3">
                <Card label="Rate-limit hits" value={fmt(data.friction.rate_limited)} />
                <Card
                  label="Cold starts"
                  value={fmt(data.friction.cold_starts)}
                  hint={`avg wait ${fmt(data.friction.cold_start_avg_wait_seconds, " s")}`}
                />
                <Card label="Frontend errors" value={fmt(data.friction.frontend_errors)} />
                <Card label="Draft error rate" value={fmt(data.drafts.error_rate_pct, "%")} />
              </div>
              <div className="mt-4 grid gap-4 sm:grid-cols-2">
                <Breakdown title="Rate limits by kind" rows={rlKinds} />
                <Breakdown title="Draft failures by class" rows={data.drafts.failures_by_class} />
              </div>
            </Panel>
          </div>

          <Panel title={`Gate outcomes (${data.gate.completed})`}>
            <p className="mb-3 text-sm text-ink/70">
              Out of scope: {fmt(data.gate.out_of_scope_pct, "%")} · Wait (come back later): {fmt(data.gate.wait_pct, "%")}
            </p>
            <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              <Breakdown title="Track" rows={data.gate.by_track} />
              <Breakdown title="Status" rows={data.gate.by_status} />
              <Breakdown title="Reason code" rows={data.gate.by_reason_code} />
              <Breakdown title="Recommended channel" rows={data.gate.by_channel} />
            </div>
          </Panel>

          <div className="grid gap-4 md:grid-cols-2">
            <Panel title="Drafting provider share">
              <Breakdown title="Provider that served the draft" rows={data.drafts.provider_share} />
              <p className="mt-3 text-sm text-ink/70">
                Output used: {data.output_usage.copy_draft} copies · {data.output_usage.download} downloads
              </p>
            </Panel>
            <Panel title="Acquisition">
              <div className="grid gap-4 sm:grid-cols-2">
                <Breakdown title="Referrer domains" rows={data.acquisition.referrers} />
                <Breakdown title="UTM sources" rows={data.acquisition.utm_sources} />
                <Breakdown title="UTM campaigns" rows={data.acquisition.utm_campaigns} />
              </div>
            </Panel>
          </div>

          <Panel title="Recent feedback comments">
            {data.feedback.recent_comments.length === 0 ? (
              <p className="text-sm text-ink/50">No comments yet.</p>
            ) : (
              <ul className="divide-y divide-ink/5">
                {data.feedback.recent_comments.map((c, i) => (
                  <li key={i} className="py-2 text-sm">
                    <span className="mr-2">{c.helpful ? "👍" : "👎"}</span>
                    <span>{c.comment}</span>
                    <span className="ml-2 text-xs text-ink/50">
                      {c.track ?? ""} · {new Date(c.ts).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
