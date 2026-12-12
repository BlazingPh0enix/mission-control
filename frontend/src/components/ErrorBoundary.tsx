import { Component, type ErrorInfo, type ReactNode } from "react";

/** Last-resort boundary: a render throw shows a recovery card, not a blank page. */
export class ErrorBoundary extends Component<{ children: ReactNode },
  { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // Keep the details in the console; the UI stays calm.
    console.error("Unhandled UI error", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="grid min-h-dvh place-items-center bg-zinc-50 px-4
                      dark:bg-zinc-950">
        <div className="w-full max-w-md rounded-2xl border border-zinc-200 bg-white p-6
                        text-center shadow-sm dark:border-zinc-800 dark:bg-zinc-900">
          <h1 className="text-lg font-bold">Something broke in the interface</h1>
          <p className="mt-2 text-sm text-zinc-500 dark:text-zinc-400">
            Your chats and builds are safe. Reload to continue.
          </p>
          <button
            onClick={() => { this.setState({ error: null }); window.location.assign("/"); }}
            className="mt-4 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold
                       text-white transition hover:bg-emerald-500"
          >
            Reload
          </button>
        </div>
      </div>
    );
  }
}
