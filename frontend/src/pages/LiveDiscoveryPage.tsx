import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { RiskBadge, ScoreBadge } from '../components/StatusBadge';
import type { TokenListItem } from '../types';

interface LiveDiscoveryPageProps {
  onSelectToken: (mint: string) => void;
}

type SortKey = 'newest' | 'score' | 'buyers' | 'volume' | 'mcap';
type FilterKey = 'all' | 'promising' | 'low_mod_risk' | 'active_buyers';

const fmtAge = (sec: number) => {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m > 0 ? `${m}m ${s}s` : `${s}s`;
};

const fmtUsd = (val: number | null) =>
  val !== null ? `$${val.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : '—';

export const LiveDiscoveryPage: React.FC<LiveDiscoveryPageProps> = ({ onSelectToken }) => {
  const [tokens, setTokens] = useState<TokenListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [lastSync, setLastSync] = useState<string>('');
  const [search, setSearch] = useState('');
  const [filterBy, setFilterBy] = useState<FilterKey>('all');
  const [sortBy, setSortBy] = useState<SortKey>('score');

  useEffect(() => {
    let active = true;
    const load = () =>
      api
        .getTokens(200)
        .then((res) => {
          if (active) {
            setTokens(res.tokens);
            setLoading(false);
            setLastSync(new Date().toLocaleTimeString());
          }
        })
        .catch(() => {
          if (active) setLoading(false);
        });
    load();
    const id = setInterval(load, 2500);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  const displayed = useMemo(() => {
    const q = search.trim().toLowerCase();
    let list = tokens.filter((t) => {
      if (q) {
        const match =
          (t.name || '').toLowerCase().includes(q) ||
          (t.symbol || '').toLowerCase().includes(q) ||
          t.mint.toLowerCase().includes(q);
        if (!match) return false;
      }
      if (filterBy === 'promising') return (t.opportunity_score ?? 0) >= 50;
      if (filterBy === 'low_mod_risk')
        return (
          t.risk_classification === 'LOW RISK SIGNALS' ||
          t.risk_classification === 'MODERATE RISK SIGNALS'
        );
      if (filterBy === 'active_buyers') return t.unique_buyers >= 5;
      return true;
    });

    list = [...list].sort((a, b) => {
      if (sortBy === 'score') return (b.opportunity_score ?? -1) - (a.opportunity_score ?? -1);
      if (sortBy === 'buyers') return b.unique_buyers - a.unique_buyers;
      if (sortBy === 'volume') return b.sol_volume - a.sol_volume;
      if (sortBy === 'mcap') return (b.market_cap_usd ?? -1) - (a.market_cap_usd ?? -1);
      return new Date(b.discovered_at).getTime() - new Date(a.discovered_at).getTime();
    });
    return list;
  }, [tokens, search, filterBy, sortBy]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Live Discovery</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Real-time Pump.fun launches streaming on-chain (click any row for full analysis)
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono text-zinc-400">
          <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
          <span>{displayed.length} / {tokens.length} tokens</span>
          {lastSync && <span className="text-zinc-500">· Sync {lastSync}</span>}
        </div>
      </div>

      <div className="terminal-card p-3 flex flex-wrap items-center gap-2">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search name, ticker, or mint..."
          className="bg-[#0b0e14] border border-[#1f2633] rounded px-3 py-1.5 text-xs font-mono text-zinc-100 w-64 focus:outline-none focus:border-emerald-500"
        />
        <select
          value={filterBy}
          onChange={(e) => setFilterBy(e.target.value as FilterKey)}
          className="bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-1.5 text-xs font-mono text-zinc-200"
        >
          <option value="all">Filter: All Launches</option>
          <option value="promising">Filter: Score 50+ (Watchlist/Opp)</option>
          <option value="low_mod_risk">Filter: Low / Moderate Risk</option>
          <option value="active_buyers">Filter: 5+ Unique Buyers</option>
        </select>
        <select
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as SortKey)}
          className="bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-1.5 text-xs font-mono text-zinc-200"
        >
          <option value="score">Sort: Highest Score</option>
          <option value="newest">Sort: Newest Launch</option>
          <option value="buyers">Sort: Unique Buyers</option>
          <option value="volume">Sort: SOL Volume</option>
          <option value="mcap">Sort: Market Cap</option>
        </select>
      </div>

      {/* Mobile Card List (< md) */}
      <div className="md:hidden space-y-2.5">
        {loading ? (
          <div className="terminal-card p-6 text-center text-zinc-500 font-mono text-xs">
            Loading discovered tokens...
          </div>
        ) : displayed.length === 0 ? (
          <div className="terminal-card p-6 text-center text-zinc-500 font-mono text-xs">
            No tokens match the current filter yet.
          </div>
        ) : (
          displayed.map((t) => (
            <div
              key={t.mint}
              onClick={() => onSelectToken(t.mint)}
              className="terminal-card p-3.5 space-y-2 active:bg-[#151b26] cursor-pointer"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-medium text-sm text-zinc-100">
                    {t.name || 'Unnamed'}{' '}
                    <span className="font-mono text-xs text-zinc-400">(${t.symbol || '—'})</span>
                  </div>
                  <div className="text-[11px] font-mono text-zinc-500">
                    {t.mint.slice(0, 8)}...{t.mint.slice(-6)} · {fmtAge(t.token_age_seconds)}
                  </div>
                </div>
                <ScoreBadge score={t.opportunity_score} />
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px] font-mono">
                <div className="bg-[#0b0e14] rounded p-1.5 border border-[#1f2633]">
                  <div className="text-zinc-500">Buyers</div>
                  <div className="text-emerald-400">{t.unique_buyers}</div>
                </div>
                <div className="bg-[#0b0e14] rounded p-1.5 border border-[#1f2633]">
                  <div className="text-zinc-500">SOL Vol</div>
                  <div className="text-zinc-200">{t.sol_volume.toFixed(2)}</div>
                </div>
                <div className="bg-[#0b0e14] rounded p-1.5 border border-[#1f2633]">
                  <div className="text-zinc-500">MCap</div>
                  <div className="text-zinc-200">{fmtUsd(t.market_cap_usd)}</div>
                </div>
              </div>
                  <div className="flex items-center justify-between gap-2 pt-1">
                    <RiskBadge classification={t.risk_classification} />
                    <a
                      href={`https://pump.fun/coin/${t.mint}`}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="text-[11px] font-mono text-emerald-400 hover:underline"
                    >
                      Pump.fun ↗
                    </a>
                  </div>
            </div>
          ))
        )}
      </div>

      {/* Desktop Table (md+) */}
      <div className="hidden md:block terminal-card overflow-x-auto">
        <table className="w-full text-left border-collapse text-sm">
          <thead>
            <tr className="border-b border-[#1f2633] text-[11px] uppercase tracking-wider text-zinc-400 font-mono">
              <th className="py-3 px-4">Token</th>
              <th className="py-3 px-3">Ticker</th>
              <th className="py-3 px-3">Launch Age</th>
              <th className="py-3 px-3">Market Cap</th>
              <th className="py-3 px-3">SOL Volume</th>
              <th className="py-3 px-3">Unique Buyers</th>
              <th className="py-3 px-3">Buy/Sell</th>
              <th className="py-3 px-3">Score</th>
              <th className="py-3 px-4">Risk Classification</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#1a202c]">
            {loading ? (
              <tr>
                <td colSpan={9} className="py-8 text-center text-zinc-500 font-mono text-xs">
                  Loading discovered tokens...
                </td>
              </tr>
            ) : displayed.length === 0 ? (
              <tr>
                <td colSpan={9} className="py-8 text-center text-zinc-500 font-mono text-xs">
                  No tokens match the current filter yet.
                </td>
              </tr>
            ) : (
              displayed.map((t) => (
                <tr
                  key={t.mint}
                  onClick={() => onSelectToken(t.mint)}
                  className="hover:bg-[#151b26] cursor-pointer transition-colors"
                >
                  <td className="py-2.5 px-4">
                    <div className="font-medium text-zinc-100">{t.name || 'Unnamed'}</div>
                    <div className="text-[11px] font-mono text-zinc-500">
                      {t.mint.slice(0, 8)}...{t.mint.slice(-6)}
                    </div>
                  </td>
                  <td className="py-2.5 px-3 font-mono text-zinc-300">{t.symbol || '—'}</td>
                  <td className="py-2.5 px-3 font-mono text-zinc-300">{fmtAge(t.token_age_seconds)}</td>
                  <td className="py-2.5 px-3 font-mono text-zinc-200">{fmtUsd(t.market_cap_usd)}</td>
                  <td className="py-2.5 px-3 font-mono text-zinc-200">{t.sol_volume.toFixed(2)} SOL</td>
                  <td className="py-2.5 px-3 font-mono text-emerald-400">{t.unique_buyers}</td>
                  <td className="py-2.5 px-3 font-mono text-zinc-300">
                    {t.buy_sell_ratio !== null ? t.buy_sell_ratio.toFixed(2) : '—'}
                  </td>
                  <td className="py-2.5 px-3">
                    <ScoreBadge score={t.opportunity_score} classification={t.score_classification} />
                  </td>
                  <td className="py-2.5 px-4">
                        <div className="flex items-center justify-between gap-2 pt-1">
                    <RiskBadge classification={t.risk_classification} />
                    <a
                      href={`https://pump.fun/coin/${t.mint}`}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="text-[11px] font-mono text-emerald-400 hover:underline"
                    >
                      Pump.fun ↗
                    </a>
                  </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
