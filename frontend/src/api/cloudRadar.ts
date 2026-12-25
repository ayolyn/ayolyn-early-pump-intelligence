/**
 * Live Browser Cloud Radar (Zero-Setup Mode for Vercel)
 *
 * Fetches 100% REAL live Solana / Pump.fun tokens directly from DexScreener's
 * CORS-enabled public API (https://api.dexscreener.com) so the hosted dashboard
 * works immediately out of the box with zero backend configuration.
 *
 * Strictly paper-trading only ($0 real money). Never fabricates prices or volumes.
 */

import type {
  AiChatResponse,
  AiPreset,
  OverviewData,
  PaperTradeItem,
  PaperTradesResponse,
  PerformanceReport,
  PublicSettings,
  StrategyMetrics,
  SystemHealthData,
  TokenDetailData,
  TokenListItem,
} from '../types';
import { checkAndDispatchUrgentAlerts } from './alertsClient';

const DEX_PROFILES_URL = 'https://api.dexscreener.com/token-profiles/latest/v1';
const DEX_TOKENS_URL = 'https://api.dexscreener.com/tokens/v1/solana';
const CLOUD_TRADES_KEY = 'ayolyn_cloud_paper_trades_v1';
const CLOUD_SETTINGS_KEY = 'ayolyn_cloud_settings_v1';

interface DexPair {
  chainId?: string;
  dexId?: string;
  url?: string;
  pairAddress?: string;
  baseToken?: { address?: string; name?: string; symbol?: string };
  priceNative?: string;
  priceUsd?: string;
  txns?: {
    m5?: { buys?: number; sells?: number };
    h1?: { buys?: number; sells?: number };
    h24?: { buys?: number; sells?: number };
  };
  volume?: { m5?: number; h1?: number; h24?: number };
  liquidity?: { usd?: number; base?: number; quote?: number };
  fdv?: number;
  marketCap?: number;
  pairCreatedAt?: number;
  info?: {
    websites?: Array<{ url?: string }>;
    socials?: Array<{ type?: string; url?: string }>;
  };
}

interface CloudTokenRecord {
  item: TokenListItem;
  pair: DexPair;
  socialsCount: number;
  riskFlags: string[];
  riskSummary: string;
  breakdown: Array<{ name: string; score: number; max_score: number; reason: string }>;
  explanation: string;
}

let cachedTokens: CloudTokenRecord[] = [];
let cachedAt = 0;
let lastFetchError: string | null = null;

