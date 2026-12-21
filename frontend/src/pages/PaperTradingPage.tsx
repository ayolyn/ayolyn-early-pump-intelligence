import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { MetricCard } from '../components/MetricCard';
import type { PaperTradesResponse } from '../types';

export const PaperTradingPage: React.FC = () => {
  const [data, setData] = useState<PaperTradesResponse | null>(null);
  const [strategyFilter, setStrategyFilter] = useState<string>('');

  useEffect(() => {
    let active = true;
    const load = () =>
      api
        .getPaperTrades(undefined, strategyFilter || undefined)
        .then((res) => {
          if (active) setData(res);
        })
        .catch(() => {});
    load();
    const id = setInterval(load, 5000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [strategyFilter]);

  const openTrades = (data?.trades || []).filter((t) => t.status === 'open');
  const closedTrades = (data?.trades || []).filter((t) => t.status !== 'open');

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Simulated Paper Trading</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            $0 real funds spent. Independent strategy comparison on post-alert executable quotes.
          </p>
        </div>
        <select
          value={strategyFilter}
          onChange={(e) => setStrategyFilter(e.target.value)}
          className="bg-[#10141c] border border-[#1f2633] rounded px-3 py-1.5 text-xs font-mono text-zinc-200"
        >
          <option value="">All Strategies</option>
          <option value="STRATEGY_A">STRATEGY_A (-20% SL / +40% TP)</option>
          <option value="STRATEGY_B">STRATEGY_B (+20% Trailing)</option>
          <option value="STRATEGY_C">STRATEGY_C (15m Time Exit)</option>
          <option value="STRATEGY_D">STRATEGY_D (60m Max Hold)</option>
        </select>
      </div>

      {data && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          {Object.entries(data.strategy_balances_usd).map(([strat, bal]) => (
            <MetricCard
              key={strat}
              label={`${strat} Virtual Cash`}
              value={`$${bal.toFixed(2)}`}
              sublabel="Simulated balance"
              tone={bal > 100 ? 'positive' : bal < 100 ? 'negative' : 'neutral'}
            />
          ))}
        </div>
      )}

      <div className="terminal-card overflow-x-auto">
        <div className="p-4 border-b border-[#1f2633] text-sm font-medium">
          Open Simulated Positions ({openTrades.length})
        </div>
        <table className="w-full text-left text-xs font-mono">
          <thead>
            <tr className="border-b border-[#1f2633] text-zinc-400">
              <th className="py-2.5 px-4">Mint</th>
              <th className="py-2.5 px-3">Strategy</th>
              <th className="py-2.5 px-3">Size</th>
              <th className="py-2.5 px-3">Entry Price</th>
              <th className="py-2.5 px-3">Current Price</th>
              <th className="py-2.5 px-3">Unrealised PnL</th>
              <th className="py-2.5 px-4">Source</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a202c]">
            {openTrades.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-6 text-center text-zinc-500">
                  No open simulated positions.
                </td>
              </tr>
            ) : (
              openTrades.map((t) => (
                <tr key={t.id}>
                  <td className="py-2 px-4 text-zinc-200">{t.mint.slice(0, 10)}...</td>
                  <td className="py-2 px-3 text-zinc-300">{t.strategy}</td>
                  <td className="py-2 px-3">${t.position_size_usd.toFixed(2)}</td>
                  <td className="py-2 px-3">${t.entry_price_usd.toFixed(8)}</td>
                  <td className="py-2 px-3">
                    {t.current_price_usd !== null ? `$${t.current_price_usd.toFixed(8)}` : '—'}
                  </td>
                  <td
                    className={`py-2 px-3 ${
                      (t.unrealised_pnl_usd || 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'
                    }`}
                  >
                    {t.unrealised_pnl_usd !== null ? `$${t.unrealised_pnl_usd.toFixed(2)}` : '—'}
                  </td>
                  <td className="py-2 px-4 text-zinc-500">{t.entry_data_source}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="terminal-card overflow-x-auto">
        <div className="p-4 border-b border-[#1f2633] text-sm font-medium">
          Closed & Historical Paper Trades ({closedTrades.length})
        </div>
        <table className="w-full text-left text-xs font-mono">
          <thead>
            <tr className="border-b border-[#1f2633] text-zinc-400">
              <th className="py-2.5 px-4">Mint</th>
              <th className="py-2.5 px-3">Strategy</th>
              <th className="py-2.5 px-3">Status</th>
              <th className="py-2.5 px-3">Entry</th>
              <th className="py-2.5 px-3">Exit</th>
              <th className="py-2.5 px-3">Realised PnL</th>
              <th className="py-2.5 px-4">Exit Reason</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a202c]">
            {closedTrades.length === 0 ? (
              <tr>
                <td colSpan={7} className="py-6 text-center text-zinc-500">
                  No closed simulated trades yet.
                </td>
              </tr>
            ) : (
              closedTrades.map((t) => (
                <tr key={t.id}>
                  <td className="py-2 px-4 text-zinc-200">{t.mint.slice(0, 10)}...</td>
                  <td className="py-2 px-3 text-zinc-300">{t.strategy}</td>
                  <td className="py-2 px-3 text-zinc-400">{t.status}</td>
                  <td className="py-2 px-3">${t.entry_price_usd.toFixed(8)}</td>
                  <td className="py-2 px-3">
                    {t.exit_price_usd !== null ? `$${t.exit_price_usd.toFixed(8)}` : 'Unverifiable'}
                  </td>
                  <td
                    className={`py-2 px-3 ${
                      (t.realised_pnl_usd || 0) > 0
                        ? 'text-emerald-400'
                        : (t.realised_pnl_usd || 0) < 0
                        ? 'text-rose-400'
                        : 'text-zinc-400'
                    }`}
                  >
                    {t.realised_pnl_usd !== null
                      ? `$${t.realised_pnl_usd >= 0 ? '+' : ''}${t.realised_pnl_usd.toFixed(2)} (${t.realised_pnl_pct?.toFixed(1)}%)`
                      : 'N/A'}
                  </td>
                  <td className="py-2 px-4 text-zinc-400">{t.exit_reason || '—'}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
