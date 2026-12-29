const API_BASE = ((import.meta.env.VITE_API_BASE_URL as string | undefined) || "").replace(/\/$/, "");

const VISITOR_KEY = "nd_visitor_id";
const SESSION_KEY = "nd_session_id";

function randomId(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `nd-${Math.random().toString(36).slice(2)}${Date.now().toString(36)}`;
  }
}

function readOrCreate(storage: Storage, key: string): string {
  try {
    const existing = storage.getItem(key);
    if (existing) return existing;
    const id = randomId();
    storage.setItem(key, id);
    return id;
  } catch {
    return randomId();
  }
}

/** Random anonymous visitor id persisted in localStorage (not linked to any identity). */
export function getVisitorId(): string {
  return readOrCreate(window.localStorage, VISITOR_KEY);
}

/** Random session id kept in sessionStorage (new per browser tab session). */
export function getSessionId(): string {
  return readOrCreate(window.sessionStorage, SESSION_KEY);
}

export function analyticsHeaders(): Record<string, string> {
  try {
    return { "X-Visitor-Id": getVisitorId(), "X-Session-Id": getSessionId() };
  } catch {
    return {};
  }
}

export type ClientEvent =
  | "page_view"
  | "gate_started"
  | "copy_draft"
  | "download"
  | "cold_start_shown"
  | "frontend_error";

/** Fire-and-forget. Uses sendBeacon when available so events survive page unloads. */
export function trackEvent(event: ClientEvent, properties: Record<string, unknown> = {}): void {
  try {
    if (window.location.pathname.startsWith("/admin")) return;
    const body = JSON.stringify({
      event,
      visitor_id: getVisitorId(),
      session_id: getSessionId(),
      properties,
    });
    const url = `${API_BASE}/api/v1/events`;
    if (navigator.sendBeacon) {
      const blob = new Blob([body], { type: "text/plain" });
      if (navigator.sendBeacon(url, blob)) return;
    }
    void fetch(url, {
      method: "POST",
      body,
      headers: { "Content-Type": "text/plain" },
      keepalive: true,
    }).catch(() => undefined);
  } catch {
    /* analytics must never break the app */
  }
}

function referrerDomain(): string | undefined {
  try {
    if (!document.referrer) return undefined;
    const host = new URL(document.referrer).hostname.toLowerCase();
    if (!host || host === window.location.hostname) return undefined;
    return host.replace(/^www\./, "");
  } catch {
    return undefined;
  }
}

function utm(name: string): string | undefined {
  try {
    const v = new URLSearchParams(window.location.search).get(name);
    return v ? v.slice(0, 64) : undefined;
  } catch {
    return undefined;
  }
}

let lastPageView = "";

export function trackPageView(path: string): void {
  if (path.startsWith("/admin")) return;
  const key = `${path}|${window.location.search}`;
  if (key === lastPageView) return;
  lastPageView = key;
  const props: Record<string, unknown> = { path };
  const ref = referrerDomain();
  if (ref) props.referrer_domain = ref;
  for (const k of ["utm_source", "utm_medium", "utm_campaign"]) {
    const v = utm(k);
    if (v) props[k] = v;
  }
  trackEvent("page_view", props);
}

export function installErrorTracking(): void {
  window.addEventListener("error", () => {
    trackEvent("frontend_error", { kind: "error", path: window.location.pathname });
  });
  window.addEventListener("unhandledrejection", () => {
    trackEvent("frontend_error", { kind: "unhandled_rejection", path: window.location.pathname });
  });
}
