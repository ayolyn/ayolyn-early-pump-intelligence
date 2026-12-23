import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { BackendConnectCard } from '../components/BackendConnectCard';
import { MetricCard } from '../components/MetricCard';
import type { OverviewData } from '../types';

export const OverviewPage: React.FC = () => {
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .getOverview()
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
      });
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 3000);
    return () => clearInterval(id);
  }, [load]);

  if (error && !data) {
    return (
      <div className="space-y-4">
        <div>
          <h1 className="text-xl font-semibold">System Overview</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time Pump.fun early discovery and simulated paper-trading telemetry
          </p>
        </div>
        <BackendConnectCard errorMessage={error} onConnected={load} />
      </div>
    );
  }
  if (!data) {
    return <div className="text-zinc-400 font-mono text-sm">Loading overview...</div>;
  }

  const pnlTone =
    data.total_simulated_pnl_usd > 0
      ? 'positive'
      : data.total_simulated_pnl_usd < 0
      ? 'negative'
      : 'neutral';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">System Overview</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time Pump.fun early discovery and simulated paper-trading telemetry
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono">
          <span
            className={`px-2.5 py-1 rounded border ${
              data.scanner_connected
                ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                : 'bg-amber-500/15 text-amber-400 border-amber-500/30'
            }`}
          >
            {data.scanner_connected ? 'SCANNER CONNECTED' : 'SCANNER DISCONNECTED'}
          </span>
          <span className="px-2.5 py-1 rounded border bg-zinc-900 text-zinc-300 border-zinc-700">
            REAL FUNDS: $0.00
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Total Tokens Detected"
          value={String(data.total_tokens_detected)}
          sublabel="Stored in SQLite"
        />
        <MetricCard
          label="Active Monitoring Sessions"
          value={String(data.active_monitoring_sessions)}
          sublabel="0-5m + shortlisted"
        />
        <MetricCard
          label="Opportunities Identified"
          value={String(data.opportunities_identified)}
          sublabel="Qualifying alerts"
          tone="positive"
        />
        <MetricCard
          label="Open Paper Trades"
          value={String(data.open_paper_trades)}
          sublabel="Simulated positions"
        />
        <MetricCard
          label="Virtual Balance (Strat A)"
          value={`$${data.virtual_balance_usd.toFixed(2)}`}
          sublabel={`Start: $${data.virtual_starting_balance_usd.toFixed(2)}`}
        />
        <MetricCard
          label="Total Simulated PnL"
          value={`${data.total_simulated_pnl_usd >= 0 ? '+' : ''}$${data.total_simulated_pnl_usd.toFixed(2)}`}
          sublabel="Across all closed paper trades"
          tone={pnlTone}
        />
        <MetricCard
          label="Win Rate"
          value={data.win_rate_pct !== null ? `${data.win_rate_pct.toFixed(1)}%` : 'N/A'}
          sublabel={data.best_strategy ? `Best: ${data.best_strategy}` : 'No closed trades yet'}
          tone={data.win_rate_pct !== null && data.win_rate_pct >= 50 ? 'positive' : 'neutral'}
        />
        <MetricCard
          label="Integrations"
          value={data.helius_configured ? 'Helius RPC' : 'Public RPC'}
          sublabel={`Telegram: ${data.telegram_configured ? 'Configured' : 'Standby'}`}
          tone={data.helius_configured ? 'positive' : 'warning'}
        />
      </div>
    </div>
  );
};
