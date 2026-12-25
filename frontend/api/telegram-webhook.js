/**
 * 24/7 Interactive Telegram Intelligence Bot (Vercel Serverless Function)
 * Endpoint: https://ayolyn-early-pump-intelligence.vercel.app/api/telegram-webhook
 *
 * Features (0-cost, 24/7, no PC needed):
 * - 1-Tap Inline Buttons on every alert & reply: $5 PnL, $10 PnL, Callout, Deep Risk, Refresh, Pump.fun, Solscan
 * - Real on-chain RugCheck safety scan (lpLockedPct, normalized risk score, danger/warn flags)
 * - Live DexScreener Solana/Pump.fun market data (price, MCap, liquidity, 5m/1h change, buys/sells)
 * - Slash commands: /trends, /latest, /safe, /pnl, /callout, /check, /help
 * - Swipe-reply to any alert or paste any Solana CA in natural language
 * - Strictly research & simulated PnL only ($0 real auto-trading).
 */

const DEX_PROFILES_URL = 'https://api.dexscreener.com/token-profiles/latest/v1';
const DEX_TOKENS_URL = 'https://api.dexscreener.com/tokens/v1/solana';
const RUGCHECK_SUMMARY_URL = 'https://api.rugcheck.xyz/v1/tokens';
const SOLANA_MINT_RE = /\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/g;

function extractMint(text) {
  if (!text) return null;
  const matches = text.match(SOLANA_MINT_RE) || [];
  const pumpMatch = matches.find((m) => m.endsWith('pump'));
  if (pumpMatch) return pumpMatch;
  return matches.find((m) => m.length >= 36) || null;
}

function extractUsdAmount(text) {
  if (!text) return 5;
  const m =
    text.match(/\$\s*(\d+(?:\.\d+)?)/i) ||
    text.match(/\b(\d+(?:\.\d+)?)\s*(?:usd|dollars?|bucks?)\b/i) ||
    text.match(/\b(?:buy|pnl)\s+(\d+(?:\.\d+)?)\b/i);
  if (m) {
    const v = Number(m[1]);
    if (v > 0 && v <= 100000) return v;
  }
  return 5;
}

function fmtUsd(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return 'N/A';
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `$${Math.round(n).toLocaleString()}`;
  return `$${n.toFixed(2)}`;
}

function coinKeyboard(mint) {
  return {
    inline_keyboard: [
      [
        { text: '💰 $5 PnL', callback_data: `pnl5:${mint}` },
        { text: '💵 $10 PnL', callback_data: `pnl10:${mint}` },
        { text: '🔄 Refresh', callback_data: `ref:${mint}` },
      ],
      [
        { text: '📢 Callout', callback_data: `call:${mint}` },
        { text: '🔍 Deep Risk', callback_data: `risk:${mint}` },
      ],
      [
        { text: '🟣 Pump.fun', url: `https://pump.fun/coin/${mint}` },
        { text: '🔎 Solscan', url: `https://solscan.io/token/${mint}` },
        { text: '📈 Chart', url: `https://dexscreener.com/solana/${mint}` },
      ],
    ],
  };
}

function mainMenuKeyboard() {
  return {
    inline_keyboard: [
      [
        { text: '🔥 Trending Top 5', callback_data: 'cmd:trends' },
        { text: '🆕 Latest Coins', callback_data: 'cmd:latest' },
      ],
      [
        { text: '🛡️ Low-Risk Picks', callback_data: 'cmd:safe' },
        { text: '🌐 Open Web App', url: 'https://ayolyn-early-pump-intelligence.vercel.app/' },
      ],
    ],
  };
}

async function fetchBestPair(mint) {
  try {
    const res = await fetch(`${DEX_TOKENS_URL}/${mint}`);
    if (!res.ok) return null;
    const pairs = await res.json();
    if (!Array.isArray(pairs) || pairs.length === 0) return null;
    return pairs.reduce((best, cur) =>
      (cur?.liquidity?.usd || 0) > (best?.liquidity?.usd || 0) ? cur : best
    );
  } catch {
    return null;
  }
}

