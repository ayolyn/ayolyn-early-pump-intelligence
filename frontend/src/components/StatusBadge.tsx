import React from 'react';

export const RiskBadge: React.FC<{ classification: string }> = ({ classification }) => {
  const style =
    classification === 'LOW RISK SIGNALS'
      ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
      : classification === 'MODERATE RISK SIGNALS'
      ? 'bg-amber-500/15 text-amber-400 border-amber-500/30'
      : classification === 'HIGH RISK SIGNALS'
      ? 'bg-rose-500/15 text-rose-400 border-rose-500/30'
      : 'bg-zinc-700/30 text-zinc-400 border-zinc-600/40';

  return (
    <span className={`inline-block px-2 py-0.5 text-[11px] font-mono border rounded ${style}`}>
      {classification}
    </span>
  );
};

export const ScoreBadge: React.FC<{ score: number | null; classification?: string | null }> = ({
  score,
  classification,
}) => {
  if (score === null || score === undefined) {
    return <span className="text-zinc-500 font-mono text-xs">—</span>;
  }
  const style =
    score >= 85
      ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
      : score >= 70
      ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
      : score >= 50
      ? 'bg-amber-500/10 text-amber-300 border-amber-500/30'
      : 'bg-zinc-800 text-zinc-400 border-zinc-700';

  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 text-xs font-mono border rounded ${style}`}>
      <span>{score.toFixed(1)}</span>
      {classification && <span className="text-[10px] opacity-80">{classification}</span>}
    </span>
  );
};
