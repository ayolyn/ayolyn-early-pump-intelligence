/**
 * 24/7 Interactive Telegram AI Research Bot v4 (Vercel Serverless Function)
 * Endpoint: https://ayolyn-early-pump-intelligence.vercel.app/api/telegram-webhook
 *
 * Answers EXACTLY what you ask — short, direct, and grounded in live Solana data:
 * - Direct link / CA requests ("give me dsi pump link")
 * - Direct price / MCap / liquidity checks ("what's dsi mcap")
 * - Side-by-side coin comparisons ("compare dsi vs racct")
 * - Focused entry / safety verdicts ("should I buy dsi now?")
 * - Exact PnL & multiple math ("if I want to 3x my $2")
 * - Clean Pump.fun callouts ("write a callout for dsi")
 * - Full conversational AI reasoning via Gemini 2.5 Flash whenever GEMINI_API_KEY is set in Vercel
 * - 1-Tap Inline Buttons ($5 PnL, $10 PnL, Callout, Deep Risk, Refresh, Pump.fun, Solscan, Chart)
 * - Strictly research & simulated estimates only ($0 real auto-trading).
 */

const DEX_PROFILES_URL = 'https://api.dexscreener.com/token-profiles/latest/v1';
const DEX_TOKENS_URL = 'https://api.dexscreener.com/tokens/v1/solana';
const DEX_SEARCH_URL = 'https://api.dexscreener.com/latest/dex/search';
const RUGCHECK_SUMMARY_URL = 'https://api.rugcheck.xyz/v1/tokens';
const SOLANA_MINT_RE = /\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/g;

const STOP_WORDS = new Set([
  'give', 'me', 'the', 'a', 'an', 'of', 'for', 'to', 'on', 'in', 'is', 'my', 'your', 'it',
  'pump', 'pumpfun', 'fun', 'link', 'url', 'ca', 'contract', 'address', 'mint', 'chart',
  'solscan', 'dex', 'dexscreener', 'coin', 'token', 'please', 'pls', 'send', 'get', 'tell',
  'show', 'find', 'check', 'risk', 'buy', 'sell', 'enter', 'entry', 'callout', 'post', 'tweet',
  'thread', 'write', 'make', 'price', 'mcap', 'market', 'cap', 'liq', 'liquidity', 'what',
  'whats', 'how', 'much', 'if', 'want', 'looking', 'now', 'here', 'this', 'that', 'with',
  'and', 'or', 'vs', 'versus', 'compare', 'between', 'better', 'best', 'should', 'can', 'you',
  'will', 'be', 'dollars', 'dollar', 'usd', 'safe', 'rug', 'good', 'bad', 'worth', 'right',
  'about', 'profit', 'loss', 'pnl', 'net', 'dip', 'wait', 'today', 'latest', 'trending',
]);

function extractMint(text) {
  if (!text) return null;
  const matches = text.match(SOLANA_MINT_RE) || [];
  const pumpMatch = matches.find((m) => m.endsWith('pump'));
  if (pumpMatch) return pumpMatch;
  return matches.find((m) => m.length >= 36) || null;
}

function extractCandidateTickers(text) {
  if (!text) return [];
  const dollarMatches = Array.from(text.matchAll(/\$([A-Za-z][A-Za-z0-9]{1,12})\b/g)).map((m) => m[1]);
  if (dollarMatches.length > 0) return Array.from(new Set(dollarMatches));

  const words = text
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((w) => w.length >= 2 && w.length <= 14 && !/^\d+x?$/.test(w) && !STOP_WORDS.has(w));
  return Array.from(new Set(words)).slice(0, 2);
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

async function searchSolanaByQuery(query) {
  try {
    const res = await fetch(`${DEX_SEARCH_URL}?q=${encodeURIComponent(query)}`);
    if (!res.ok) return null;
    const data = await res.json();
    const pairs = (data?.pairs || []).filter((p) => p.chainId === 'solana');
    if (!pairs.length) return null;
    const exact = pairs.filter(
      (p) => (p.baseToken?.symbol || '').toLowerCase() === query.toLowerCase()
    );
    const pool = exact.length ? exact : pairs;
    return pool.reduce((best, cur) =>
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

async function enrichPair(p) {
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

  let quality = 50;
  if (liq >= 15000) quality += 18;
  else if (liq >= 7500) quality += 10;
  if (bsRatio >= 1.5) quality += 15;
  else if (bsRatio >= 1.1) quality += 7;
  else quality -= 10;
  if (mcap >= 15000 && mcap <= 250000) quality += 12;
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
    riskNames: risks.slice(0, 4).map((r) => `${r.name}${r.value ? ` (${r.value})` : ''}`),
    quality: Math.max(0, Math.min(100, Math.round(quality))),
    pumpUrl: `https://pump.fun/coin/${mint}`,
    solscanUrl: `https://solscan.io/token/${mint}`,
    pair: p,
  };
}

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
      const scoreA = Number(a.volume?.h1 || 0) / 1000 + Number(a.liquidity?.usd || 0) / 2000;
      const scoreB = Number(b.volume?.h1 || 0) / 1000 + Number(b.liquidity?.usd || 0) / 2000;
      return scoreB - scoreA;
    })
    .slice(0, 5);

  const enriched = await Promise.all(liquid.map(enrichPair));
  enriched.sort((a, b) => b.quality - a.quality);
  return enriched;
}