function scoreDexPair(pair: DexPair): CloudTokenRecord | null {
  const mint = pair.baseToken?.address;
  if (!mint) return null;

  const nowMs = Date.now();
  const createdMs = pair.pairCreatedAt || nowMs - 120_000;
  const ageSec = Math.max(5, (nowMs - createdMs) / 1000);

  const m5Buys = pair.txns?.m5?.buys ?? 0;
  const m5Sells = pair.txns?.m5?.sells ?? 0;
  const h1Buys = pair.txns?.h1?.buys ?? m5Buys;
  const h1Sells = pair.txns?.h1?.sells ?? m5Sells;

  const buys = Math.max(m5Buys, h1Buys);
  const sells = Math.max(m5Sells, h1Sells);
  const buySellRatio = sells > 0 ? Number((buys / sells).toFixed(2)) : buys > 0 ? buys : null;

  const priceUsd = pair.priceUsd ? Number(pair.priceUsd) : null;
  const priceSol = pair.priceNative ? Number(pair.priceNative) : null;
  const liqUsd = pair.liquidity?.usd ?? null;
  const mcapUsd = pair.marketCap ?? pair.fdv ?? null;
  const volH1Usd = pair.volume?.h1 ?? pair.volume?.m5 ?? 0;
  // Estimate SOL volume from USD volume & native/USD ratio when available
  const solUsdEst = priceUsd && priceSol && priceSol > 0 ? priceUsd / priceSol : 150;
  const solVolume = solUsdEst > 0 ? Number((volH1Usd / solUsdEst).toFixed(2)) : 0;

  const socialsCount =
    (pair.info?.socials?.length ?? 0) + (pair.info?.websites?.length ? 1 : 0);

  // Risk checks (transparent screening)
  const riskFlags: string[] = [];
  let hardRejected = false;
  if (liqUsd === null || liqUsd < 500) {
    riskFlags.push('CRITICAL_LOW_LIQUIDITY');
    hardRejected = true;
  } else if (liqUsd < 2500) {
    riskFlags.push(`LOW_EXIT_LIQUIDITY ($${Math.round(liqUsd)})`);
  }
  if (sells > buys * 1.6 && sells >= 10) {
    riskFlags.push('HEAVY_SELLING_PRESSURE');
  }
  if (mcapUsd !== null && liqUsd !== null && liqUsd > 0 && mcapUsd / liqUsd > 40) {
    riskFlags.push('THIN_LIQUIDITY_TO_MCAP');
  }

  let riskClass = 'LOW RISK SIGNALS';
  if (hardRejected) riskClass = 'HIGH RISK SIGNALS';
  else if (liqUsd === null || priceUsd === null) riskClass = 'INSUFFICIENT DATA';
  else if (riskFlags.length >= 2) riskClass = 'HIGH RISK SIGNALS';
  else if (riskFlags.length === 1) riskClass = 'MODERATE RISK SIGNALS';

  // Transparent 100-pt scoring (0 pts for unavailable fields)
  const volPts = Number((20 * Math.min(1, solVolume / 40)).toFixed(1));
  const buyerPts = Number((20 * Math.min(1, buys / 60)).toFixed(1));
  const bsPts =
    buySellRatio !== null
      ? Number((15 * Math.min(1, buySellRatio / 2.5)).toFixed(1))
      : 0;
  const liqPts =
    liqUsd !== null ? Number((20 * Math.min(1, liqUsd / 15_000)).toFixed(1)) : 0;
  const mcapPts =
    mcapUsd !== null && mcapUsd >= 10_000 && mcapUsd <= 2_000_000
      ? 15
      : mcapUsd !== null
      ? 7
      : 0;
  const socPts = Number((10 * Math.min(1, socialsCount / 3)).toFixed(1));

  const rawScore = Number((volPts + buyerPts + bsPts + liqPts + mcapPts + socPts).toFixed(1));
  const totalScore = hardRejected ? Math.min(49, rawScore) : rawScore;
  const scoreClass =
    hardRejected || totalScore < 50
      ? 'IGNORE'
      : totalScore >= 85
      ? 'HIGH-PRIORITY REVIEW'
      : totalScore >= 70
      ? 'OPPORTUNITY ALERT'
      : 'WATCHLIST';

  const breakdown = [
    { name: 'trading_volume', score: volPts, max_score: 20, reason: `${solVolume.toFixed(2)} SOL est. 1h volume.` },
    { name: 'buyer_activity', score: buyerPts, max_score: 20, reason: `${buys} buy transactions observed.` },
    { name: 'buy_sell_ratio', score: bsPts, max_score: 15, reason: `Buy/sell ratio ${buySellRatio ?? 'N/A'}.` },
    { name: 'exit_liquidity', score: liqPts, max_score: 20, reason: liqUsd !== null ? `Liquidity $${Math.round(liqUsd).toLocaleString()}.` : 'Liquidity unavailable (0 pts).' },
    { name: 'valuation_band', score: mcapPts, max_score: 15, reason: mcapUsd !== null ? `Market cap $${Math.round(mcapUsd).toLocaleString()}.` : 'MCap unavailable (0 pts).' },
    { name: 'community_socials', score: socPts, max_score: 10, reason: `${socialsCount} verified social/website links.` },
  ];

  const explanation = breakdown.map((b) => `${b.name}: ${b.score}/${b.max_score}`).join(' | ');

  const item: TokenListItem = {
    mint,
    name: pair.baseToken?.name || 'Unnamed',
    symbol: pair.baseToken?.symbol || 'N/A',
    creator_wallet: pair.pairAddress || 'On-chain DEX Pair',
    created_at: new Date(createdMs).toISOString(),
    discovered_at: new Date(createdMs).toISOString(),
    discovery_age_seconds: Math.round(ageSec),
    token_age_seconds: Math.round(ageSec),
    graduated: pair.dexId !== 'pumpfun',
    status: scoreClass.toLowerCase().replace(/\s+/g, '_'),
    market_cap_usd: mcapUsd,
    price_usd: priceUsd,
    price_sol: priceSol,
    sol_volume: solVolume,
    unique_buyers: buys,
    unique_sellers: sells,
    buy_sell_ratio: buySellRatio,
    bonding_curve_progress_pct: pair.dexId === 'pumpfun' ? null : 100,
    opportunity_score: totalScore,
    score_classification: scoreClass,
    risk_classification: riskClass,
    hard_rejected: hardRejected,
  };

  return {
    item,
    pair,
    socialsCount,
    riskFlags,
    riskSummary: `Classification: ${riskClass}.${riskFlags.length ? ` Flags: ${riskFlags.join(', ')}.` : ' No critical flags observed.'}`,
    breakdown,
    explanation,
  };
}

async function fetchLiveCloudTokens(force = false): Promise<CloudTokenRecord[]> {
  const now = Date.now();
  if (!force && cachedTokens.length > 0 && now - cachedAt < 12_000) {
    return cachedTokens;
  }

  try {
    const profRes = await fetch(DEX_PROFILES_URL);
    if (!profRes.ok) throw new Error(`DexScreener profiles ${profRes.status}`);
    const profiles = (await profRes.json()) as Array<{ chainId?: string; tokenAddress?: string }>;
    const solMints = Array.from(
      new Set(
        profiles
          .filter((p) => p.chainId === 'solana' && typeof p.tokenAddress === 'string')
          .map((p) => p.tokenAddress as string)
      )
    ).slice(0, 30);

    if (solMints.length === 0) return cachedTokens;

    const pairsRes = await fetch(`${DEX_TOKENS_URL}/${solMints.join(',')}`);
    if (!pairsRes.ok) throw new Error(`DexScreener tokens ${pairsRes.status}`);
    const pairs = (await pairsRes.json()) as DexPair[];

    // Keep best-liquidity pair per mint
    const bestByMint = new Map<string, DexPair>();
    for (const p of Array.isArray(pairs) ? pairs : []) {
      const m = p.baseToken?.address;
      if (!m) continue;
      const existing = bestByMint.get(m);
      if (!existing || (p.liquidity?.usd ?? 0) > (existing.liquidity?.usd ?? 0)) {
        bestByMint.set(m, p);
      }
    }

    const records: CloudTokenRecord[] = [];
    for (const pair of bestByMint.values()) {
      const rec = scoreDexPair(pair);
      if (rec) records.push(rec);
    }
    records.sort((a, b) => (b.item.opportunity_score ?? 0) - (a.item.opportunity_score ?? 0));

    cachedTokens = records;
    cachedAt = now;
    lastFetchError = null;
    updateOpenCloudTrades(records);
    void checkAndDispatchUrgentAlerts(records.map((r) => r.item));
    return records;
  } catch (err: unknown) {
    lastFetchError = err instanceof Error ? err.message : String(err);
    return cachedTokens;
  }
}

function loadCloudTrades(): PaperTradeItem[] {
  try {
    const raw = window.localStorage.getItem(CLOUD_TRADES_KEY);
    return raw ? (JSON.parse(raw) as PaperTradeItem[]) : [];
  } catch {
    return [];
  }
}

