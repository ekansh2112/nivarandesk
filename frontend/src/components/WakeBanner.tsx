import { useEffect, useState } from "react";
import { pingHealth } from "../lib/api";

export default function WakeBanner() {
  const [state, setState] = useState<"idle" | "waking" | "ready" | "error">("idle");

  useEffect(() => {
    let cancelled = false;
    setState("waking");
    const started = Date.now();
    pingHealth()
      .then(() => {
        if (cancelled) return;
        setState("ready");
      })
      .catch(() => {
        if (cancelled) return;
        setState(Date.now() - started < 2000 ? "waking" : "error");
        window.setTimeout(() => {
          pingHealth()
            .then(() => !cancelled && setState("ready"))
            .catch(() => !cancelled && setState("error"));
        }, 8000);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (state === "ready" || state === "idle") return null;
  return (
    <div
      className="mb-4 rounded-lg border border-teal/30 bg-teal/10 px-3 py-2 text-sm text-teal"
      role="status"
    >
      {state === "waking"
        ? "Waking the free-tier server. This can take about a minute if it was asleep — your form is safe."
        : "Could not reach the API yet. You can still fill the form; we will retry when you check eligibility."}
    </div>
  );
}
