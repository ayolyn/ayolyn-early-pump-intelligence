import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { BackendConnectCard } from '../components/BackendConnectCard';
import { MetricCard } from '../components/MetricCard';
import type { SystemHealthData } from '../types';

export const SystemHealthPage: React.FC = () => {
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .getHealth()
      .then((res) => {
        setHealth(res);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
      });
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, [load]);

  if (error && !health) {
    return <BackendConnectCard title="System Health — Backend Offline" errorMessage={error} onConnected={load} />;
  }
  if (!health) {
    return <div className="text-zinc-400 font-mono text-sm">Loading system health...</div>;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold">System Health</h1>
        <p className="text-xs text-zinc-400 mt-0.5">
          WebSocket stream, RPC/DexScreener status, rate-limit warnings, and SQLite telemetry
        </p>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          label="WebSocket Status"
          value={health.websocket.connected ? 'CONNECTED' : 'DISCONNECTED'}
          sublabel={`Reconnects: ${health.websocket.reconnect_count}`}
          tone={health.websocket.connected ? 'positive' : 'warning'}
        />
        <MetricCard
          label="RPC Errors / 429s"
          value={`${health.rpc.error_count} / ${health.rpc.rate_limit_warnings}`}
          sublabel={health.rpc.helius_configured ? 'Helius RPC' : 'Fallback Public RPC'}
          tone={health.rpc.rate_limit_warnings > 0 ? 'warning' : 'neutral'}
        />
        <MetricCard
          label="DexScreener Errors"
          value={`${health.dexscreener.error_count}`}
          sublabel={`429 warnings: ${health.dexscreener.rate_limit_warnings}`}
        />
        <MetricCard
          label="Database Status"
          value={health.database.status.toUpperCase()}
          sublabel={`${health.database.total_tokens} tokens persisted`}
          tone="positive"
        />
      </div>

      <div className="terminal-card p-4 grid grid-cols-1 md:grid-cols-2 gap-3 text-xs font-mono">
        <div>WS Endpoint: {health.websocket.endpoint}</div>
        <div>Messages Processed: {health.websocket.messages_processed}</div>
        <div>Last Discovery: {health.websocket.last_discovery_at || 'None yet'}</div>
        <div>Last Trade Event: {health.websocket.last_trade_at || 'None yet'}</div>
        <div className="text-rose-400">WS Last Error: {health.websocket.last_error || 'None'}</div>
        <div className="text-rose-400">RPC Last Error: {health.rpc.last_error || 'None'}</div>
      </div>

      <div className="terminal-card overflow-x-auto">
        <div className="p-4 border-b border-[#1f2633] text-sm font-medium">
          Recent System Logs
        </div>
        <table className="w-full text-left text-xs font-mono">
          <thead>
            <tr className="border-b border-[#1f2633] text-zinc-400">
              <th className="py-2 px-4">Time (UTC)</th>
              <th className="py-2 px-3">Level</th>
              <th className="py-2 px-3">Component</th>
              <th className="py-2 px-4">Message</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a202c]">
            {health.recent_logs.length === 0 ? (
              <tr>
                <td colSpan={4} className="py-6 text-center text-zinc-500">
                  No system logs recorded yet.
                </td>
              </tr>
            ) : (
              health.recent_logs.map((lg) => (
                <tr key={lg.id}>
                  <td className="py-2 px-4 text-zinc-400">
                    {new Date(lg.created_at).toLocaleTimeString()}
                  </td>
                  <td
                    className={`py-2 px-3 ${
                      lg.level === 'ERROR'
                        ? 'text-rose-400'
                        : lg.level === 'WARNING'
                        ? 'text-amber-400'
                        : 'text-emerald-400'
                    }`}
                  >
                    {lg.level}
                  </td>
                  <td className="py-2 px-3 text-zinc-300">{lg.component}</td>
                  <td className="py-2 px-4 text-zinc-200">{lg.message}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