/**
 * Full Conversational AI Brain (Gemini 2.5 Flash) when GEMINI_API_KEY is configured in Vercel.
 * Answers EXACTLY what the user asked — concise, direct, grounded in live data.
 */
async function callGeminiBrain(userQuestion, replyContext, liveData) {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) return null;
  const model = process.env.GEMINI_MODEL || 'gemini-2.5-flash';
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent?key=${apiKey}`;

  const systemPrompt =
    'You are AYOLYN AI, a sharp, concise Solana & Pump.fun on-chain assistant inside Telegram.\n' +
    'CRITICAL RULES:\n' +
    '1. Answer EXACTLY what the user asked — nothing extra, no bloated templates. If they ask for a link, give the link. If they ask "should I buy?", give a direct Go/Caution/Avoid verdict with 3 short reasons. If they ask to compare 2 coins, compare those 2 directly. If they ask for a callout, write a punchy copy-paste callout.\n' +
    '2. Use ONLY numbers from LIVE_DATA. Never invent prices, MCap, or guarantee profits.\n' +
    '3. Keep replies crisp and mobile-friendly (under 15 lines unless a full breakdown is requested). End trade opinions with a brief "DYOR, NFA."';

  const prompt =
    `USER MESSAGE: ${userQuestion}\n` +
    (replyContext ? `MESSAGE USER REPLIED TO:\n${replyContext.slice(0, 600)}\n\n` : '\n') +
    `LIVE_DATA (DexScreener + RugCheck right now):\n${JSON.stringify(liveData, null, 2)}`;

  try {
    const resp = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        system_instruction: { parts: [{ text: systemPrompt }] },
        contents: [{ role: 'user', parts: [{ text: prompt }] }],
        generationConfig: { temperature: 0.45, maxOutputTokens: 750 },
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

function buildDirectLinks(pair) {
  const base = pair.baseToken || {};
  const mint = base.address || '';
  return (
    `🔗 $${base.symbol || 'TOKEN'} (${base.name || 'Unnamed'})\n` +
    `MCap: ${fmtUsd(Number(pair.marketCap || pair.fdv || 0))} | Liq: ${fmtUsd(Number(pair.liquidity?.usd || 0))}\n\n` +
    `🟣 Pump.fun:\nhttps://pump.fun/coin/${mint}\n\n` +
    `🔎 Solscan:\nhttps://solscan.io/token/${mint}\n\n` +
    `📈 Chart:\nhttps://dexscreener.com/solana/${mint}\n\n` +
    `CA:\n${mint}`
  );
}

function buildQuickPrice(pair) {
  const base = pair.baseToken || {};
  const priceUsd = Number(pair.priceUsd || 0);
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const c5m = pair.priceChange?.m5 ?? 'N/A';
  const c1h = pair.priceChange?.h1 ?? 'N/A';
  const buys = pair.txns?.h1?.buys ?? 0;
  const sells = pair.txns?.h1?.sells ?? 0;
  return (
    `💵 $${base.symbol || 'TOKEN'} Live Stats\n\n` +
    `• Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'}\n` +
    `• MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n` +
    `• 5m / 1h: ${c5m}% / ${c1h}%\n` +
    `• 1h Flow: ${buys} buys / ${sells} sells\n` +
    `🟣 https://pump.fun/coin/${base.address}`
  );
}

