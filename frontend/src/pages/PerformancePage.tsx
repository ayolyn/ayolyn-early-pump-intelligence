import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import { BackendConnectCard } from '../components/BackendConnectCard';
import { MetricCard } from '../components/MetricCard';
import type { PerformanceReport } from '../types';

export const PerformancePage: React.FC = () => {
  const [period, setPeriod] = useState<'all_time' | 'daily' | 'weekly' | 'monthly'>('all_time');
  const [report, setReport] = useState<PerformanceReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = React.useCallback(() => {
    api
      .getPerformance(period)
      .then((res) => {
        setReport(res);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
      });
  }, [period]);

  useEffect(() => {
    load();
  }, [load]);

  if (error && !report) {
    return <BackendConnectCard title="Performance Analytics — Backend Offline" errorMessage={error} onConnected={load} />;
  }
  if (!report) {
    return <div className="text-zinc-400 font-mono text-sm">Loading performance analytics...</div>;
  }

  const stratChart = Object.entries(report.by_strategy).map(([name, m]) => ({
    name,
    netPnl: m.net_pnl_usd,
    winRate: m.win_rate_pct ?? 0,
  }));

  const ageChart = Object.entries(report.by_launch_age).map(([bucket, m]) => ({
    bucket,
    netPnl: m.net_pnl_usd,
    trades: m.closed_trades,
  }));

  const scoreChart = Object.entries(report.by_score_range).map(([bucket, m]) => ({
    bucket,
    netPnl: m.net_pnl_usd,
    trades: m.closed_trades,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Performance Analytics</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Simulated PnL, drawdown, win rate, and strategy comparison across identical signals
          </p>
        </div>
        <div className="flex gap-1 bg-[#10141c] p-1 rounded border border-[#1f2633]">
          {(['all_time', 'daily', 'weekly', 'monthly'] as const).map((p) => (
            <button
              key={p}
              onClick={() => setPeriod(p)}
              className={`px-3 py-1 rounded text-xs font-mono uppercase ${
                period === p ? 'bg-emerald-600 text-white' : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {p.replace('_', ' ')}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="Net Simulated PnL"
          value={`${report.overall.net_pnl_usd >= 0 ? '+' : ''}$${report.overall.net_pnl_usd.toFixed(2)}`}
          tone={report.overall.net_pnl_usd > 0 ? 'positive' : report.overall.net_pnl_usd < 0 ? 'negative' : 'neutral'}
        />
        <MetricCard
          label="Win Rate"
          value={report.overall.win_rate_pct !== null ? `${report.overall.win_rate_pct.toFixed(1)}%` : 'N/A'}
          sublabel={`${report.overall.winning_trades}W / ${report.overall.losing_trades}L`}
        />
        <MetricCard
          label="Max Drawdown"
          value={`-$${report.overall.max_drawdown_usd.toFixed(2)}`}
          tone={report.overall.max_drawdown_usd > 0 ? 'negative' : 'neutral'}
        />
        <MetricCard
          label="Best Strategy"
          value={report.best_strategy || 'N/A'}
          sublabel={report.worst_strategy ? `Worst: ${report.worst_strategy}` : 'No closed trades'}
          tone="positive"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="terminal-card p-4">
          <h2 className="text-sm font-medium mb-3">Simulated Equity Curve (USD)</h2>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={report.overall.equity_curve}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                <XAxis dataKey="timestamp" hide />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                <Line type="monotone" dataKey="equity_usd" stroke="#10b981" strokeWidth={2} dot={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="terminal-card p-4">
          <h2 className="text-sm font-medium mb-3">Strategy Comparison (Net PnL USD)</h2>
          <div className="h-60">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={stratChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                <XAxis dataKey="name" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                <Bar dataKey="netPnl" fill="#10b981" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="terminal-card p-4">
          <h2 className="text-sm font-medium mb-3">Performance by Token Launch Age</h2>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={ageChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                <XAxis dataKey="bucket" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                <Bar dataKey="netPnl" fill="#38bdf8" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="terminal-card p-4">
          <h2 className="text-sm font-medium mb-3">Performance by Opportunity Score Range</h2>
          <div className="h-52">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={scoreChart}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                <XAxis dataKey="bucket" stroke="#64748b" fontSize={11} />
                <YAxis stroke="#64748b" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                <Bar dataKey="netPnl" fill="#a78bfa" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