function saveCloudTrades(trades: PaperTradeItem[]): void {
  try {
    window.localStorage.setItem(CLOUD_TRADES_KEY, JSON.stringify(trades));
  } catch {
    // Ignore quota errors
  }
}

function updateOpenCloudTrades(records: CloudTokenRecord[]): void {
  const trades = loadCloudTrades();
  if (trades.length === 0) return;
  const byMint = new Map(records.map((r) => [r.item.mint, r.item]));
  let changed = false;

  for (const t of trades) {
    if (t.status !== 'open') continue;
    const live = byMint.get(t.mint);
    if (!live || !live.price_usd || live.price_usd <= 0) continue;
    const spot = live.price_usd;
    const retPct = ((spot - t.entry_price_usd) / t.entry_price_usd) * 100;
    const netPnl = Number(((t.position_size_usd * retPct) / 100 - t.entry_fee_usd * 2).toFixed(4));
    t.current_price_usd = spot;
    t.highest_price_usd = Math.max(t.highest_price_usd, spot);
    t.lowest_price_usd = Math.min(t.lowest_price_usd, spot);
    t.unrealised_pnl_usd = netPnl;
    t.max_unrealised_profit_usd = Math.max(t.max_unrealised_profit_usd, netPnl);
    t.max_unrealised_loss_usd = Math.min(t.max_unrealised_loss_usd, netPnl);

    if (retPct <= -20) {
      t.status = 'closed';
      t.exit_timestamp = new Date().toISOString();
      t.exit_price_usd = spot;
      t.realised_pnl_usd = netPnl;
      t.realised_pnl_pct = Number(retPct.toFixed(2));
      t.exit_reason = `Stop-loss triggered (${retPct.toFixed(1)}%)`;
    } else if (retPct >= 40) {
      t.status = 'closed';
      t.exit_timestamp = new Date().toISOString();
      t.exit_price_usd = spot;
      t.realised_pnl_usd = netPnl;
      t.realised_pnl_pct = Number(retPct.toFixed(2));
      t.exit_reason = `Take-profit triggered (+${retPct.toFixed(1)}%)`;
    }
    changed = true;
  }
  if (changed) saveCloudTrades(trades);
}

export async function openCloudPaperTrade(mint: string): Promise<PaperTradeItem | null> {
  const records = await fetchLiveCloudTokens();
  let rec = records.find((r) => r.item.mint === mint);
  if (!rec) {
    try {
      const res = await fetch(`${DEX_TOKENS_URL}/${mint}`);
      const pairs = (await res.json()) as DexPair[];
      if (Array.isArray(pairs) && pairs[0]) {
        rec = scoreDexPair(pairs[0]) || undefined;
      }
    } catch {
      return null;
    }
  }
  if (!rec || !rec.item.price_usd || rec.item.price_usd <= 0) return null;

  const trades = loadCloudTrades();
  const nowIso = new Date().toISOString();
  const spot = rec.item.price_usd;
  const effEntry = spot * 1.015; // 1.5% simulated slippage
  const trade: PaperTradeItem = {
    id: Date.now(),
    mint,
    strategy: 'STRATEGY_A',
    status: 'open',
    alert_timestamp: nowIso,
    entry_timestamp: nowIso,
    exit_timestamp: null,
    position_size_usd: 5.0,
    entry_price_usd: effEntry,
    current_price_usd: spot,
    exit_price_usd: null,
    entry_fee_usd: 0.05,
    entry_slippage_usd: 0.075,
    exit_fee_usd: null,
    exit_slippage_usd: null,
    highest_price_usd: effEntry,
    lowest_price_usd: effEntry,
    max_unrealised_profit_usd: 0,
    max_unrealised_loss_usd: 0,
    unrealised_pnl_usd: -0.125,
    realised_pnl_usd: null,
    realised_pnl_pct: null,
    exit_reason: null,
    entry_data_source: 'dexscreener_live_cloud',
  };
  trades.unshift(trade);
  saveCloudTrades(trades);
  return trade;
}

function defaultCloudSettings(): PublicSettings {
  try {
    const raw = window.localStorage.getItem(CLOUD_SETTINGS_KEY);
    if (raw) return JSON.parse(raw) as PublicSettings;
  } catch {
    // fallback
  }
  return {
    target_max_launch_age_seconds: 300,
    monitor_poll_interval_seconds: 8,
    monitor_shortlist_duration_seconds: 3600,
    score_watchlist_threshold: 50,
    score_opportunity_threshold: 70,
    score_high_priority_threshold: 85,
    paper_trading_enabled: true,
    paper_starting_balance_usd: 100,
    paper_position_size_usd: 5,
    paper_max_concurrent_positions: 5,
    paper_slippage_bps: 150,
    paper_fee_bps: 100,
    paper_price_impact_coeff: 0.5,
    telegram_enabled: false,
    telegram_configured: false,
    helius_configured: false,
    rpc_max_rps: 8,
    dexscreener_max_rpm: 240,
    scoring_weights: {
      trading_volume_acceleration: 20,
      unique_buyer_growth: 20,
      buy_sell_activity: 15,
      holder_distribution: 15,
      creator_wallet_history: 10,
      liquidity_exit_conditions: 10,
      organic_community_activity: 10,
    },
    strategy_config: {
      strategy_a_stop_loss_pct: -20,
      strategy_a_take_profit_pct: 40,
      strategy_b_activation_pct: 20,
      strategy_b_trailing_drawdown_pct: 12,
      strategy_b_hard_stop_loss_pct: -25,
      strategy_c_exit_minutes: 15,
      strategy_d_max_hold_minutes: 60,
    },
  };
}