async function fetchRugCheck(mint) {
  try {
    const res = await fetch(`${RUGCHECK_SUMMARY_URL}/${mint}/report/summary`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

async function fetchLiveSolanaPairs() {
  const profRes = await fetch(DEX_PROFILES_URL);
  if (!profRes.ok) return [];
  const profiles = await profRes.json();
  const solMints = Array.from(
    new Set(
      (Array.isArray(profiles) ? profiles : [])
        .filter((p) => p.chainId === 'solana' && p.tokenAddress)
        .map((p) => p.tokenAddress)
    )
  ).slice(0, 25);
  if (!solMints.length) return [];

  const pairsRes = await fetch(`${DEX_TOKENS_URL}/${solMints.join(',')}`);
  if (!pairsRes.ok) return [];
  const pairs = await pairsRes.json();
  const bestByMint = new Map();
  for (const p of Array.isArray(pairs) ? pairs : []) {
    const m = p.baseToken?.address;
    if (!m) continue;
    const prev = bestByMint.get(m);
    if (!prev || (p.liquidity?.usd || 0) > (prev.liquidity?.usd || 0)) {
      bestByMint.set(m, p);
    }
  }
  return Array.from(bestByMint.values());
}

function buildLiveSnapshot(pair) {
  const base = pair.baseToken || {};
  const symbol = base.symbol || 'TOKEN';
  const name = base.name || 'Unnamed';
  const mint = base.address || '';
  const priceUsd = Number(pair.priceUsd || 0);
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const vol1h = Number(pair.volume?.h1 ?? pair.volume?.m5 ?? 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);
  const ratio = sells > 0 ? (buys / sells).toFixed(2) : String(buys);
  const c5m = pair.priceChange?.m5;
  const c1h = pair.priceChange?.h1;

  return (
    `📡 LIVE SNAPSHOT: $${symbol} (${name})\n\n` +
    `• Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'}\n` +
    `• Market Cap: ${fmtUsd(mcap)} | Liquidity: ${fmtUsd(liq)}\n` +
    `• 1h Volume: ${fmtUsd(vol1h)}\n` +
    `• 5m / 1h Change: ${c5m ?? 'N/A'}% / ${c1h ?? 'N/A'}%\n` +
    `• 1h Buys / Sells: ${buys} / ${sells} (${ratio}x)\n\n` +
    `CA:\n${mint}\n\n` +
    `Tap any button below for instant PnL, Deep Risk, or a Callout:`
  );
}

function computePnlBreakdown(pair, amountUsd) {
  const base = pair.baseToken || {};
  const symbol = base.symbol || 'TOKEN';
  const name = base.name || 'Unnamed';
  const mint = base.address || '';
  const priceUsd = Number(pair.priceUsd || 0);
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);
  const change5m = pair.priceChange?.m5;
  const change1h = pair.priceChange?.h1;

  const impactRate = liq > 0 ? Math.min(0.2, 0.5 * (amountUsd / liq)) : 0.02;
  const entrySlipFee = 0.01 + 0.015 + impactRate;
  const exitSlipFee = 0.01 + 0.015 + impactRate;
  const netEntryUsd = amountUsd * (1 - entrySlipFee);

  const scenarios = [
    { label: 'Stop-Loss (-20%)', mult: 0.8 },
    { label: 'Breakeven (1.0x)', mult: 1.0 },
    { label: 'Quick TP (+40%)', mult: 1.4 },
    { label: '2x Move (+100%)', mult: 2.0 },
    { label: '5x Runner (+400%)', mult: 5.0 },
    { label: '10x Runner (+900%)', mult: 10.0 },
  ];

  const lines = scenarios.map((s) => {
    const netOut = netEntryUsd * s.mult * (1 - exitSlipFee);
    const netPnl = netOut - amountUsd;
    const sign = netPnl >= 0 ? '+' : '';
    const targetMcap = mcap > 0 ? ` (MCap ${fmtUsd(mcap * s.mult)})` : '';
    return `• ${s.label}: ${sign}$${netPnl.toFixed(2)} net → $${netOut.toFixed(2)}${targetMcap}`;
  });

  const riskNote =
    liq < 5000
      ? '⚠️ LOW LIQUIDITY WARNING: Thin exit pool — high slippage risk!'
      : sells > buys * 1.3
      ? '⚠️ ELEVATED SELL PRESSURE: More sells than buys right now.'
      : '✅ Liquidity & buy/sell flow look active (still high-risk memecoin).';

  return (
    `💰 LIVE TRADE SIMULATION: $${symbol} (${name})\n\n` +
    `If you place a $${amountUsd.toFixed(2)} buy right now:\n` +
    `• Live Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'}\n` +
    `• Live MCap: ${fmtUsd(mcap)} | Liquidity: ${fmtUsd(liq)}\n` +
    `• 5m / 1h Change: ${change5m ?? 'N/A'}% / ${change1h ?? 'N/A'}%\n` +
    `• 1h Buys / Sells: ${buys} / ${sells}\n` +
    `• Est. Round-Trip Fees + Slippage: ~${((entrySlipFee + exitSlipFee) * 100).toFixed(1)}%\n\n` +
    `📊 Estimated Net Profit / Loss:\n` +
    `${lines.join('\n')}\n\n` +
    `${riskNote}\n\n` +
    `CA: ${mint}\n` +
    `Simulated estimate only — DYOR, not financial advice.`
  );
}

function buildCallout(pair) {
  const base = pair.baseToken || {};
  const symbol = base.symbol || 'TOKEN';
  const name = base.name || 'Unnamed';
  const mint = base.address || '';
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);
  const ratio = sells > 0 ? (buys / sells).toFixed(2) : String(buys);
  const volUsd = Number(pair.volume?.h1 ?? pair.volume?.m5 ?? 0);

  return (
    `🚨 PUMP.FUN RADAR CALLOUT: $${symbol} (${name})\n\n` +
    `Early momentum catching real buyer flow on Solana right now:\n\n` +
    `• MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n` +
    `• 1h Volume: ${fmtUsd(volUsd)}\n` +
    `• Flow: ${buys} buys vs ${sells} sells (${ratio}x ratio)\n\n` +
    `CA:\n${mint}\n\n` +
    `🟣 Pump.fun: https://pump.fun/coin/${mint}\n` +
    `🔎 Solscan: https://solscan.io/token/${mint}\n\n` +
    `Manage risk & check top holders before entering. DYOR, NFA.`
  );
}

async function buildDeepRiskReport(mint, pair) {
  const rug = await fetchRugCheck(mint);
  const sym = pair?.baseToken?.symbol || 'TOKEN';
  const name = pair?.baseToken?.name || 'Unnamed';
  const liq = Number(pair?.liquidity?.usd || 0);
  const mcap = Number(pair?.marketCap || pair?.fdv || 0);

  let rugLines = '• RugCheck data unavailable right now.';
  let verdict = '⚠️ INSUFFICIENT DATA — Verify manually on Solscan.';

  if (rug) {
    const normScore = rug.score_normalised ?? rug.score ?? 'N/A';
    const lpLocked = rug.lpLockedPct !== undefined ? `${Number(rug.lpLockedPct).toFixed(1)}%` : 'N/A';
    const risks = Array.isArray(rug.risks) ? rug.risks : [];
    const dangerCount = risks.filter((r) => r.level === 'danger').length;
    const warnCount = risks.filter((r) => r.level === 'warn').length;

    const riskBullets = risks.length
      ? risks
          .slice(0, 5)
          .map((r) => `  - [${String(r.level || 'info').toUpperCase()}] ${r.name}${r.value ? ` (${r.value})` : ''}`)
          .join('\n')
      : '  - No on-chain RugCheck warnings flagged.';

    rugLines =
      `• RugCheck Risk Score: ${normScore}/100 (lower = safer)\n` +
      `• LP Locked: ${lpLocked}\n` +
      `• Flags (${dangerCount} danger / ${warnCount} warn):\n${riskBullets}`;

    if (dangerCount > 0 || liq < 2500) {
      verdict = '🔴 HIGH RISK — Danger flags or thin liquidity detected. Extreme caution!';
    } else if (warnCount > 0 || liq < 7500) {
      verdict = '🟡 MODERATE RISK — Check top holders & chart before sizing in.';
    } else {
      verdict = '🟢 LOW RISK SIGNALS — Clean RugCheck & healthy liquidity (still volatile memecoin).';
    }
  }

  return (
    `🔍 DEEP RISK & RUGCHECK: $${sym} (${name})\n\n` +
    `• Live MCap: ${fmtUsd(mcap)} | Liquidity: ${fmtUsd(liq)}\n` +
    `${rugLines}\n\n` +
    `Verdict: ${verdict}\n\n` +
    `CA: ${mint}\n` +
    `DYOR — Automated screening is not a guarantee of safety.`
  );
}

async function buildListResponse(mode) {
  const pairs = await fetchLiveSolanaPairs();
  if (!pairs.length) return 'Could not reach DexScreener right now. Try again in a moment.';

  let selected = pairs;
  let title = '🔥 TOP 5 LIVE SOLANA / PUMP.FUN MOVERS';

  if (mode === 'latest') {
    title = '🆕 LATEST 5 LIVE SOLANA / PUMP.FUN LAUNCHES';
    selected = [...pairs].sort((a, b) => (b.pairCreatedAt || 0) - (a.pairCreatedAt || 0)).slice(0, 5);
  } else if (mode === 'safe') {
    title = '🛡️ TOP 5 CLEAN LIQUIDITY & BUY-FLOW PICKS';
    selected = [...pairs]
      .filter((p) => {
        const liq = p.liquidity?.usd || 0;
        const buys = p.txns?.h1?.buys || 0;
        const sells = p.txns?.h1?.sells || 0;
        return liq >= 5000 && buys >= sells * 1.2;
      })
      .sort((a, b) => (b.liquidity?.usd || 0) - (a.liquidity?.usd || 0))
      .slice(0, 5);
    if (!selected.length) selected = pairs.slice(0, 5);
  } else {
    selected = [...pairs].sort((a, b) => (b.volume?.h1 || 0) - (a.volume?.h1 || 0)).slice(0, 5);
  }

  const lines = selected.map((p, i) => {
    const sym = p.baseToken?.symbol || 'N/A';
    const mcap = fmtUsd(p.marketCap || p.fdv || 0);
    const liq = fmtUsd(p.liquidity?.usd || 0);
    const buys = p.txns?.h1?.buys ?? 0;
    const sells = p.txns?.h1?.sells ?? 0;
    return `${i + 1}. $${sym} — MCap ${mcap} | Liq ${liq} | ${buys}B/${sells}S\n   CA: ${p.baseToken?.address}`;
  });

  return (
    `${title}\n\n${lines.join('\n\n')}\n\n` +
    `💡 Paste any CA above (or tap a button on any alert) for instant $5/$10 PnL, Deep Risk, or Callout!`
  );
}

async function tgCall(token, method, body) {
  await fetch(`https://api.telegram.org/bot${token}/${method}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(200).json({ ok: true, bot: 'AYOLYN 24/7 Interactive Telegram Bot v2' });
  }

  const botToken = process.env.TELEGRAM_BOT_TOKEN;
  if (!botToken) {
    return res.status(200).json({ ok: false, error: 'TELEGRAM_BOT_TOKEN not configured on Vercel' });
  }

  try {
    const update = req.body || {};

    // 1. Handle 1-Tap Inline Button Presses (callback_query)
    if (update.callback_query) {
      const cq = update.callback_query;
      const chatId = cq.message?.chat?.id;
      const data = String(cq.data || '');
      await tgCall(botToken, 'answerCallbackQuery', { callback_query_id: cq.id });
      if (!chatId) return res.status(200).json({ ok: true });

      if (data.startsWith('cmd:')) {
        const mode = data.slice(4);
        const text = await buildListResponse(mode);
        await tgCall(botToken, 'sendMessage', {
          chat_id: chatId,
          text,
          reply_markup: mainMenuKeyboard(),
          disable_web_page_preview: true,
        });
        return res.status(200).json({ ok: true });
      }

      const [action, mint] = data.split(':');
      if (!mint) return res.status(200).json({ ok: true });
      const pair = await fetchBestPair(mint);

      let outText = '';
      if (action === 'risk') {
        outText = await buildDeepRiskReport(mint, pair);
      } else if (!pair) {
        outText = `No live DexScreener pair found yet for ${mint}.\nCheck Pump.fun: https://pump.fun/coin/${mint}`;
      } else if (action === 'pnl5') {
        outText = computePnlBreakdown(pair, 5);
      } else if (action === 'pnl10') {
        outText = computePnlBreakdown(pair, 10);
      } else if (action === 'call') {
        outText = buildCallout(pair);
      } else {
        outText = buildLiveSnapshot(pair);
      }

      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: outText,
        reply_markup: coinKeyboard(mint),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    // 2. Handle Text Messages & Slash Commands
    const msg = update.message || update.edited_message;
    if (!msg || !msg.chat?.id || !msg.text) {
      return res.status(200).json({ ok: true });
    }

    const chatId = msg.chat.id;
    const text = String(msg.text).trim();
    const replyText = msg.reply_to_message?.text || '';
    const lower = text.toLowerCase();
    const mint = extractMint(text) || extractMint(replyText);
    const amountUsd = extractUsdAmount(text);

    if (lower === '/start' || lower === '/help' || lower === 'help') {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text:
          `🤖 AYOLYN 24/7 PUMP.FUN INTELLIGENCE BOT\n\n` +
          `Tap a button below, use the / menu, or:\n` +
          `• Swipe-reply to ANY alert: "buy $5", "write a callout", or "check risk"\n` +
          `• Paste ANY Solana CA for instant live price, RugCheck safety & $5/$10 PnL!\n\n` +
          `Paper-trading & research estimates only ($0 auto-trading).`,
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/latest') || (/\b(latest|newest|new coin)\b/.test(lower) && !mint)) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('latest'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/safe') || (/\b(safe|safest|low risk)\b/.test(lower) && !mint)) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('safe'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/trends') || (/\b(trend|trending|top coin|what'?s hot)\b/.test(lower) && !mint)) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('trends'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (mint) {
      const pair = await fetchBestPair(mint);
      let outText = '';
      if (lower.startsWith('/check') || /\b(risk|rug|safe|holder|audit|check)\b/.test(lower)) {
        outText = await buildDeepRiskReport(mint, pair);
      } else if (!pair) {
        outText = `I couldn't find live DexScreener liquidity yet for:\n${mint}\n\nCheck directly on Pump.fun: https://pump.fun/coin/${mint}`;
      } else if (lower.startsWith('/callout') || /\b(callout|post|tweet|thread|copy|write|shill|caption)\b/.test(lower)) {
        outText = buildCallout(pair);
      } else if (lower.startsWith('/pnl') || /\b(profit|loss|pnl|buy|\$|dollar|make)\b/.test(lower)) {
        outText = computePnlBreakdown(pair, amountUsd);
      } else {
        outText = buildLiveSnapshot(pair);
      }

      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: outText,
        reply_to_message_id: msg.message_id,
        reply_markup: coinKeyboard(mint),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    await tgCall(botToken, 'sendMessage', {
      chat_id: chatId,
      text:
        `Paste any Solana CA or swipe-reply to an alert above, or tap a quick action below:`,
      reply_to_message_id: msg.message_id,
      reply_markup: mainMenuKeyboard(),
      disable_web_page_preview: true,
    });
    return res.status(200).json({ ok: true });
  } catch (err) {
    return res.status(200).json({ ok: false, error: String(err) });
  }
}
