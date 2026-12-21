import React from 'react';

interface MetricCardProps {
  label: string;
  value: string;
  sublabel?: string;
  tone?: 'neutral' | 'positive' | 'negative' | 'warning';
}

export const MetricCard: React.FC<MetricCardProps> = ({
  label,
  value,
  sublabel,
  tone = 'neutral',
}) => {
  const toneClass =
    tone === 'positive'
      ? 'text-emerald-400'
      : tone === 'negative'
      ? 'text-rose-400'
      : tone === 'warning'
      ? 'text-amber-400'
      : 'text-zinc-100';

  return (
    <div className="terminal-card p-4">
      <div className="text-xs uppercase tracking-wider text-zinc-400">{label}</div>
      <div className={`mt-1.5 text-2xl font-semibold font-mono ${toneClass}`}>{value}</div>
      {sublabel && <div className="mt-1 text-xs text-zinc-500">{sublabel}</div>}
    </div>
  );
};