function buildEntryVerdict(e, amountUsd) {
  let verdict = '🟡 CAUTION — Wait for a clean dip or stronger buy flow.';
  if (e.dangers > 0 || e.liq < 4000) {
    verdict = '🔴 AVOID — RugCheck danger flags or thin liquidity.';
  } else if (e.c5m !== null && e.c5m > 35) {
    verdict = '🟡 EXTENDED (+35% in 5m) — Don\'t chase green candles; wait for a pullback.';
  } else if (e.bsRatio >= 1.4 && e.liq >= 10000 && e.dangers === 0) {
    verdict = '🟢 CONSTRUCTIVE SETUP — Healthy liquidity, clean RugCheck & positive buy flow.';
  }

  return (
    `🎯 ENTRY CHECK: $${e.symbol} (${e.name})\n\n` +
    `Verdict: ${verdict}\n\n` +
    `• Live MCap: ${fmtUsd(e.mcap)} | Liq: ${fmtUsd(e.liq)}\n` +
    `• 5m / 1h Change: ${e.c5m ?? 'N/A'}% / ${e.c1h ?? 'N/A'}%\n` +
    `• Buy/Sell Flow: ${e.buys}B / ${e.sells}S (${e.bsRatio}x)\n` +
    `• RugCheck: ${e.rugScore ?? 'N/A'}/100 | LP Locked: ${e.lpLockedPct !== null ? `${Math.round(e.lpLockedPct)}%` : 'N/A'}\n` +
    `• Flags: ${e.riskNames.length ? e.riskNames.join(', ') : 'None'}\n` +
    `• Sizing ($${amountUsd.toFixed(2)}): -20% SL ≈ -$${(amountUsd * 0.25).toFixed(2)} | +40% TP ≈ +$${(amountUsd * 0.33).toFixed(2)}\n\n` +
    `🟣 ${e.pumpUrl}\nDYOR, NFA.`
  );
}

function buildComparison(a, b) {
  const winner = a.quality >= b.quality ? a : b;
  return (
    `⚔️ COMPARISON: $${a.symbol} vs $${b.symbol}\n\n` +
    `1. $${a.symbol} (Score ${a.quality}/100)\n` +
    `• MCap: ${fmtUsd(a.mcap)} | Liq: ${fmtUsd(a.liq)}\n` +
    `• 1h Vol: ${fmtUsd(a.vol1h)} | Flow: ${a.bsRatio}x (${a.buys}B/${a.sells}S)\n` +
    `• 5m / 1h: ${a.c5m ?? 'N/A'}% / ${a.c1h ?? 'N/A'}%\n` +
    `• RugCheck: ${a.rugScore ?? 'N/A'}/100 (${a.dangers} danger)\n\n` +
    `2. $${b.symbol} (Score ${b.quality}/100)\n` +
    `• MCap: ${fmtUsd(b.mcap)} | Liq: ${fmtUsd(b.liq)}\n` +
    `• 1h Vol: ${fmtUsd(b.vol1h)} | Flow: ${b.bsRatio}x (${b.buys}B/${b.sells}S)\n` +
    `• 5m / 1h: ${b.c5m ?? 'N/A'}% / ${b.c1h ?? 'N/A'}%\n` +
    `• RugCheck: ${b.rugScore ?? 'N/A'}/100 (${b.dangers} danger)\n\n` +
    `🏆 Edge Right Now: $${winner.symbol} (stronger combined liquidity, flow & safety score).\n` +
    `🟣 ${winner.pumpUrl}\nDYOR, NFA.`
  );
}

function buildLiveSnapshot(pair) {
  const base = pair.baseToken || {};
  const mint = base.address || '';
  const priceUsd = Number(pair.priceUsd || 0);
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const vol1h = Number(pair.volume?.h1 ?? pair.volume?.m5 ?? 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);
  const ratio = sells > 0 ? (buys / sells).toFixed(2) : String(buys);

  return (
    `📡 LIVE SNAPSHOT: $${base.symbol || 'TOKEN'} (${base.name || 'Unnamed'})\n\n` +
    `• Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'}\n` +
    `• MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)} | 1h Vol: ${fmtUsd(vol1h)}\n` +
    `• 5m / 1h: ${pair.priceChange?.m5 ?? 'N/A'}% / ${pair.priceChange?.h1 ?? 'N/A'}%\n` +
    `• 1h Flow: ${buys}B / ${sells}S (${ratio}x)\n\n` +
    `CA: ${mint}\n🟣 https://pump.fun/coin/${mint}`
  );
}