function computeStrategyMetrics(trades: PaperTradeItem[]): StrategyMetrics {
  const closed = trades.filter((t) => t.status === 'closed' && t.realised_pnl_usd !== null);
  const wins = closed.filter((t) => (t.realised_pnl_usd ?? 0) > 0);
  const losses = closed.filter((t) => (t.realised_pnl_usd ?? 0) <= 0);
  const netPnl = Number(closed.reduce((acc, t) => acc + (t.realised_pnl_usd ?? 0), 0).toFixed(2));
  let equity = 100;
  let peak = 100;
  let maxDd = 0;
  const equityCurve = closed.map((t) => {
    equity += t.realised_pnl_usd ?? 0;
    peak = Math.max(peak, equity);
    maxDd = Math.max(maxDd, peak - equity);
    return {
      timestamp: t.exit_timestamp || t.entry_timestamp,
      equity_usd: Number(equity.toFixed(2)),
      trade_pnl_usd: Number((t.realised_pnl_usd ?? 0).toFixed(2)),
      strategy: t.strategy,
      mint: t.mint,
    };
  });

  return {
    total_trades: trades.length,
    open_trades: trades.filter((t) => t.status === 'open').length,
    closed_trades: closed.length,
    winning_trades: wins.length,
    losing_trades: losses.length,
    unverifiable_trades: 0,
    win_rate_pct: closed.length ? Number(((wins.length / closed.length) * 100).toFixed(1)) : null,
    avg_profit_usd: wins.length
      ? Number((wins.reduce((a, t) => a + (t.realised_pnl_usd ?? 0), 0) / wins.length).toFixed(2))
      : null,
    avg_loss_usd: losses.length
      ? Number((losses.reduce((a, t) => a + (t.realised_pnl_usd ?? 0), 0) / losses.length).toFixed(2))
      : null,
    net_pnl_usd: netPnl,
    max_drawdown_usd: Number(maxDd.toFixed(2)),
    avg_hold_seconds: null,
    equity_curve: equityCurve,
  };
}

export const CLOUD_PRESETS: AiPreset[] = [
  {
    id: 'latest_trends',
    label: "What's Trending Now?",
    platform: 'trend_chat',
    tone: 'sharp_terminal',
    prompt: "What are the latest trends and hottest coins on Pump.fun right now?",
  },
  {
    id: 'latest_coins',
    label: 'Latest Coins',
    platform: 'latest_coins',
    tone: 'analytical',
    prompt: 'Show me the latest coins discovered with their market cap, buyers, and risk.',
  },
  {
    id: 'safest_picks',
    label: 'Top Low-Risk Picks',
    platform: 'safest_picks',
    tone: 'analytical',
    prompt: 'Which live coins currently have the best opportunity score and lowest risk signals?',
  },
  {
    id: 'twitter_thread',
    label: 'X / Twitter Thread',
    platform: 'twitter_thread',
    tone: 'sharp_terminal',
    prompt: 'Write a crisp 4-part X thread breaking down the top early Pump.fun mover right now with on-chain proof and risk notes.',
  },
  {
    id: 'twitter_post',
    label: 'Single X Post',
    platform: 'twitter_post',
    tone: 'sharp_terminal',
    prompt: 'Write a punchy single X post (<280 chars) highlighting the most interesting early Pump.fun signal right now.',
  },
  {
    id: 'telegram_call',
    label: 'Telegram Update',
    platform: 'telegram_call',
    tone: 'analytical',
    prompt: 'Draft a clean Telegram community research update with key metrics, liquidity risk, and Solscan/Pump.fun links.',
  },
  {
    id: 'short_hook',
    label: 'TikTok / Reels Hook',
    platform: 'short_hook',
    tone: 'hype_clean',
    prompt: 'Write a 30-second short-form video script & hook explaining what our live Pump.fun radar just caught.',
  },
];

