/**
 * 24/7 Interactive Telegram Bot Webhook (Vercel Serverless Function)
 * Endpoint: https://ayolyn-early-pump-intelligence.vercel.app/api/telegram-webhook
 *
 * Lets you chat directly with @Ayolyn_pumpbot on your phone 24/7 (no PC needed):
 * - Reply to any alert (or paste any Solana CA) and ask:
 *   "if I buy $5 here what's my net profit or loss?"
 * - Ask: "write a callout" / "make an X post"
 * - Ask: "what's trending" / "latest coins"
 * - Strictly research & simulated PnL only ($0 real auto-trading).
 */

const DEX_PROFILES_URL = 'https://api.dexscreener.com/token-profiles/latest/v1';
const DEX_TOKENS_URL = 'https://api.dexscreener.com/tokens/v1/solana';
const SOLANA_MINT_RE = /\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/g;

function extractMint(text) {
  if (!text) return null;
  const matches = text.match(SOLANA_MINT_RE) || [];
  // Prefer mints ending in 'pump' or standard 43-44 char Solana pubkeys
  const pumpMatch = matches.find((m) => m.endsWith('pump'));
  if (pumpMatch) return pumpMatch;
  return matches.find((m) => m.length >= 36) || null;
}

function extractUsdAmount(text) {
  if (!text) return 5;
  const m =
    text.match(/\$\s*(\d+(?:\.\d+)?)/i) ||
    text.match(/\b(\d+(?:\.\d+)?)\s*(?:usd|dollars?|bucks?)\b/i) ||
    text.match(/\bbuy\s+(\d+(?:\.\d+)?)\b/i);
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

async function fetchBestPair(mint) {
  const res = await fetch(`${DEX_TOKENS_URL}/${mint}`);
  if (!res.ok) return null;
  const pairs = await res.json();
  if (!Array.isArray(pairs) || pairs.length === 0) return null;
  return pairs.reduce((best, cur) =>
    (cur?.liquidity?.usd || 0) > (best?.liquidity?.usd || 0) ? cur : best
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

  // Realistic Pump.fun round-trip cost: 1% buy fee + 1% sell fee + 1.5% buy slip + 1.5% sell slip + liquidity impact
  const impactRate = liq > 0 ? Math.min(0.2, 0.5 * (amountUsd / liq)) : 0.02;
  const entrySlipFee = 0.01 + 0.015 + impactRate; // ~2.5% + impact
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
    const grossOut = netEntryUsd * s.mult;
    const netOut = grossOut * (1 - exitSlipFee);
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
    `📊 LIVE TRADE SIMULATION: $${symbol} (${name})\n\n` +
    `If you place a $${amountUsd.toFixed(2)} buy right now:\n` +
    `• Live Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'}\n` +
    `• Live MCap: ${fmtUsd(mcap)} | Liquidity: ${fmtUsd(liq)}\n` +
    `• 5m / 1h Change: ${change5m ?? 'N/A'}% / ${change1h ?? 'N/A'}%\n` +
    `• 1h Buys / Sells: ${buys} / ${sells}\n` +
    `• Est. Round-Trip Fees + Slippage: ~${((entrySlipFee + exitSlipFee) * 100).toFixed(1)}%\n\n` +
    `💰 Estimated Net Profit / Loss:\n` +
    `${lines.join('\n')}\n\n` +
    `${riskNote}\n\n` +
    `🟣 Pump.fun: https://pump.fun/coin/${mint}\n` +
    `🔎 Solscan: https://solscan.io/token/${mint}\n\n` +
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

async function fetchTrendsText() {
  const profRes = await fetch(DEX_PROFILES_URL);
  if (!profRes.ok) return 'Could not reach DexScreener right now. Try again in a moment.';
  const profiles = await profRes.json();
  const solMints = Array.from(
    new Set(
      profiles
        .filter((p) => p.chainId === 'solana' && p.tokenAddress)
        .map((p) => p.tokenAddress)
    )
  ).slice(0, 20);
  if (!solMints.length) return 'No live Solana coins returned right now.';

  const pairsRes = await fetch(`${DEX_TOKENS_URL}/${solMints.join(',')}`);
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
  const top5 = Array.from(bestByMint.values())
    .sort((a, b) => (b.volume?.h1 || 0) - (a.volume?.h1 || 0))
    .slice(0, 5);

  const lines = top5.map((p, i) => {
    const sym = p.baseToken?.symbol || 'N/A';
    const mcap = fmtUsd(p.marketCap || p.fdv || 0);
    const liq = fmtUsd(p.liquidity?.usd || 0);
    const buys = p.txns?.h1?.buys ?? 0;
    return `${i + 1}. $${sym} — MCap ${mcap} | Liq ${liq} | ${buys} buys\n   CA: ${p.baseToken?.address}`;
  });

  return (
    `🔥 TOP 5 LIVE SOLANA / PUMP.FUN MOVERS RIGHT NOW\n\n` +
    `${lines.join('\n\n')}\n\n` +
    `💡 Reply with any CA + "$5" (e.g. "buy $5 <CA>") for an instant net Profit/Loss breakdown, or say "callout <CA>" for a ready-to-post callout!`
  );
}

async function sendTelegramReply(token, chatId, text, replyToMessageId) {
  await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      chat_id: chatId,
      text,
      reply_to_message_id: replyToMessageId,
      disable_web_page_preview: true,
    }),
  });
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(200).json({ ok: true, bot: 'AYOLYN 24/7 Interactive Telegram Bot' });
  }

  const botToken = process.env.TELEGRAM_BOT_TOKEN;
  if (!botToken) {
    return res.status(200).json({ ok: false, error: 'TELEGRAM_BOT_TOKEN not configured on Vercel' });
  }

  try {
    const update = req.body || {};
    const msg = update.message || update.edited_message;
    if (!msg || !msg.chat?.id || !msg.text) {
      return res.status(200).json({ ok: true });
    }

    const chatId = msg.chat.id;
    const text = String(msg.text).trim();
    const replyText = msg.reply_to_message?.text || '';
    const lower = text.toLowerCase();

    // Extract mint from user message OR the alert message they replied to!
    const mint = extractMint(text) || extractMint(replyText);
    const amountUsd = extractUsdAmount(text);

    let responseText = '';

    if (lower === '/start' || lower === '/help' || lower === 'help') {
      responseText =
        `🤖 AYOLYN INTERACTIVE PUMP.FUN BOT\n\n` +
        `You can chat with me 24/7 right here:\n` +
        `• Reply to ANY alert and type: "if I buy $5 here what's my profit?"\n` +
        `• Paste ANY Solana CA + amount: "buy $10 <CA>"\n` +
        `• Reply to ANY alert and type: "write a callout"\n` +
        `• Type: "what's trending" or "/trends"\n\n` +
        `Paper-trading & research estimates only ($0 auto-trading).`;
    } else if (/\b(trend|trending|latest|top coin|what'?s hot|\/trends)\b/.test(lower) && !mint) {
      responseText = await fetchTrendsText();
    } else if (mint) {
      const pair = await fetchBestPair(mint);
      if (!pair) {
        responseText = `I couldn't find live liquidity/price data on DexScreener for:\n${mint}\n\nCheck it directly on Pump.fun: https://pump.fun/coin/${mint}`;
      } else if (/\b(callout|post|tweet|thread|copy|write|shill|caption)\b/.test(lower)) {
        responseText = buildCallout(pair);
      } else {
        responseText = computePnlBreakdown(pair, amountUsd);
      }
    } else {
      responseText =
        `Tip: Reply directly to any coin alert above (or paste a Solana CA) and ask:\n` +
        `• "If I buy $5 here, what's the profit or loss?"\n` +
        `• "Write a callout"\n\n` +
        `Or type "what's trending" to see the top 5 live Solana movers right now!`;
    }

    await sendTelegramReply(botToken, chatId, responseText, msg.message_id);
    return res.status(200).json({ ok: true });
  } catch (err) {
    return res.status(200).json({ ok: false, error: String(err) });
  }
}