function computePnlBreakdown(pair, amountUsd) {
  const base = pair.baseToken || {};
  const mint = base.address || '';
  const priceUsd = Number(pair.priceUsd || 0);
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);

  const impactRate = liq > 0 ? Math.min(0.2, 0.5 * (amountUsd / liq)) : 0.02;
  const entrySlipFee = 0.025 + impactRate;
  const exitSlipFee = 0.025 + impactRate;
  const netEntryUsd = amountUsd * (1 - entrySlipFee);

  const scenarios = [
    { label: 'Stop-Loss (-20%)', mult: 0.8 },
    { label: 'Quick TP (+40%)', mult: 1.4 },
    { label: '2x (+100%)', mult: 2.0 },
    { label: '3x (+200%)', mult: 3.0 },
    { label: '5x (+400%)', mult: 5.0 },
    { label: '10x (+900%)', mult: 10.0 },
  ];

  const lines = scenarios.map((s) => {
    const netOut = netEntryUsd * s.mult * (1 - exitSlipFee);
    const netPnl = netOut - amountUsd;
    const sign = netPnl >= 0 ? '+' : '';
    const targetMcap = mcap > 0 ? ` (MCap ${fmtUsd(mcap * s.mult)})` : '';
    return `• ${s.label}: ${sign}$${netPnl.toFixed(2)} → $${netOut.toFixed(2)}${targetMcap}`;
  });

  const riskNote =
    liq < 5000
      ? '⚠️ Thin liquidity — high slippage risk.'
      : sells > buys * 1.3
      ? '⚠️ More sells than buys right now.'
      : '✅ Active liquidity & buyer flow (still high-risk memecoin).';

  return (
    `💰 $${amountUsd.toFixed(2)} TRADE SIMULATION: $${base.symbol || 'TOKEN'}\n` +
    `Price: $${priceUsd ? priceUsd.toPrecision(4) : 'N/A'} | MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n` +
    `Est. Round-Trip Fees+Slippage: ~${((entrySlipFee + exitSlipFee) * 100).toFixed(1)}%\n\n` +
    `${lines.join('\n')}\n\n` +
    `${riskNote}\n🟣 https://pump.fun/coin/${mint}\nSimulated estimate only — DYOR, NFA.`
  );
}

function buildCallout(pair) {
  const base = pair.baseToken || {};
  const mint = base.address || '';
  const mcap = Number(pair.marketCap || pair.fdv || 0);
  const liq = Number(pair.liquidity?.usd || 0);
  const buys = Number(pair.txns?.h1?.buys ?? pair.txns?.m5?.buys ?? 0);
  const sells = Number(pair.txns?.h1?.sells ?? pair.txns?.m5?.sells ?? 0);
  const ratio = sells > 0 ? (buys / sells).toFixed(2) : String(buys);
  const volUsd = Number(pair.volume?.h1 ?? pair.volume?.m5 ?? 0);

  return (
    `🚨 PUMP.FUN CALLOUT: $${base.symbol || 'TOKEN'} (${base.name || 'Unnamed'})\n\n` +
    `• MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n` +
    `• 1h Volume: ${fmtUsd(volUsd)} | Flow: ${buys}B / ${sells}S (${ratio}x)\n\n` +
    `CA:\n${mint}\n\n` +
    `🟣 Pump.fun: https://pump.fun/coin/${mint}\n` +
    `🔎 Solscan: https://solscan.io/token/${mint}\n\n` +
    `Check top holders & size responsibly. DYOR, NFA.`
  );
}

