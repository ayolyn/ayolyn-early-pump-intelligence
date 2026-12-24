/**
 * Urgent High-Conviction Alert Engine (Telegram Bot API + Browser Notification + Sound)
 *
 * Works directly in the browser on Vercel (no backend required) AND deduplicates
 * alerts per token mint so you never get spammed for the same coin twice.
 *
 * Strictly research alerts only — never executes real trades.
 */

import type { TokenListItem } from '../types';

const TG_CONFIG_KEY = 'ayolyn_tg_alert_config_v1';
const SENT_MINTS_KEY = 'ayolyn_tg_sent_mints_v1';

export interface AlertConfig {
  telegramEnabled: boolean;
  botToken: string;
  chatId: string;
  browserAlertsEnabled: boolean;
  soundEnabled: boolean;
  minScore: number;
  minBuySellRatio: number;
  onlyLowOrModerateRisk: boolean;
}

export const DEFAULT_ALERT_CONFIG: AlertConfig = {
  telegramEnabled: false,
  botToken: '',
  chatId: '',
  browserAlertsEnabled: true,
  soundEnabled: true,
  minScore: 75,
  minBuySellRatio: 1.5,
  onlyLowOrModerateRisk: true,
};

export function loadAlertConfig(): AlertConfig {
  try {
    const raw = window.localStorage.getItem(TG_CONFIG_KEY);
    if (!raw) return DEFAULT_ALERT_CONFIG;
    return { ...DEFAULT_ALERT_CONFIG, ...(JSON.parse(raw) as Partial<AlertConfig>) };
  } catch {
    return DEFAULT_ALERT_CONFIG;
  }
}

export function saveAlertConfig(cfg: AlertConfig): void {
  try {
    window.localStorage.setItem(TG_CONFIG_KEY, JSON.stringify(cfg));
  } catch {
    // ignore storage errors
  }
}

function getSentMints(): Set<string> {
  try {
    const raw = window.localStorage.getItem(SENT_MINTS_KEY);
    return new Set(raw ? (JSON.parse(raw) as string[]) : []);
  } catch {
    return new Set();
  }
}

function markMintSent(mint: string): void {
  const set = getSentMints();
  set.add(mint);
  const arr = Array.from(set).slice(-300);
  try {
    window.localStorage.setItem(SENT_MINTS_KEY, JSON.stringify(arr));
  } catch {
    // ignore
  }
}

export function playAlertBeep(): void {
  try {
    const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(880, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(1320, ctx.currentTime + 0.14);
    gain.gain.setValueAtTime(0.12, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.25);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.25);
  } catch {
    // browser autoplay policy may block until user interaction
  }
}

export async function sendTelegramDirect(
  botToken: string,
  chatId: string,
  text: string
): Promise<{ ok: boolean; error?: string }> {
  const token = botToken.trim();
  const chat = chatId.trim();
  if (!token || !chat) {
    return { ok: false, error: 'Missing Telegram Bot Token or Chat ID' };
  }
  try {
    const res = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        chat_id: chat,
        text,
        disable_web_page_preview: true,
      }),
    });
    const body = (await res.json()) as { ok?: boolean; description?: string };
    if (!res.ok || !body.ok) {
      return { ok: false, error: body.description || `HTTP ${res.status}` };
    }
    return { ok: true };
  } catch (err: unknown) {
    return { ok: false, error: err instanceof Error ? err.message : String(err) };
  }
}

export function formatUrgentTokenAlert(t: TokenListItem): string {
  const ts = new Date().toUTCString().replace('GMT', 'UTC');
  const mcap = t.market_cap_usd ? `$${Math.round(t.market_cap_usd).toLocaleString()}` : 'N/A';
  const bs = t.buy_sell_ratio !== null ? t.buy_sell_ratio.toFixed(2) : 'N/A';
  return (
    `🚨 AYOLYN HIGH-CONVICTION PUMP.FUN ALERT\n\n` +
    `🕒 ${ts}\n` +
    `Token: ${t.name || 'Unnamed'} ($${t.symbol || 'N/A'})\n` +
    `Score: ${(t.opportunity_score ?? 0).toFixed(1)}/100 (${t.score_classification || 'ALERT'})\n` +
    `Risk: ${t.risk_classification}\n\n` +
    `📊 Live Metrics:\n` +
    `• Market Cap: ${mcap}\n` +
    `• Buys / Sells: ${t.unique_buyers} / ${t.unique_sellers} (Ratio: ${bs})\n` +
    `• Est. SOL Volume: ${t.sol_volume.toFixed(2)} SOL\n\n` +
    `Mint (CA):\n${t.mint}\n\n` +
    `🟣 Pump.fun: https://pump.fun/coin/${t.mint}\n` +
    `🔎 Solscan: https://solscan.io/token/${t.mint}\n\n` +
    `DYOR — High-risk memecoin screening alert, not financial advice.`
  );
}

export async function checkAndDispatchUrgentAlerts(tokens: TokenListItem[]): Promise<TokenListItem[]> {
  const cfg = loadAlertConfig();
  if (!cfg.telegramEnabled && !cfg.browserAlertsEnabled) return [];

  const sent = getSentMints();
  const newlyAlerted: TokenListItem[] = [];

  for (const t of tokens) {
    if (sent.has(t.mint)) continue;
    const score = t.opportunity_score ?? 0;
    if (score < cfg.minScore) continue;
    if (t.hard_rejected) continue;
    if (
      cfg.onlyLowOrModerateRisk &&
      t.risk_classification !== 'LOW RISK SIGNALS' &&
      t.risk_classification !== 'MODERATE RISK SIGNALS'
    ) {
      continue;
    }
    if ((t.buy_sell_ratio ?? 0) < cfg.minBuySellRatio) continue;

    markMintSent(t.mint);
    newlyAlerted.push(t);

    if (cfg.soundEnabled) {
      playAlertBeep();
    }

    if (cfg.browserAlertsEnabled && 'Notification' in window && Notification.permission === 'granted') {
      try {
        new Notification(`🚨 AYOLYN Alert: $${t.symbol || 'TOKEN'} (${score.toFixed(0)}/100)`, {
          body: `MCap: ${t.market_cap_usd ? `$${Math.round(t.market_cap_usd).toLocaleString()}` : 'N/A'} | Buys: ${t.unique_buyers} | ${t.risk_classification}`,
          icon: '/favicon.svg',
        });
      } catch {
        // ignore notification errors
      }
    }

    if (cfg.telegramEnabled && cfg.botToken && cfg.chatId) {
      await sendTelegramDirect(cfg.botToken, cfg.chatId, formatUrgentTokenAlert(t));
    }

    // Cap to 2 alerts per sync cycle so user is never flooded
    if (newlyAlerted.length >= 2) break;
  }

  return newlyAlerted;
}
