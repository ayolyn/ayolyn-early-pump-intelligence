import React, { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api } from '../api/client';
import { RiskBadge, ScoreBadge } from '../components/StatusBadge';
import type { TokenDetailData } from '../types';

interface TokenAnalysisPageProps {
  selectedMint: string | null;
  onSelectMint: (mint: string) => void;
  onDraftAiPost?: (mint: string) => void;
}

export const TokenAnalysisPage: React.FC<TokenAnalysisPageProps> = ({
  selectedMint,
  onSelectMint,
  onDraftAiPost,
}) => {
  const [mintInput, setMintInput] = useState(selectedMint || '');
  const [copiedMint, setCopiedMint] = useState(false);
  const [paperBuyMsg, setPaperBuyMsg] = useState<string | null>(null);
  const [detail, setDetail] = useState<TokenDetailData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedMint) return;
    let active = true;
    setMintInput(selectedMint);
    const load = () =>
      api
        .getTokenDetail(selectedMint)
        .then((res) => {
          if (active) {
            setDetail(res);
            setError(null);
          }
        })
        .catch((err) => {
          if (active) {
            setDetail(null);
            setError(err.message);
          }
        });
    load();
    const id = setInterval(load, 4000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [selectedMint]);

  const handleLookup = (e: React.FormEvent) => {
    e.preventDefault();
    if (mintInput.trim()) onSelectMint(mintInput.trim());
  };

  const chartData = (detail?.observations || []).map((o) => ({
    time: new Date(o.observed_at).toLocaleTimeString(),
    priceUsd: o.price_usd,
    volumeSol: Number((o.sol_spent + o.sol_received).toFixed(3)),
    progress: o.bonding_curve_progress_pct,
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Token Analysis</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Creator intelligence, holder concentration, bonding curve progress, risk & scoring breakdown
          </p>
        </div>
        <form onSubmit={handleLookup} className="flex gap-2">
          <input
            value={mintInput}
            onChange={(e) => setMintInput(e.target.value)}
            placeholder="Enter token mint address..."
            className="bg-[#10141c] border border-[#1f2633] rounded px-3 py-1.5 text-xs font-mono w-72 text-zinc-100 focus:outline-none focus:border-emerald-500"
          />
          <button
            type="submit"
            className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-medium text-white"
          >
            Inspect
          </button>
        </form>
      </div>

      {error && (
        <div className="terminal-card p-4 text-rose-400 font-mono text-xs">{error}</div>
      )}
      {paperBuyMsg && (
        <div className="terminal-card p-3 text-emerald-400 font-mono text-xs border-emerald-500/30">
          {paperBuyMsg}
        </div>
      )}

      {!detail ? (
        <div className="terminal-card p-8 text-center text-zinc-500 font-mono text-xs">
          Select a token from Live Discovery or paste a mint address above.
        </div>
      ) : (
        <>
          <div className="terminal-card p-4 flex flex-wrap items-center justify-between gap-4">
            <div>
              <div className="text-lg font-semibold">
                {detail.token.name || 'Unnamed'}{' '}
                <span className="text-zinc-400 font-mono text-sm">({detail.token.symbol || '—'})</span>
              </div>
              <div className="text-xs font-mono text-zinc-400 mt-1">Mint: {detail.token.mint}</div>
              <div className="text-xs font-mono text-zinc-500 mt-0.5">
                Creator: {detail.token.creator_wallet} ({detail.creator_history.length} recorded launches)
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {detail.opportunity_score && (
                <ScoreBadge
                  score={detail.opportunity_score.total_score}
                  classification={detail.opportunity_score.classification}
                />
              )}
              {detail.risk_assessment && (
                <RiskBadge classification={detail.risk_assessment.classification} />
              )}
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard.writeText(detail.token.mint).catch(() => {});
                  setCopiedMint(true);
                  setTimeout(() => setCopiedMint(false), 1800);
                }}
                className="px-2.5 py-1 rounded border border-[#1f2633] text-xs font-mono text-zinc-300 hover:border-emerald-500"
              >
                {copiedMint ? 'Copied CA ✓' : 'Copy CA'}
              </button>
              <button
                type="button"
                onClick={async () => {
                  const tr = await api.simulateQuickPaperBuy(detail.token.mint);
                  setPaperBuyMsg(
                    tr ? 'Simulated $5 paper buy opened! View in Paper Trading.' : 'Live USD quote unavailable.'
                  );
                  setTimeout(() => setPaperBuyMsg(null), 3500);
                }}
                className="px-2.5 py-1 rounded bg-sky-600/20 border border-sky-500/40 text-xs font-mono text-sky-300 hover:bg-sky-600/30"
              >
                + $5 Paper Buy
              </button>
              {onDraftAiPost && (
                <button
                  type="button"
                  onClick={() => onDraftAiPost(detail.token.mint)}
                  className="px-2.5 py-1 rounded bg-emerald-600/20 border border-emerald-500/40 text-xs font-mono text-emerald-300 hover:bg-emerald-600/30"
                >
                  ✨ Draft AI Post
                </button>
              )}
              <a
                href={detail.token.solscan_url}
                target="_blank"
                rel="noreferrer"
                className="px-2.5 py-1 rounded border border-[#1f2633] text-xs font-mono text-zinc-300 hover:border-emerald-500"
              >
                Solscan ↗
              </a>
              <a
                href={detail.token.pumpfun_url}
                target="_blank"
                rel="noreferrer"
                className="px-2.5 py-1 rounded border border-[#1f2633] text-xs font-mono text-zinc-300 hover:border-emerald-500"
              >
                Pump.fun ↗
              </a>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="terminal-card p-4">
              <h2 className="text-sm font-medium text-zinc-200 mb-3">Price Trajectory (USD)</h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                    <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                    <YAxis stroke="#64748b" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                    <Area type="monotone" dataKey="priceUsd" stroke="#10b981" fill="#10b98122" />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="terminal-card p-4">
              <h2 className="text-sm font-medium text-zinc-200 mb-3">Cumulative Volume (SOL)</h2>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1f2633" />
                    <XAxis dataKey="time" stroke="#64748b" fontSize={11} />
                    <YAxis stroke="#64748b" fontSize={11} />
                    <Tooltip contentStyle={{ backgroundColor: '#10141c', borderColor: '#1f2633' }} />
                    <Bar dataKey="volumeSol" fill="#38bdf8" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="terminal-card p-4 space-y-2">
              <h2 className="text-sm font-medium text-zinc-200">Opportunity Scoring Breakdown</h2>
              {detail.opportunity_score ? (
                <div className="space-y-2">
                  {detail.opportunity_score.breakdown.map((c) => (
                    <div key={c.name} className="text-xs border-b border-[#1a202c] pb-2">
                      <div className="flex justify-between font-mono">
                        <span className="text-zinc-300">{c.name}</span>
                        <span className="text-emerald-400">
                          {c.score.toFixed(1)} / {c.max_score.toFixed(0)}
                        </span>
                      </div>
                      <div className="text-zinc-500 mt-0.5">{c.reason}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-xs text-zinc-500 font-mono">Not scored yet.</div>
              )}
            </div>

            <div className="terminal-card p-4 space-y-3">
              <h2 className="text-sm font-medium text-zinc-200">Risk Assessment & Holder Concentration</h2>
              <div className="grid grid-cols-3 gap-2 text-xs font-mono">
                <div className="p-2 rounded bg-[#0b0e14] border border-[#1f2633]">
                  <div className="text-zinc-500">Top 1</div>
                  <div className="text-zinc-100 mt-0.5">
                    {detail.holders.top1_holder_pct != null ? `${detail.holders.top1_holder_pct}%` : 'Unavailable'}
                  </div>
                </div>
                <div className="p-2 rounded bg-[#0b0e14] border border-[#1f2633]">
                  <div className="text-zinc-500">Top 5</div>
                  <div className="text-zinc-100 mt-0.5">
                    {detail.holders.top5_holder_pct != null ? `${detail.holders.top5_holder_pct}%` : 'Unavailable'}
                  </div>
                </div>
                <div className="p-2 rounded bg-[#0b0e14] border border-[#1f2633]">
                  <div className="text-zinc-500">Top 10</div>
                  <div className="text-zinc-100 mt-0.5">
                    {detail.holders.top10_holder_pct != null ? `${detail.holders.top10_holder_pct}%` : 'Unavailable'}
                  </div>
                </div>
              </div>
              {detail.risk_assessment && (
                <div className="text-xs space-y-1.5 text-zinc-300">
                  <div>{detail.risk_assessment.summary}</div>
                  {detail.risk_assessment.wallet_cluster_summary && (
                    <div className="text-zinc-400 font-mono">
                      Clusters: {detail.risk_assessment.wallet_cluster_summary}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="terminal-card overflow-x-auto">
            <div className="p-4 border-b border-[#1f2633] text-sm font-medium">
              Recent On-Chain Transactions ({detail.transactions.length})
            </div>
            <table className="w-full text-left text-xs font-mono">
              <thead>
                <tr className="border-b border-[#1f2633] text-zinc-400">
                  <th className="py-2 px-4">Time (UTC)</th>
                  <th className="py-2 px-3">Side</th>
                  <th className="py-2 px-3">Wallet</th>
                  <th className="py-2 px-3">SOL</th>
                  <th className="py-2 px-3">Tokens</th>
                  <th className="py-2 px-4">Slot</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1a202c]">
                {detail.transactions.slice(-30).reverse().map((tx) => (
                  <tr key={tx.signature}>
                    <td className="py-2 px-4 text-zinc-400">
                      {new Date(tx.tx_timestamp).toLocaleTimeString()}
                    </td>
                    <td
                      className={`py-2 px-3 uppercase ${
                        tx.side === 'buy' ? 'text-emerald-400' : 'text-rose-400'
                      }`}
                    >
                      {tx.side}
                    </td>
                    <td className="py-2 px-3 text-zinc-300">
                      {tx.wallet.slice(0, 8)}...{tx.is_creator ? ' [CREATOR]' : ''}
                    </td>
                    <td className="py-2 px-3 text-zinc-200">{tx.sol_amount.toFixed(4)}</td>
                    <td className="py-2 px-3 text-zinc-300">{tx.token_amount.toLocaleString()}</td>
                    <td className="py-2 px-4 text-zinc-500">{tx.slot}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
};
