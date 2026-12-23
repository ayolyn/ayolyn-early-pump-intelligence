import React, { useCallback, useEffect, useState } from 'react';
import { api, getApiBase, setApiBase } from '../api/client';
import { BackendConnectCard } from '../components/BackendConnectCard';
import type { PublicSettings } from '../types';

export const SettingsPage: React.FC = () => {
  const [settings, setSettings] = useState<PublicSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const load = useCallback(() => {
    api
      .getSettings()
      .then((res) => {
        setSettings(res);
        setError(null);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
      });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  if (error && !settings) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">Settings</h1>
        <BackendConnectCard title="Backend Connection Settings" errorMessage={error} onConnected={load} />
      </div>
    );
  }
  if (!settings) {
    return <div className="text-zinc-400 font-mono text-sm">Loading settings...</div>;
  }

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const updated = await api.updateSettings({
        score_watchlist_threshold: settings.score_watchlist_threshold,
        score_opportunity_threshold: settings.score_opportunity_threshold,
        score_high_priority_threshold: settings.score_high_priority_threshold,
        monitor_poll_interval_seconds: settings.monitor_poll_interval_seconds,
        paper_trading_enabled: settings.paper_trading_enabled,
        paper_starting_balance_usd: settings.paper_starting_balance_usd,
        paper_position_size_usd: settings.paper_position_size_usd,
        paper_max_concurrent_positions: settings.paper_max_concurrent_positions,
        telegram_enabled: settings.telegram_enabled,
        scoring_weights: settings.scoring_weights,
        strategy_config: settings.strategy_config,
      });
      setSettings(updated);
      setSavedMsg('Settings saved to SQLite.');
      setTimeout(() => setSavedMsg(null), 3000);
    } catch (err: unknown) {
      setSavedMsg(`Error: ${err instanceof Error ? err.message : String(err)}`);
    }
  };

  return (
    <form onSubmit={handleSave} className="space-y-6 max-w-4xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold">Settings</h1>
          <p className="text-xs text-zinc-400 mt-0.5">
            Runtime thresholds, scoring weights, and paper-trading parameters (API secrets stay in .env)
          </p>
        </div>
        <button
          type="submit"
          className="px-4 py-2 rounded bg-emerald-600 hover:bg-emerald-500 text-xs font-medium text-white"
        >
          Save Configuration
        </button>
      </div>

      {savedMsg && (
        <div className="terminal-card p-3 text-xs font-mono text-emerald-400">{savedMsg}</div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="terminal-card p-4 space-y-3">
          <h2 className="text-sm font-medium">Alert Thresholds & Monitoring</h2>
          {(
            [
              ['score_watchlist_threshold', 'Watchlist Threshold (0-100)'],
              ['score_opportunity_threshold', 'Opportunity Alert Threshold'],
              ['score_high_priority_threshold', 'High-Priority Threshold'],
              ['monitor_poll_interval_seconds', 'Monitor Poll Interval (s)'],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="block text-xs">
              <span className="text-zinc-400">{label}</span>
              <input
                type="number"
                value={settings[key]}
                onChange={(e) => setSettings({ ...settings, [key]: Number(e.target.value) })}
                className="mt-1 w-full bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-1.5 font-mono text-zinc-100"
              />
            </label>
          ))}
        </div>

        <div className="terminal-card p-4 space-y-3">
          <h2 className="text-sm font-medium">Paper Trading (Simulated Only)</h2>
          <label className="flex items-center gap-2 text-xs text-zinc-300">
            <input
              type="checkbox"
              checked={settings.paper_trading_enabled}
              onChange={(e) =>
                setSettings({ ...settings, paper_trading_enabled: e.target.checked })
              }
            />
            Enable Automated Paper Trading ($0 Real Funds)
          </label>
          {(
            [
              ['paper_starting_balance_usd', 'Virtual Starting Balance ($)'],
              ['paper_position_size_usd', 'Simulated Position Size ($)'],
              ['paper_max_concurrent_positions', 'Max Concurrent Open Positions'],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="block text-xs">
              <span className="text-zinc-400">{label}</span>
              <input
                type="number"
                value={settings[key]}
                onChange={(e) => setSettings({ ...settings, [key]: Number(e.target.value) })}
                className="mt-1 w-full bg-[#0b0e14] border border-[#1f2633] rounded px-2.5 py-1.5 font-mono text-zinc-100"
              />
            </label>
          ))}
        </div>

        <div className="terminal-card p-4 space-y-2">
          <h2 className="text-sm font-medium">Opportunity Scoring Weights</h2>
          {Object.entries(settings.scoring_weights).map(([k, v]) => (
            <label key={k} className="flex items-center justify-between gap-2 text-xs">
              <span className="text-zinc-400 font-mono">{k}</span>
              <input
                type="number"
                value={v}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scoring_weights: { ...settings.scoring_weights, [k]: Number(e.target.value) },
                  })
                }
                className="w-20 bg-[#0b0e14] border border-[#1f2633] rounded px-2 py-1 font-mono text-right text-zinc-100"
              />
            </label>
          ))}
        </div>

        <div className="terminal-card p-4 space-y-2">
          <h2 className="text-sm font-medium">Integrations & Exit Strategies</h2>
          <div className="text-xs font-mono text-zinc-400">
            Helius API Key (.env):{' '}
            <span className={settings.helius_configured ? 'text-emerald-400' : 'text-amber-400'}>
              {settings.helius_configured ? 'CONFIGURED' : 'NOT SET'}
            </span>
          </div>
          <div className="text-xs font-mono text-zinc-400">
            Telegram Credentials (.env):{' '}
            <span className={settings.telegram_configured ? 'text-emerald-400' : 'text-amber-400'}>
              {settings.telegram_configured ? 'CONFIGURED' : 'NOT SET'}
            </span>
          </div>
          <label className="flex items-center gap-2 text-xs text-zinc-300 pt-1">
            <input
              type="checkbox"
              checked={settings.telegram_enabled}
              onChange={(e) => setSettings({ ...settings, telegram_enabled: e.target.checked })}
            />
            Enable Telegram Alerts
          </label>
          <div className="pt-2 border-t border-[#1f2633] space-y-1.5">
            {Object.entries(settings.strategy_config).map(([k, v]) => (
              <label key={k} className="flex items-center justify-between gap-2 text-xs">
                <span className="text-zinc-400 font-mono">{k}</span>
                <input
                  type="number"
                  value={v}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      strategy_config: { ...settings.strategy_config, [k]: Number(e.target.value) },
                    })
                  }
                  className="w-20 bg-[#0b0e14] border border-[#1f2633] rounded px-2 py-1 font-mono text-right text-zinc-100"
                />
              </label>
            ))}
          </div>
        </div>
      </div>

      <details className="terminal-card p-4">
        <summary className="text-xs font-mono text-zinc-400 cursor-pointer select-none">
          Advanced: Custom Local / Cloud Scanner Backend (Optional — currently{' '}
          {getApiBase() ? getApiBase() : 'Live Cloud Radar'})
        </summary>
        <div className="mt-3 space-y-2">
          <BackendConnectCard
            title="Optional Custom Python Scanner URL"
            onConnected={() => window.location.reload()}
          />
          {getApiBase() && (
            <button
              type="button"
              onClick={() => {
                setApiBase('');
                window.location.reload();
              }}
              className="text-xs font-mono text-amber-400 hover:underline"
            >
              Reset to default Live Cloud Radar (Zero-Setup Mode)
            </button>
          )}
        </div>
      </details>
    </form>
  );
};
