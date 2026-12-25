/**
 * 24/7 Interactive Telegram Research & Intelligence Bot (Vercel Serverless Function)
 * Endpoint: https://ayolyn-early-pump-intelligence.vercel.app/api/telegram-webhook
 *
 * Capabilities:
 * - Native Telegram "typing..." indicator while researching live on-chain & market data
 * - Answers ANY natural question (e.g. "If I'm looking to 3x my $2 which coin will that be now?")
 *   by fetching live Solana/Pump.fun pairs + running parallel RugCheck on-chain risk scans
 * - Optional Gemini 2.5 Flash LLM reasoning when GEMINI_API_KEY is set in Vercel Env Vars
 * - 1-Tap Inline Buttons on every alert & reply ($5 PnL, $10 PnL, Callout, Deep Risk, Refresh)
 * - Strictly research & simulated estimates only ($0 real auto-trading; never guarantees returns).
 */

const DEX_PROFILES_URL = 'https://api.dexscreener.com/token-profiles/latest/v1';
const DEX_TOKENS_URL = 'https://api.dexscreener.com/tokens/v1/solana';
const DEX_SEARCH_URL = 'https://api.dexscreener.com/latest/dex/search';
const RUGCHECK_SUMMARY_URL = 'https://api.rugcheck.xyz/v1/tokens';
const SOLANA_MINT_RE = /\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/g;

function extractMint(text) {
  if (!text) return null;
  const matches = text.match(SOLANA_MINT_RE) || [];
  const pumpMatch = matches.find((m) => m.endsWith('pump'));
  if (pumpMatch) return pumpMatch;
  return matches.find((m) => m.length >= 36) || null;
}

function extractTicker(text) {
  if (!text) return null;
  const dollar = text.match(/\$([A-Za-z][A-Za-z0-9]{1,12})\b/);
  if (dollar) return dollar[1];

  // Also detect plain coin names/tickers when user asks for link/ca/chart/check (e.g. "Give me dsi pump link")
  const asksLookup = /\b(link|url|ca|contract|address|mint|chart|pump|solscan|check|buy|callout|price)\b/i.test(text);
  if (!asksLookup) return null;

  const stop = new Set([
    'give', 'me', 'the', 'a', 'an', 'of', 'for', 'to', 'on', 'in', 'is', 'my', 'your',
    'pump', 'pumpfun', 'fun', 'link', 'url', 'ca', 'contract', 'address', 'mint', 'chart',
    'solscan', 'dex', 'dexscreener', 'coin', 'token', 'please', 'pls', 'send', 'get',
    'show', 'find', 'check', 'risk', 'buy', 'sell', 'callout', 'post', 'price', 'what',
    'whats', 'how', 'much', 'if', 'want', 'looking', 'now', 'here', 'this', 'that', 'with',
    'and', 'or', 'can', 'you', 'will', 'be', 'dollars', 'dollar', 'usd',
  ]);
  const tokens = text
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((w) => w.length >= 2 && w.length <= 15 && !/^\d+x?$/.test(w) && !stop.has(w));

  return tokens.length === 1 || (tokens.length === 2 && /\blink|ca|address|mint|url\b/i.test(text))
    ? tokens.join(' ')
    : null;
}

function extractUsdAmount(text) {
  if (!text) return 5;
  const m =
    text.match(/\$\s*(\d+(?:\.\d+)?)/i) ||
    text.match(/\b(\d+(?:\.\d+)?)\s*(?:usd|dollars?|bucks?)\b/i) ||
    text.match(/\b(?:buy|pnl|invest|put)\s+(\d+(?:\.\d+)?)\b/i);
  if (m) {
    const v = Number(m[1]);
    if (v > 0 && v <= 100000) return v;
  }
  return 5;
}