async function buildDeepRiskReport(mint, pair) {
  const rug = await fetchRugCheck(mint);
  const sym = pair?.baseToken?.symbol || 'TOKEN';
  const liq = Number(pair?.liquidity?.usd || 0);
  const mcap = Number(pair?.marketCap || pair?.fdv || 0);

  if (!rug) {
    return `🔍 DEEP RISK: $${sym}\nMCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n• RugCheck unavailable right now — verify manually on Solscan.\n🔎 https://solscan.io/token/${mint}`;
  }

  const risks = Array.isArray(rug.risks) ? rug.risks : [];
  const dangers = risks.filter((r) => r.level === 'danger').length;
  const warns = risks.filter((r) => r.level === 'warn').length;
  const bullets = risks.length
    ? risks.slice(0, 4).map((r) => `  - [${String(r.level || 'info').toUpperCase()}] ${r.name}${r.value ? ` (${r.value})` : ''}`).join('\n')
    : '  - No on-chain RugCheck warnings.';
  const verdict =
    dangers > 0 || liq < 2500
      ? '🔴 HIGH RISK — Danger flags or thin liquidity.'
      : warns > 0 || liq < 7500
      ? '🟡 MODERATE RISK — Check top holders & chart first.'
      : '🟢 LOW RISK SIGNALS — Clean RugCheck & healthy liquidity.';

  return (
    `🔍 DEEP RISK: $${sym}\n` +
    `MCap: ${fmtUsd(mcap)} | Liq: ${fmtUsd(liq)}\n` +
    `RugCheck Score: ${rug.score_normalised ?? 'N/A'}/100 | LP Locked: ${rug.lpLockedPct !== undefined ? `${Number(rug.lpLockedPct).toFixed(1)}%` : 'N/A'}\n` +
    `Flags:\n${bullets}\n\n` +
    `Verdict: ${verdict}\nDYOR — Screening signal only.`
  );
}

async function buildListResponse(mode) {
  const pairs = await fetchLiveSolanaPairs();
  if (!pairs.length) return 'Could not reach DexScreener right now. Try again in a moment.';

  let selected = pairs.filter((p) => Number(p.liquidity?.usd || 0) >= 1500);
  if (!selected.length) selected = pairs;
  let title = '🔥 TOP 5 LIVE SOLANA / PUMP.FUN MOVERS';

  if (mode === 'latest') {
    title = '🆕 LATEST 5 LIVE LAUNCHES';
    selected = [...selected].sort((a, b) => (b.pairCreatedAt || 0) - (a.pairCreatedAt || 0)).slice(0, 5);
  } else if (mode === 'safe') {
    title = '🛡️ TOP 5 CLEAN LIQUIDITY & BUY-FLOW PICKS';
    selected = [...selected]
      .filter((p) => (p.liquidity?.usd || 0) >= 5000 && (p.txns?.h1?.buys || 0) >= (p.txns?.h1?.sells || 0) * 1.2)
      .sort((a, b) => (b.liquidity?.usd || 0) - (a.liquidity?.usd || 0))
      .slice(0, 5);
    if (!selected.length) selected = pairs.slice(0, 5);
  } else {
    selected = [...selected].sort((a, b) => (b.volume?.h1 || 0) - (a.volume?.h1 || 0)).slice(0, 5);
  }

  const lines = selected.map((p, i) => {
    const sym = p.baseToken?.symbol || 'N/A';
    const mint = p.baseToken?.address || '';
    return `${i + 1}. $${sym} — MCap ${fmtUsd(p.marketCap || p.fdv || 0)} | Liq ${fmtUsd(p.liquidity?.usd || 0)} | ${p.txns?.h1?.buys ?? 0}B/${p.txns?.h1?.sells ?? 0}S\n   🟣 https://pump.fun/coin/${mint}`;
  });

  return `${title}\n\n${lines.join('\n\n')}`;
}

