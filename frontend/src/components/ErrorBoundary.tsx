import React from 'react';

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, message: '' };
  }

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error.message || 'Unexpected rendering error' };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen bg-[#090b0f] text-zinc-100 flex items-center justify-center p-6">
          <div className="terminal-card p-6 max-w-md space-y-3 border-rose-500/40">
            <div className="text-sm font-semibold text-rose-400">AYOLYN UI Recovery</div>
            <div className="text-xs font-mono text-zinc-400">{this.state.message}</div>
            <button
              onClick={() => window.location.reload()}
              className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs text-white"
            >
              Reload Dashboard
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