function extractTargetMultiple(text) {
  if (!text) return null;
  const m = text.match(/\b(\d+(?:\.\d+)?)\s*x\b/i);
  if (m) {
    const v = Number(m[1]);
    if (v >= 1.1 && v <= 1000) return v;
  }
  return null;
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

async function searchSolanaByTicker(ticker) {
  try {
    const res = await fetch(`${DEX_SEARCH_URL}?q=${encodeURIComponent(ticker)}`);
    if (!res.ok) return null;
    const data = await res.json();
    const pairs = (data?.pairs || []).filter((p) => p.chainId === 'solana');
    if (!pairs.length) return null;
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
  ).slice(0, 28);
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

/**
 * Conducts real live multi-coin research:
 * 1. Pulls live Solana pairs from DexScreener
 * 2. Filters out $0 / dead liquidity pools
 * 3. Runs parallel RugCheck on-chain safety scans on the top 5 active candidates
 */
async function researchTopCandidates() {
  const pairs = await fetchLiveSolanaPairs();
  const liquid = pairs
    .filter((p) => {
      const liq = Number(p.liquidity?.usd || 0);
      const mcap = Number(p.marketCap || p.fdv || 0);
      const buys = Number(p.txns?.h1?.buys ?? p.txns?.m5?.buys ?? 0);
      return liq >= 3000 && mcap >= 5000 && buys >= 10;
    })
    .sort((a, b) => {
      const scoreA = (Number(a.volume?.h1 || 0) / 1000) + (Number(a.liquidity?.usd || 0) / 2000);
      const scoreB = (Number(b.volume?.h1 || 0) / 1000) + (Number(b.liquidity?.usd || 0) / 2000);
      return scoreB - scoreA;
    })
    .slice(0, 5);

  const enriched = await Promise.all(
    liquid.map(async (p) => {
      const mint = p.baseToken?.address || '';
      const rug = mint ? await fetchRugCheck(mint) : null;
      const risks = Array.isArray(rug?.risks) ? rug.risks : [];
      const dangers = risks.filter((r) => r.level === 'danger').length;
      const warns = risks.filter((r) => r.level === 'warn').length;
      const buys = Number(p.txns?.h1?.buys ?? p.txns?.m5?.buys ?? 0);
      const sells = Number(p.txns?.h1?.sells ?? p.txns?.m5?.sells ?? 0);
      const bsRatio = sells > 0 ? buys / sells : buys;
      const liq = Number(p.liquidity?.usd || 0);
      const mcap = Number(p.marketCap || p.fdv || 0);
      const vol1h = Number(p.volume?.h1 ?? p.volume?.m5 ?? 0);
      const c5m = p.priceChange?.m5 ?? null;
      const c1h = p.priceChange?.h1 ?? null;

      // Composite research quality score (higher = stronger setup, lower rug danger)
      let quality = 50;
      if (liq >= 15000) quality += 18;
      else if (liq >= 7500) quality += 10;
      if (bsRatio >= 1.5) quality += 15;
      else if (bsRatio >= 1.1) quality += 7;
      else quality -= 10;
      if (mcap >= 15000 && mcap <= 250000) quality += 12; // Realistic early upside room
      if (dangers > 0) quality -= 35;
      else if (warns === 0 && rug) quality += 10;

      return {
        mint,
        symbol: p.baseToken?.symbol || 'N/A',
        name: p.baseToken?.name || 'Unnamed',
        priceUsd: Number(p.priceUsd || 0),
        mcap,
        liq,
        vol1h,
        buys,
        sells,
        bsRatio: Number(bsRatio.toFixed(2)),
        c5m,
        c1h,
        rugScore: rug?.score_normalised ?? null,
        lpLockedPct: rug?.lpLockedPct ?? null,
        dangers,
        warns,
        riskNames: risks.slice(0, 3).map((r) => r.name),
        quality: Math.max(0, Math.min(100, Math.round(quality))),
        pair: p,
      };
    })
  );

  enriched.sort((a, b) => b.quality - a.quality);
  return enriched;
}

async function callGeminiResearcher(userQuestion, candidates, amountUsd, targetMult) {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) return null;
  const model = process.env.GEMINI_MODEL || 'gemini-2.5-flash';
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`;

  const systemPrompt =
    'You are AYOLYN AI, a sharp, disciplined Solana & Pump.fun on-chain researcher inside Telegram.\n' +
    'RULES:\n' +
    '1. Base every number STRICTLY on LIVE_RESEARCH_DATA provided below. Never invent prices or promise guaranteed returns.\n' +
    '2. Be honest about risk: no memecoin is guaranteed to 2x/3x/10x. Show the exact target Market Cap needed for their requested multiple and compare the top 2-3 cleanest candidates with their pros, cons, RugCheck flags, and liquidity.\n' +
    '3. Keep the reply crisp, well-spaced, mobile-friendly for Telegram, and end with DYOR / NFA.';

  const compact = candidates.slice(0, 4).map(({ pair, ...rest }) => rest);
  const prompt =
    `USER QUESTION: ${userQuestion}\n` +
    `DETECTED AMOUNT: $${amountUsd} | DETECTED TARGET MULTIPLE: ${targetMult ? `${targetMult}x` : 'none'}\n\n` +
    `LIVE_RESEARCH_DATA (DexScreener + RugCheck live now):\n${JSON.stringify(compact, null, 2)}`;

  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        system_instruction: { parts: [{ text: systemPrompt }] },
        contents: [{ role: 'user', parts: [{ text: prompt }] }],
        generationConfig: { temperature: 0.5, maxOutputTokens: 850 },
      }),
    });
    if (!resp.ok) return null;
    const body = await resp.json();
    const parts = body?.candidates?.[0]?.content?.parts || [];
    const text = parts.map((p) => p.text || '').join('').trim();
    return text || null;
  } catch {
    return null;
  }
}

async function answerOpenEndedResearch(userQuestion) {
  const amountUsd = extractUsdAmount(userQuestion);
  const targetMult = extractTargetMultiple(userQuestion);
  const candidates = await researchTopCandidates();

  if (!candidates.length) {
    return {
      text: 'I scanned the live Solana feed just now, but no coins currently pass minimum liquidity ($3k+) and active buyer filters. Try again in a few minutes.',
      topMint: null,
    };
  }

  // Try Gemini LLM reasoning first if GEMINI_API_KEY is configured in Vercel
  const aiReply = await callGeminiResearcher(userQuestion, candidates, amountUsd, targetMult);
  if (aiReply) {
    return { text: aiReply, topMint: candidates[0].mint };
  }

  // Built-in Deep Quantitative Research Memo (works 100% free with zero LLM key)
  const mult = targetMult || 3;
  const estNetOut = amountUsd * 0.97 * mult * 0.97;
  const estNetProfit = estNetOut - amountUsd;

  const top3 = candidates.slice(0, 3);
  const blocks = top3.map((c, idx) => {
    const targetMcap = fmtUsd(c.mcap * mult);
    const safety =
      c.dangers > 0
        ? `🔴 Danger flags (${c.riskNames.join(', ')})`
        : c.warns > 0
        ? `🟡 Moderate (${c.riskNames.join(', ')})`
        : `🟢 Clean RugCheck (${c.rugScore ?? 'N/A'}/100, LP locked ${c.lpLockedPct !== null ? `${Math.round(c.lpLockedPct)}%` : 'N/A'})`;

    const upsideNote =
      c.mcap <= 120000
        ? `Early cap (${fmtUsd(c.mcap)}) — a ${mult}x needs ${targetMcap}, achievable if volume holds.`
        : `Mid cap (${fmtUsd(c.mcap)}) — a ${mult}x requires ${targetMcap} (needs strong sustained inflows).`;

    return (
      `${idx + 1}. $${c.symbol} (${c.name}) — Research Score: ${c.quality}/100\n` +
      `• Live MCap: ${fmtUsd(c.mcap)} → ${mult}x Target: ${targetMcap}\n` +
      `• Liquidity: ${fmtUsd(c.liq)} | 1h Vol: ${fmtUsd(c.vol1h)}\n` +
      `• Flow: ${c.buys} buys / ${c.sells} sells (${c.bsRatio}x) | 5m: ${c.c5m ?? 'N/A'}% | 1h: ${c.c1h ?? 'N/A'}%\n` +
      `• Safety: ${safety}\n` +
      `• Takeaway: ${upsideNote}\n` +
      `• CA: ${c.mint}\n` +
      `• Pump.fun: https://pump.fun/coin/${c.mint}`
    );
  });

  const text =
    `🧠 AYOLYN LIVE RESEARCH BRIEF\n` +
    `Question: "${userQuestion.slice(0, 120)}"\n\n` +
    `📐 Target Math ($${amountUsd.toFixed(2)} → ${mult}x):\n` +
    `After ~6% est. round-trip Pump.fun fees/slippage, a ${mult}x turns $${amountUsd.toFixed(2)} into ~$${estNetOut.toFixed(2)} (+$${estNetProfit.toFixed(2)} net). No coin is guaranteed to ${mult}x—look for real liquidity, strong buy/sell flow, and clean RugCheck.\n\n` +
    `🔎 Top ${top3.length} Live Researched Candidates Right Now:\n\n` +
    `${blocks.join('\n\n')}\n\n` +
    `Tap a button below to inspect #1 ($${top3[0].symbol}) live, run Deep Risk, or draft a Callout.\n` +
    `DYOR — High-risk memecoin research, not financial advice.`;

  return { text, topMint: top3[0].mint };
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
    { label: '3x Move (+200%)', mult: 3.0 },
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

  let selected = pairs.filter((p) => Number(p.liquidity?.usd || 0) >= 1500);
  if (!selected.length) selected = pairs;
  let title = '🔥 TOP 5 LIVE SOLANA / PUMP.FUN MOVERS';

  if (mode === 'latest') {
    title = '🆕 LATEST 5 LIVE SOLANA / PUMP.FUN LAUNCHES';
    selected = [...selected].sort((a, b) => (b.pairCreatedAt || 0) - (a.pairCreatedAt || 0)).slice(0, 5);
  } else if (mode === 'safe') {
    title = '🛡️ TOP 5 CLEAN LIQUIDITY & BUY-FLOW PICKS';
    selected = [...selected]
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
    selected = [...selected].sort((a, b) => (b.volume?.h1 || 0) - (a.volume?.h1 || 0)).slice(0, 5);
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
    `💡 Ask me anything (e.g. "If I want to 3x my $2 which coin looks best?") or paste any CA for instant PnL & RugCheck!`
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
    return res.status(200).json({ ok: true, bot: 'AYOLYN 24/7 AI Research Telegram Bot v3' });
  }

  const botToken = process.env.TELEGRAM_BOT_TOKEN;
  if (!botToken) {
    return res.status(200).json({ ok: false, error: 'TELEGRAM_BOT_TOKEN not configured on Vercel' });
  }

  try {
    const update = req.body || {};

    // 1. Handle 1-Tap Inline Button Presses
    if (update.callback_query) {
      const cq = update.callback_query;
      const chatId = cq.message?.chat?.id;
      const data = String(cq.data || '');
      await tgCall(botToken, 'answerCallbackQuery', { callback_query_id: cq.id });
      if (!chatId) return res.status(200).json({ ok: true });

      await tgCall(botToken, 'sendChatAction', { chat_id: chatId, action: 'typing' });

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

    // Immediately show native Telegram "typing..." while we research live data!
    await tgCall(botToken, 'sendChatAction', { chat_id: chatId, action: 'typing' });

    let mint = extractMint(text) || extractMint(replyText);
    const ticker = !mint ? extractTicker(text) : null;
    const amountUsd = extractUsdAmount(text);

    if (lower === '/start' || lower === '/help' || lower === 'help') {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text:
          `🤖 AYOLYN 24/7 AI RESEARCH BOT\n\n` +
          `Ask me anything naturally—I pull live Solana / Pump.fun data + RugCheck safety scans before answering:\n` +
          `• "If I want to 3x my $2 which coin looks best now?"\n` +
          `• Swipe-reply to ANY alert: "buy $5", "write a callout", or "check risk"\n` +
          `• Paste ANY Solana CA or $TICKER for instant live analysis\n\n` +
          `Paper-trading & research only ($0 auto-trading).`,
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/latest')) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('latest'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/safe')) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('safe'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/trends')) {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: await buildListResponse('trends'),
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    // If user mentioned a $TICKER directly (e.g. "check $ULTRON"), resolve its live Solana pair
    let resolvedPair = null;
    if (!mint && ticker) {
      resolvedPair = await searchSolanaByTicker(ticker);
      if (resolvedPair?.baseToken?.address) {
        mint = resolvedPair.baseToken.address;
      }
    }

    // Specific coin analysis (by CA, swipe-reply, or $TICKER / plain coin name)
    if (mint) {
      const pair = resolvedPair || (await fetchBestPair(mint));
      let outText = '';
      if (/\b(link|url|ca|contract|address)\b/.test(lower) && !/\b(pnl|profit|loss|callout|risk|rug)\b/.test(lower)) {
        const sym = pair?.baseToken?.symbol || 'TOKEN';
        const name = pair?.baseToken?.name || 'Unnamed';
        const mcap = fmtUsd(Number(pair?.marketCap || pair?.fdv || 0));
        const liq = fmtUsd(Number(pair?.liquidity?.usd || 0));
        outText =
          `🔗 DIRECT LINKS: $${sym} (${name})\n\n` +
          `• Live MCap: ${mcap} | Liquidity: ${liq}\n\n` +
          `🟣 Pump.fun:\nhttps://pump.fun/coin/${mint}\n\n` +
          `🔎 Solscan:\nhttps://solscan.io/token/${mint}\n\n` +
          `📈 DexScreener:\nhttps://dexscreener.com/solana/${mint}\n\n` +
          `CA:\n${mint}`;
      } else if (lower.startsWith('/check') || /\b(risk|rug|safe|holder|audit|check)\b/.test(lower)) {
        outText = await buildDeepRiskReport(mint, pair);
      } else if (!pair) {
        outText = `No live DexScreener liquidity found yet for:\n${mint}\n\nCheck Pump.fun: https://pump.fun/coin/${mint}`;
      } else if (lower.startsWith('/callout') || /\b(callout|post|tweet|thread|copy|write|shill|caption)\b/.test(lower)) {
        outText = buildCallout(pair);
      } else if (lower.startsWith('/pnl') || /\b(profit|loss|pnl|buy|\$|dollar|make|2x|3x|5x|10x)\b/.test(lower)) {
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

    // Open-ended natural research question (e.g. "If I'm looking to 3x my $2 which coin will that be now")
    const research = await answerOpenEndedResearch(text);
    await tgCall(botToken, 'sendMessage', {
      chat_id: chatId,
      text: research.text,
      reply_to_message_id: msg.message_id,
      reply_markup: research.topMint ? coinKeyboard(research.topMint) : mainMenuKeyboard(),
      disable_web_page_preview: true,
    });
    return res.status(200).json({ ok: true });
  } catch (err) {
    return res.status(200).json({ ok: false, error: String(err) });
  }
}