async function answerOpenEndedResearch(userQuestion, replyText) {
  const amountUsd = extractUsdAmount(userQuestion);
  const targetMult = extractTargetMultiple(userQuestion);
  const candidates = await researchTopCandidates();

  if (!candidates.length) {
    return { text: 'No live Solana coins currently pass minimum liquidity ($3k+) and active buyer filters. Try again shortly.', topMint: null };
  }

  const compact = candidates.slice(0, 4).map(({ pair, ...rest }) => rest);
  const aiReply = await callGeminiBrain(userQuestion, replyText, { candidates: compact });
  if (aiReply) return { text: aiReply, topMint: candidates[0].mint };

  const mult = targetMult || 3;
  const estNetOut = amountUsd * 0.97 * mult * 0.97;
  const top3 = candidates.slice(0, 3);
  const blocks = top3.map(
    (c, i) =>
      `${i + 1}. $${c.symbol} (Score ${c.quality}/100)\n` +
      `• MCap: ${fmtUsd(c.mcap)} → ${mult}x Target: ${fmtUsd(c.mcap * mult)}\n` +
      `• Liq: ${fmtUsd(c.liq)} | Flow: ${c.bsRatio}x | RugCheck: ${c.rugScore ?? 'N/A'}/100\n` +
      `• 🟣 ${c.pumpUrl}`
  );

  return {
    text:
      `🧠 LIVE RESEARCH ($${amountUsd.toFixed(2)} → ${mult}x ≈ $${estNetOut.toFixed(2)} net)\n\n` +
      `${blocks.join('\n\n')}\n\n` +
      `No coin is guaranteed to ${mult}x. Tap a button below to inspect #1 ($${top3[0].symbol}). DYOR, NFA.`,
    topMint: top3[0].mint,
  };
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
    return res.status(200).json({ ok: true, bot: 'AYOLYN 24/7 AI Research Telegram Bot v4' });
  }

  const botToken = process.env.TELEGRAM_BOT_TOKEN;
  if (!botToken) {
    return res.status(200).json({ ok: false, error: 'TELEGRAM_BOT_TOKEN not configured on Vercel' });
  }

  try {
    const update = req.body || {};

    // 1. Inline Button Callbacks
    if (update.callback_query) {
      const cq = update.callback_query;
      const chatId = cq.message?.chat?.id;
      const data = String(cq.data || '');
      await tgCall(botToken, 'answerCallbackQuery', { callback_query_id: cq.id });
      if (!chatId) return res.status(200).json({ ok: true });

      await tgCall(botToken, 'sendChatAction', { chat_id: chatId, action: 'typing' });

      if (data.startsWith('cmd:')) {
        await tgCall(botToken, 'sendMessage', {
          chat_id: chatId,
          text: await buildListResponse(data.slice(4)),
          reply_markup: mainMenuKeyboard(),
          disable_web_page_preview: true,
        });
        return res.status(200).json({ ok: true });
      }

      const [action, mint] = data.split(':');
      if (!mint) return res.status(200).json({ ok: true });
      const pair = await fetchBestPair(mint);

      let outText = '';
      if (action === 'risk') outText = await buildDeepRiskReport(mint, pair);
      else if (!pair) outText = `No live pair found for ${mint}.\n🟣 https://pump.fun/coin/${mint}`;
      else if (action === 'pnl5') outText = computePnlBreakdown(pair, 5);
      else if (action === 'pnl10') outText = computePnlBreakdown(pair, 10);
      else if (action === 'call') outText = buildCallout(pair);
      else outText = buildLiveSnapshot(pair);

      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text: outText,
        reply_markup: coinKeyboard(mint),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    // 2. Natural Messages & Commands
    const msg = update.message || update.edited_message;
    if (!msg || !msg.chat?.id || !msg.text) return res.status(200).json({ ok: true });

    const chatId = msg.chat.id;
    const text = String(msg.text).trim();
    const replyText = msg.reply_to_message?.text || '';
    const lower = text.toLowerCase();

    await tgCall(botToken, 'sendChatAction', { chat_id: chatId, action: 'typing' });

    if (lower === '/start' || lower === '/help' || lower === 'help') {
      await tgCall(botToken, 'sendMessage', {
        chat_id: chatId,
        text:
          `🤖 AYOLYN AI BOT — Ask me directly:\n` +
          `• "Give me dsi pump link"\n` +
          `• "Should I buy dsi now?"\n` +
          `• "Compare dsi vs racct"\n` +
          `• "If I want to 3x my $2 which coin?"\n` +
          `• Swipe-reply to any alert: "buy $5" or "callout"`,
        reply_markup: mainMenuKeyboard(),
        disable_web_page_preview: true,
      });
      return res.status(200).json({ ok: true });
    }

    if (lower.startsWith('/latest')) {
      await tgCall(botToken, 'sendMessage', { chat_id: chatId, text: await buildListResponse('latest'), reply_markup: mainMenuKeyboard(), disable_web_page_preview: true });
      return res.status(200).json({ ok: true });
    }
    if (lower.startsWith('/safe')) {
      await tgCall(botToken, 'sendMessage', { chat_id: chatId, text: await buildListResponse('safe'), reply_markup: mainMenuKeyboard(), disable_web_page_preview: true });
      return res.status(200).json({ ok: true });
    }
    if (lower.startsWith('/trends')) {
      await tgCall(botToken, 'sendMessage', { chat_id: chatId, text: await buildListResponse('trends'), reply_markup: mainMenuKeyboard(), disable_web_page_preview: true });
      return res.status(200).json({ ok: true });
    }

    const amountUsd = extractUsdAmount(text);
    const tickers = extractCandidateTickers(text);

    // Side-by-side comparison ("compare dsi vs racct")
    if (/\b(vs|versus|compare)\b/.test(lower) && tickers.length >= 2) {
      const [p1, p2] = await Promise.all([searchSolanaByQuery(tickers[0]), searchSolanaByQuery(tickers[1])]);
      if (p1 && p2) {
        const [e1, e2] = await Promise.all([enrichPair(p1), enrichPair(p2)]);
        const aiText = await callGeminiBrain(text, replyText, { compare: [e1, e2].map(({ pair, ...r }) => r) });
        const out = aiText || buildComparison(e1, e2);
        const topMint = e1.quality >= e2.quality ? e1.mint : e2.mint;
        await tgCall(botToken, 'sendMessage', { chat_id: chatId, text: out, reply_to_message_id: msg.message_id, reply_markup: coinKeyboard(topMint), disable_web_page_preview: true });
        return res.status(200).json({ ok: true });
      }
    }

    // Resolve single target coin (from CA, reply, or ticker/name)
    let mint = extractMint(text) || extractMint(replyText);
    let resolvedPair = null;
    if (!mint && tickers.length === 1) {
      resolvedPair = await searchSolanaByQuery(tickers[0]);
      if (resolvedPair?.baseToken?.address) mint = resolvedPair.baseToken.address;
    }

    if (mint) {
      const pair = resolvedPair || (await fetchBestPair(mint));
      if (!pair) {
        await tgCall(botToken, 'sendMessage', { chat_id: chatId, text: `No live DexScreener pair yet for ${mint}.\n🟣 https://pump.fun/coin/${mint}`, reply_to_message_id: msg.message_id, disable_web_page_preview: true });
        return res.status(200).json({ ok: true });
      }

      // Fast direct answers for explicit simple intents
      let outText = '';
      if (/\b(link|url|ca|contract|address)\b/.test(lower) && !/\b(pnl|profit|loss|callout|risk|should|buy)\b/.test(lower)) {
        outText = buildDirectLinks(pair);
      } else if (/\b(price|mcap|market cap|liq|liquidity)\b/.test(lower) && !/\b(pnl|profit|loss|callout|risk|should|buy)\b/.test(lower)) {
        outText = buildQuickPrice(pair);
      } else if (lower.startsWith('/callout') || /\b(callout|call out|post|tweet|thread|caption|shill)\b/.test(lower)) {
        const enriched = await enrichPair(pair);
        const aiText = await callGeminiBrain(text, replyText, { token: (({ pair: _p, ...r }) => r)(enriched) });
        outText = aiText || buildCallout(pair);
      } else if (lower.startsWith('/check') || /\b(risk|rug|audit)\b/.test(lower)) {
        outText = await buildDeepRiskReport(mint, pair);
      } else if (/\b(should i|worth|enter|entry|dip|wait|safe to buy|good buy)\b/.test(lower)) {
        const enriched = await enrichPair(pair);
        const aiText = await callGeminiBrain(text, replyText, { token: (({ pair: _p, ...r }) => r)(enriched) });
        outText = aiText || buildEntryVerdict(enriched, amountUsd);
      } else if (lower.startsWith('/pnl') || /\b(profit|loss|pnl|buy|\$|dollar|make|2x|3x|5x|10x)\b/.test(lower)) {
        outText = computePnlBreakdown(pair, amountUsd);
      } else {
        const enriched = await enrichPair(pair);
        const aiText = await callGeminiBrain(text, replyText, { token: (({ pair: _p, ...r }) => r)(enriched) });
        outText = aiText || buildLiveSnapshot(pair);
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

    // Open-ended research question
    const research = await answerOpenEndedResearch(text, replyText);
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
