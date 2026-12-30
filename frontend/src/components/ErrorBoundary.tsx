import { Component, type ReactNode } from "react";

/** Shows a reload prompt instead of a blank page if rendering throws. */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="mx-auto mt-16 max-w-md p-6 text-center" role="alert">
        <p className="text-lg">Something went wrong. Please reload the page.</p>
        <button
          type="button"
          className="mt-4 rounded-full bg-ink px-5 py-2.5 text-paper"
          onClick={() => window.location.reload()}
        >
          Reload
        </button>
      </div>
    );
  }
}
