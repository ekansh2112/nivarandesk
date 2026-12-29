import { Link, NavLink } from "react-router-dom";
import type { ReactNode } from "react";
import AnalyticsTracker from "./AnalyticsTracker";

const DISCLAIMER =
  "NivaranDesk is an independent informational drafting tool. It is not legal advice and is not affiliated with EPFO, the Government of India, or the Reserve Bank of India.";

export default function Layout({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col">
      <AnalyticsTracker />
      <header className="border-b border-ink/10 bg-ink text-paper">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-4 py-4">
          <Link to="/" className="font-serif text-xl tracking-tight">
            NivaranDesk
          </Link>
          <nav className="flex gap-4 text-sm">
            <NavLink to="/guides/epfo-rejection-codes" className="hover:text-saffron">
              EPFO
            </NavLink>
            <NavLink to="/guides/rbi-30-day-rule" className="hover:text-saffron">
              RBI 30-day
            </NavLink>
            <NavLink to="/about" className="hover:text-saffron">
              About
            </NavLink>
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-5xl flex-1 px-4 py-8">{children}</main>
      <footer className="border-t border-ink/10 bg-white/40">
        <div className="mx-auto max-w-5xl px-4 py-6 text-sm text-ink/70">
          <p className="disclaimer mb-3">{DISCLAIMER}</p>
          <p className="disclaimer mb-3">
            Privacy note: we count anonymous usage (a random browser ID, pages visited, and which
            steps were used) to improve NivaranDesk. We never store your complaint text, names,
            phone numbers, account numbers, emails, or IP addresses in analytics.
          </p>
          <div className="flex flex-wrap gap-4">
            <Link to="/privacy" className="underline">
              Privacy
            </Link>
            <Link to="/about" className="underline">
              About
            </Link>
            <Link to="/contact" className="underline">
              Contact
            </Link>
            <a href="mailto:ekanshgupta2112@gmail.com" className="underline">
              ekanshgupta2112@gmail.com
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
