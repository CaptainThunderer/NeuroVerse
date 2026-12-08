import React from "react";

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<
  { children: React.ReactNode },
  ErrorBoundaryState
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || "Unexpected rendering error in NEUROVERSE dashboard.",
    };
  }

  componentDidCatch(error: Error): void {
    console.error("NEUROVERSE dashboard render error:", error);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="w-screen h-screen bg-[#030712] text-slate-100 flex items-center justify-center p-6">
          <div className="max-w-lg w-full rounded-2xl border border-red-500/40 bg-slate-900/90 p-6 space-y-4 shadow-2xl">
            <h1 className="text-lg font-semibold text-red-300">
              NEUROVERSE Dashboard Render Error
            </h1>
            <p className="text-sm text-slate-300">{this.state.message}</p>
            <p className="text-xs text-slate-400">
              If WebGL is disabled or a stale browser session caused this error, try reloading the
              page or switching to Low visual quality. Technical details are logged in the browser
              console.
            </p>
            <div className="flex items-center gap-3 pt-1">
              <button
                onClick={() => window.location.reload()}
                className="px-4 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-xs font-semibold"
              >
                Reload Dashboard
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
