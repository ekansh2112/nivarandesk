import { useEffect, useState } from "react";
import { pingHealth } from "../lib/api";
import { trackEvent } from "../lib/analytics";

export default function WakeBanner() {
  const [state, setState] = useState<"idle" | "waking" | "ready" | "error">("idle");

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    let attempt = 0;
    const startedAt = Date.now();
    let bannerShown = false;

    async function probe() {
      if (cancelled) return;
      if (attempt === 0) setState("waking");
      try {
        await pingHealth();
        if (!cancelled) {
          setState("ready");
          if (bannerShown || Date.now() - startedAt >= 3000) {
            trackEvent("cold_start_shown", {
              wait_seconds: Math.round((Date.now() - startedAt) / 100) / 10,
              outcome: "ready",
            });
          }
        }
      } catch {
        if (cancelled) return;
        attempt += 1;
        if (attempt <= 4) {
          bannerShown = true;
          setState("waking");
          timer = window.setTimeout(() => void probe(), 5000);
        } else {
          setState("error");
          if (bannerShown) {
            trackEvent("cold_start_shown", {
              wait_seconds: Math.round((Date.now() - startedAt) / 100) / 10,
              outcome: "timeout",
            });
          }
        }
      }
    }

    void probe();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, []);

  if (state === "ready" || state === "idle") return null;
  return (
    <div
      className="mb-4 flex items-center gap-2 rounded-lg border border-teal/30 bg-teal/10 px-3 py-2 text-sm text-teal"
      role="status"
    >
      {state === "waking" && (
        <span className="inline-block h-2 w-2 shrink-0 animate-pulse rounded-full bg-teal" />
      )}
      <span>
        {state === "waking"
          ? "Waking up server (takes ~15–20s on first visit)... Your form is ready to fill."
          : "Server is still warming up. You can fill the form — we will retry automatically when you submit."}
      </span>
    </div>
  );
}