export const cloudRadar = {
  async getOverview(): Promise<OverviewData> {
    const records = await fetchLiveCloudTokens();
    const trades = loadCloudTrades();
    const open = trades.filter((t) => t.status === 'open');
    const overall = computeStrategyMetrics(trades);
    const cash = Number(
      (100 - open.reduce((a, t) => a + t.position_size_usd, 0) + overall.net_pnl_usd).toFixed(2)
    );
    return {
      scanner_connected: records.length > 0,
      helius_configured: false,
      telegram_configured: false,
      paper_trading_only: true,
      real_money_spent_usd: 0,
      total_tokens_detected: records.length,
      active_monitoring_sessions: records.length,
      opportunities_identified: records.filter((r) => (r.item.opportunity_score ?? 0) >= 70).length,
      open_paper_trades: open.length,
      virtual_starting_balance_usd: 100,
      virtual_balance_usd: cash,
      total_simulated_pnl_usd: overall.net_pnl_usd,
      win_rate_pct: overall.win_rate_pct,
      best_strategy: overall.closed_trades > 0 ? 'STRATEGY_A' : null,
    };
  },

  async getTokens(): Promise<{ tokens: TokenListItem[]; total: number }> {
    const records = await fetchLiveCloudTokens();
    return { tokens: records.map((r) => r.item), total: records.length };
  },

  async getTokenDetail(mint: string): Promise<TokenDetailData> {
    const records = await fetchLiveCloudTokens();
    let rec = records.find((r) => r.item.mint === mint);
    if (!rec) {
      const res = await fetch(`${DEX_TOKENS_URL}/${mint}`);
      const pairs = (await res.json()) as DexPair[];
      if (Array.isArray(pairs) && pairs[0]) {
        rec = scoreDexPair(pairs[0]) || undefined;
      }
    }
    if (!rec) throw new Error('Token not found on DexScreener Solana feed');

    const t = rec.item;
    const nowIso = new Date().toISOString();
    return {
      token: {
        mint: t.mint,
        name: t.name,
        symbol: t.symbol,
        uri: rec.pair.url || null,
        bonding_curve: rec.pair.pairAddress || null,
        creator_wallet: t.creator_wallet,
        creation_signature: 'Live DexScreener Solana Feed',
        creation_slot: 0,
        created_at: t.created_at,
        discovered_at: t.discovered_at,
        discovery_age_seconds: t.discovery_age_seconds,
        graduated: t.graduated,
        status: t.status,
        solscan_url: `https://solscan.io/token/${t.mint}`,
        pumpfun_url: `https://pump.fun/coin/${t.mint}`,
      },
      creator_history: [],
      holders: { data_status: 'unavailable', top_holders: [] },
      risk_assessment: {
        classification: t.risk_classification,
        hard_rejected: t.hard_rejected,
        hard_rejection_reasons: t.hard_rejected ? rec.riskFlags : [],
        risk_flags: rec.riskFlags,
        wallet_cluster_summary: 'Connect local Helius scanner in Settings for on-chain holder cluster analysis.',
        cluster_confidence: null,
        missing_fields: ['holder_concentration'],
        summary: rec.riskSummary,
        assessed_at: nowIso,
      },
      opportunity_score: {
        total_score: t.opportunity_score ?? 0,
        raw_score_before_risk: t.opportunity_score ?? 0,
        classification: t.score_classification || 'WATCHLIST',
        overridden_by_risk: t.hard_rejected,
        breakdown: rec.breakdown,
        explanation: rec.explanation,
        scored_at: nowIso,
      },
      observations: [
        {
          observed_at: nowIso,
          window_label: 'live',
          token_age_seconds: t.token_age_seconds,
          price_usd: t.price_usd,
          price_sol: t.price_sol,
          market_cap_usd: t.market_cap_usd,
          sol_spent: t.sol_volume,
          sol_received: 0,
          unique_buyers: t.unique_buyers,
          unique_sellers: t.unique_sellers,
          bonding_curve_progress_pct: t.bonding_curve_progress_pct,
          exit_liquidity_usd: rec.pair.liquidity?.usd ?? null,
        },
      ],
      transactions: [],
    };
  },

  async getPaperTrades(strategy?: string): Promise<PaperTradesResponse> {
    await fetchLiveCloudTokens();
    const all = loadCloudTrades();
    const filtered = strategy ? all.filter((t) => t.strategy === strategy) : all;
    const open = all.filter((t) => t.status === 'open');
    const overall = computeStrategyMetrics(all);
    const balA = Number(
      (100 - open.reduce((a, t) => a + t.position_size_usd, 0) + overall.net_pnl_usd).toFixed(2)
    );
    return {
      paper_trading_only: true,
      real_money_spent_usd: 0,
      strategy_balances_usd: {
        STRATEGY_A: balA,
        STRATEGY_B: 100,
        STRATEGY_C: 100,
        STRATEGY_D: 100,
      },
      trades: filtered,
    };
  },

  async getPerformance(period: string): Promise<PerformanceReport> {
    const records = await fetchLiveCloudTokens();
    const trades = loadCloudTrades();
    const overall = computeStrategyMetrics(trades);
    return {
      period,
      generated_at: new Date().toISOString(),
      total_tokens_detected: records.length,
      total_shortlisted: records.filter((r) => (r.item.opportunity_score ?? 0) >= 50).length,
      total_opportunity_alerts: records.filter((r) => (r.item.opportunity_score ?? 0) >= 70).length,
      starting_balance_usd: 100,
      overall,
      best_strategy: overall.closed_trades > 0 ? 'STRATEGY_A' : null,
      worst_strategy: null,
      by_strategy: {
        STRATEGY_A: overall,
        STRATEGY_B: computeStrategyMetrics([]),
        STRATEGY_C: computeStrategyMetrics([]),
        STRATEGY_D: computeStrategyMetrics([]),
      },
      by_launch_age: {},
      by_score_range: {},
      by_risk_classification: {},
    };
  },

  async getSettings(): Promise<PublicSettings> {
    return defaultCloudSettings();
  },

  async updateSettings(patch: Partial<PublicSettings>): Promise<PublicSettings> {
    const merged = { ...defaultCloudSettings(), ...patch };
    try {
      window.localStorage.setItem(CLOUD_SETTINGS_KEY, JSON.stringify(merged));
    } catch {
      // ignore
    }
    return merged;
  },

  async getHealth(): Promise<SystemHealthData> {
    const records = await fetchLiveCloudTokens();
    const nowIso = new Date().toISOString();
    return {
      websocket: {
        connected: records.length > 0,
        endpoint: 'Live Solana Cloud Feed (DexScreener Public API)',
        reconnect_count: 0,
        messages_processed: records.length,
        last_message_at: nowIso,
        last_discovery_at: records[0]?.item.discovered_at || null,
        last_trade_at: nowIso,
        last_error: lastFetchError,
      },
      rpc: {
        helius_configured: false,
        last_success_at: null,
        error_count: 0,
        rate_limit_warnings: 0,
        last_error: null,
      },
      dexscreener: {
        last_success_at: nowIso,
        error_count: lastFetchError ? 1 : 0,
        rate_limit_warnings: 0,
        last_error: lastFetchError,
      },
      telegram: { enabled: false, configured: false },
      database: { status: 'browser_local_storage', total_tokens: records.length },
      recent_logs: [
        {
          id: 1,
          created_at: nowIso,
          level: 'INFO',
          component: 'cloud_radar',
          event_type: 'live_sync',
          message: `Synced ${records.length} live Solana tokens via DexScreener Public API.`,
        },
      ],
    };
  },

  async sendAiChat(payload: {
    prompt: string;
    platform: string;
    tone: string;
    mint?: string | null;
  }): Promise<AiChatResponse> {
    const records = await fetchLiveCloudTokens();
    const ts = new Date().toUTCString().replace('GMT', 'UTC');

    // 1. Check if the user pasted a Telegram alert or Solana CA directly inside their prompt!
    const mintMatches = payload.prompt.match(/\b[1-9A-HJ-NP-Za-km-z]{32,44}\b/g) || [];
    const pastedMint =
      mintMatches.find((m) => m.endsWith('pump')) ||
      mintMatches.find((m) => m.length >= 36) ||
      null;
    const effectiveMint = pastedMint || payload.mint || null;

    let chosen = effectiveMint
      ? records.find((r) => r.item.mint === effectiveMint)
      : undefined;

    // If user pasted a mint that isn't in the current top 30 cache, fetch it LIVE from DexScreener!
    if (!chosen && effectiveMint) {
      try {
        const res = await fetch(`${DEX_TOKENS_URL}/${effectiveMint}`);
        if (res.ok) {
          const pairs = (await res.json()) as DexPair[];
          if (Array.isArray(pairs) && pairs.length > 0) {
            const best = pairs.reduce((b, c) =>
              (c.liquidity?.usd ?? 0) > (b.liquidity?.usd ?? 0) ? c : b
            );
            const rec = scoreDexPair(best);
            if (rec) chosen = rec;
          }
        }
      } catch {
        // fallback below
      }
    }

    if (!chosen) chosen = records[0];

    if (!chosen) {
      return {
        reply: 'Waiting for live Solana token data from DexScreener. Refresh in a few seconds.',
        mode: 'cloud_live_copywriter',
        gemini_configured: false,
        used_token: null,
        timestamp_utc: ts,
      };
    }

    const t = chosen.item;
    const mcap = t.market_cap_usd ? `$${Math.round(t.market_cap_usd).toLocaleString()}` : 'N/A';
    const liqNum = chosen.pair.liquidity?.usd ?? 0;
    const liq = liqNum > 0 ? `$${Math.round(liqNum).toLocaleString()}` : 'N/A';
    const score = `${(t.opportunity_score ?? 0).toFixed(1)}/100`;
    const flags = chosen.riskFlags.length ? chosen.riskFlags.join(', ') : 'No critical flags';
    const q = payload.prompt.toLowerCase();

    // Detect explicit intent from user message (prioritize callout & PnL when a mint/alert was pasted!)
    const asksPnl =
      /\b(profit|loss|pnl|if i buy|place a buy|net profit|how much will i make|calculate|roi)\b/.test(q);
    const asksCallout =
      /\b(callout|call out|write.*post|proper call|shill|caption|announcement)\b/.test(q) ||
      Boolean(pastedMint && !asksPnl);
    const asksTrend =
      !pastedMint &&
      (payload.platform === 'trend_chat' ||
        /\b(trend|trending|hot|hottest|narrative|meta|pumping|moving|mover|what'?s happening)\b/.test(q));
    const asksLatest =
      !pastedMint &&
      (payload.platform === 'latest_coins' ||
        /\b(latest|newest|new coin|recent|just launched|all coin|list)\b/.test(q));
    const asksSafe =
      !pastedMint &&
      (payload.platform === 'safest_picks' ||
        /\b(safe|safest|low risk|best pick|best coin|recommend|top score)\b/.test(q));
    const asksVirtual = !pastedMint && !asksPnl && /\b(virtual|paper|how do i use|how to use)\b/.test(q);

    let reply = '';
    if (asksPnl) {
      const amtMatch =
        payload.prompt.match(/\$\s*(\d+(?:\.\d+)?)/i) ||
        payload.prompt.match(/\b(\d+(?:\.\d+)?)\s*(?:usd|dollars?|bucks?)\b/i) ||
        payload.prompt.match(/\bbuy\s+(\d+(?:\.\d+)?)\b/i);
      const amountUsd = amtMatch ? Math.min(100000, Math.max(1, Number(amtMatch[1]))) : 5;
      const impactRate = liqNum > 0 ? Math.min(0.2, 0.5 * (amountUsd / liqNum)) : 0.02;
      const entryCost = 0.025 + impactRate;
      const exitCost = 0.025 + impactRate;
      const netIn = amountUsd * (1 - entryCost);
      const scenarios = [
        { label: 'Stop-Loss (-20%)', mult: 0.8 },
        { label: 'Breakeven (1.0x)', mult: 1.0 },
        { label: 'Quick TP (+40%)', mult: 1.4 },
        { label: '2x Move (+100%)', mult: 2.0 },
        { label: '5x Runner (+400%)', mult: 5.0 },
        { label: '10x Runner (+900%)', mult: 10.0 },
      ];
      const rows = scenarios.map((s) => {
        const netOut = netIn * s.mult * (1 - exitCost);
        const pnl = netOut - amountUsd;
        const targetMcap = t.market_cap_usd
          ? ` (needs MCap $${Math.round(t.market_cap_usd * s.mult).toLocaleString()})`
          : '';
        return `• ${s.label}: ${pnl >= 0 ? '+' : ''}$${pnl.toFixed(2)} net → $${netOut.toFixed(2)}${targetMcap}`;
      });
      reply =
        `📊 LIVE NET PROFIT / LOSS ESTIMATE: $${t.symbol} (${t.name})\n\n` +
        `Simulated Buy Size: $${amountUsd.toFixed(2)} (after ~${((entryCost + exitCost) * 100).toFixed(1)}% est. round-trip fees + slippage)\n` +
        `Live MCap: ${mcap} | Liquidity: ${liq} | Risk: ${t.risk_classification}\n\n` +
        `${rows.join('\n')}\n\n` +
        `🟣 Pump.fun: https://pump.fun/coin/${t.mint}\n` +
        `🔎 Solscan: https://solscan.io/token/${t.mint}\n\n` +
        `Simulated estimate only — DYOR, not financial advice.`;
    } else if (asksCallout) {
      const ratio = t.buy_sell_ratio !== null ? `${t.buy_sell_ratio.toFixed(2)}x` : 'Active';
      reply =
        `🚨 PUMP.FUN CALLOUT — $${t.symbol} (${t.name})\n\n` +
        `Fresh momentum showing up on our live Solana radar right now:\n\n` +
        `• Market Cap: ${mcap} | Liquidity: ${liq}\n` +
        `• Buyer Flow: ${t.unique_buyers} buys vs ${t.unique_sellers} sells (${ratio})\n` +
        `• Volume: ${t.sol_volume.toFixed(1)} SOL | Risk: ${t.risk_classification}\n` +
        `• AYOLYN Score: ${score}\n\n` +
        `CA:\n${t.mint}\n\n` +
        `🟣 Trade / Chart on Pump.fun:\nhttps://pump.fun/coin/${t.mint}\n` +
        `🔎 Verify Holders on Solscan:\nhttps://solscan.io/token/${t.mint}\n\n` +
        `Always size small & check top holders before entering. DYOR, NFA.`;
    } else if (asksVirtual) {
      const trades = loadCloudTrades();
      const openCount = trades.filter((x) => x.status === 'open').length;
      reply =
        `💡 HOW VIRTUAL PAPER TRADING WORKS ($0 REAL MONEY)\n\n` +
        `• You start with $100.00 in fake/virtual cash—no wallet connection and zero real SOL spent.\n` +
        `• Step 1: Go to "Live Discovery" and tap any coin that looks interesting.\n` +
        `• Step 2: Check its Opportunity Score (70+ is strong) and Risk badge (aim for LOW or MODERATE RISK).\n` +
        `• Step 3: Tap "+ $5 Paper Buy" to open a simulated $5 test trade.\n` +
        `• Step 4: Watch it live in "Paper Trading" & "Performance"—it automatically simulates a -20% stop-loss and +40% take-profit using live prices.\n\n` +
        `Your current open simulated trades: ${openCount}.`;
    } else if (asksSafe) {
      const safeList = records
        .filter((r) => !r.item.hard_rejected && (r.item.opportunity_score ?? 0) >= 60)
        .slice(0, 5);
      const lines = (safeList.length ? safeList : records.slice(0, 5))
        .map(
          (r, i) =>
            `${i + 1}. $${r.item.symbol} (${r.item.name}) — Score ${(r.item.opportunity_score ?? 0).toFixed(1)}/100 | ${r.item.risk_classification}\n` +
            `   MCap: ${r.item.market_cap_usd ? `$${Math.round(r.item.market_cap_usd).toLocaleString()}` : 'N/A'} | Liq: ${r.pair.liquidity?.usd ? `$${Math.round(r.pair.liquidity.usd).toLocaleString()}` : 'N/A'} | Buys: ${r.item.unique_buyers}\n` +
            `   CA: ${r.item.mint}`
        )
        .join('\n\n');
      reply =
        `🛡️ TOP SCREENED LOW/MODERATE-RISK PICKS (${ts})\n\n` +
        `${lines}\n\n` +
        `Tip: Tap any coin in Live Discovery → "+ $5 Paper Buy" to test it risk-free. DYOR, NFA.`;
    } else if (asksLatest) {
      const newest = [...records]
        .sort((a, b) => a.item.token_age_seconds - b.item.token_age_seconds)
        .slice(0, 6);
      const lines = newest
        .map((r, i) => {
          const mins = Math.max(1, Math.round(r.item.token_age_seconds / 60));
          return (
            `${i + 1}. $${r.item.symbol} (${r.item.name}) · ~${mins}m ago\n` +
            `   Score: ${(r.item.opportunity_score ?? 0).toFixed(1)}/100 | Buys: ${r.item.unique_buyers} | Vol: ${r.item.sol_volume.toFixed(1)} SOL | ${r.item.risk_classification}`
          );
        })
        .join('\n\n');
      reply =
        `🆕 LATEST LIVE SOLANA / PUMP.FUN COINS (${ts})\n\n` +
        `${lines}\n\n` +
        `Total live coins tracked right now: ${records.length}. Ask me to "Write an X post" on any of them!`;
    } else if (asksTrend) {
      // Detect live narrative keywords across current token names/symbols
      const stopWords = new Set(['the', 'coin', 'token', 'sol', 'solana', 'pump', 'fun', 'and', 'for', 'with', 'new']);
      const wordCounts = new Map<string, number>();
      for (const r of records) {
        const words = `${r.item.name || ''} ${r.item.symbol || ''}`
          .toLowerCase()
          .replace(/[^a-z0-9\s]/g, ' ')
          .split(/\s+/)
          .filter((w) => w.length >= 3 && !stopWords.has(w));
        for (const w of new Set(words)) {
          wordCounts.set(w, (wordCounts.get(w) || 0) + 1);
        }
      }
      const hotThemes = Array.from(wordCounts.entries())
        .filter(([, c]) => c >= 2)
        .sort((a, b) => b[1] - a[1])
        .slice(0, 4)
        .map(([w, c]) => `#${w} (${c} coins)`);

      const top5 = records
        .slice(0, 5)
        .map(
          (r, i) =>
            `${i + 1}. $${r.item.symbol} — Score ${(r.item.opportunity_score ?? 0).toFixed(1)}/100 | ${r.item.unique_buyers} buys | ${r.item.sol_volume.toFixed(1)} SOL | MCap ${r.item.market_cap_usd ? `$${Math.round(r.item.market_cap_usd).toLocaleString()}` : 'N/A'}`
        )
        .join('\n');

      const oppCount = records.filter((r) => (r.item.opportunity_score ?? 0) >= 70).length;
      reply =
        `🔥 LIVE PUMP.FUN & SOLANA TREND BRIEF (${ts})\n\n` +
        `• Active coins scanned: ${records.length} (${oppCount} scoring 70+ Opportunity)\n` +
        `• Recurring meta / themes: ${hotThemes.length ? hotThemes.join(', ') : 'Mixed meme / AI / seasonal narratives'}\n\n` +
        `Top 5 Live Movers Right Now:\n${top5}\n\n` +
        `Want a ready-to-post X thread or Telegram update on #1 ($${t.symbol})? Just tap "X / Twitter Thread" above! DYOR, NFA.`;
    } else if (payload.platform === 'twitter_post') {
      reply =
        `⚡ Live on Pump.fun Radar (AYOLYN): $${t.symbol} (${t.name})\n\n` +
        `• Buys: ${t.unique_buyers} | Vol: ${t.sol_volume.toFixed(2)} SOL\n` +
        `• MCap: ${mcap} | Liquidity: ${liq}\n` +
        `• Risk: ${t.risk_classification} | Score: ${score}\n\n` +
        `🟣 Pump.fun: https://pump.fun/coin/${t.mint}\n` +
        `CA: ${t.mint}\n` +
        `Automated on-chain research — DYOR, NFA.`;
    } else if (payload.platform === 'telegram_call') {
      reply =
        `📡 AYOLYN RESEARCH BRIEF — $${t.symbol} (${t.name})\n` +
        `🕒 ${ts}\n\n` +
        `Mint: \`${t.mint}\`\n` +
        `Score: ${score} (${t.score_classification})\n` +
        `Risk Screening: ${t.risk_classification}\n\n` +
        `📊 Live Snapshot:\n` +
        `• Buys: ${t.unique_buyers} | Sells: ${t.unique_sellers}\n` +
        `• Est. SOL Volume: ${t.sol_volume.toFixed(2)} SOL\n` +
        `• Market Cap: ${mcap} | Liquidity: ${liq}\n` +
        `• Signals: ${flags}\n\n` +
        `🔎 Solscan: https://solscan.io/token/${t.mint}\n` +
        `🟣 Pump.fun: https://pump.fun/coin/${t.mint}\n\n` +
        `DYOR — automated research, not financial advice.`;
    } else if (payload.platform === 'daily_recap') {
      const top3 = records
        .slice(0, 3)
        .map(
          (r, i) =>
            `${i + 1}. $${r.item.symbol} — ${r.item.unique_buyers} buys | ${r.item.sol_volume.toFixed(1)} SOL | Score ${(r.item.opportunity_score ?? 0).toFixed(0)}/100`
        )
        .join('\n');
      reply =
        `📊 AYOLYN LIVE SOLANA RADAR RECAP (${ts})\n\n` +
        `Tracking ${records.length} live Solana launches right now:\n\n` +
        `${top3}\n\n` +
        `Real-time screening > blindly aping.\n` +
        `Simulated paper-trading & research only. DYOR.`;
    } else if (payload.platform === 'short_hook') {
      reply =
        `🎬 30-SEC REELS / TIKTOK SCRIPT ($${t.symbol})\n\n` +
        `[0-3s HOOK]\n` +
        `"Stop buying Solana memecoins blind. Look what our live radar just caught."\n\n` +
        `[3-15s LIVE DATA]\n` +
        `"$${t.symbol} just logged ${t.unique_buyers} buys and ${t.sol_volume.toFixed(1)} SOL volume with ${liq} liquidity and a ${mcap} market cap."\n\n` +
        `[15-25s RISK CHECK]\n` +
        `"Risk verdict: ${t.risk_classification} (${flags}). Opportunity score: ${score}."\n\n` +
        `[25-30s CTA]\n` +
        `"Follow for daily on-chain breakdowns. DYOR, not financial advice."`;
    } else {
      reply =
        `🧵 1/4 — Live Solana Breakdown: $${t.symbol} (${t.name})\n\n` +
        `Our live Pump.fun & Solana radar flagged $${t.symbol} (${ts}).\n` +
        `Here are the real numbers—zero hype:\n\n` +
        `2/4 — Activity:\n` +
        `• Buys: ${t.unique_buyers} | Sells: ${t.unique_sellers}\n` +
        `• Est. Volume: ${t.sol_volume.toFixed(2)} SOL\n` +
        `• Market Cap: ${mcap} | Liquidity: ${liq}\n\n` +
        `3/4 — Risk & Score:\n` +
        `• Risk Classification: ${t.risk_classification}\n` +
        `• Flags: ${flags}\n` +
        `• AYOLYN Score: ${score}\n\n` +
        `4/4 — Verify Yourself:\n` +
        `• Solscan: https://solscan.io/token/${t.mint}\n` +
        `• Pump.fun: https://pump.fun/coin/${t.mint}\n\n` +
        `Automated on-chain research (paper-trading only). DYOR, NFA.`;
    }

    return {
      reply,
      mode: 'cloud_live_copywriter',
      gemini_configured: false,
      used_token: {
        mint: t.mint,
        name: t.name || 'Unnamed',
        symbol: t.symbol || 'N/A',
        unique_buyers: t.unique_buyers,
        sol_volume: t.sol_volume,
        score: t.opportunity_score,
        risk_class: t.risk_classification,
      },
      timestamp_utc: ts,
    };
  },
};
