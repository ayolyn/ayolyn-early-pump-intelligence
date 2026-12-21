export interface OverviewData {
  scanner_connected: boolean;
  helius_configured: boolean;
  telegram_configured: boolean;
  paper_trading_only: boolean;
  real_money_spent_usd: number;
  total_tokens_detected: number;
  active_monitoring_sessions: number;
  opportunities_identified: number;
  open_paper_trades: number;
  virtual_starting_balance_usd: number;
  virtual_balance_usd: number;
  total_simulated_pnl_usd: number;
  win_rate_pct: number | null;
  best_strategy: string | null;
}

export interface TokenListItem {
  mint: string;
  name: string | null;
  symbol: string | null;
  creator_wallet: string;
  created_at: string;
  discovered_at: string;
  discovery_age_seconds: number;
  token_age_seconds: number;
  graduated: boolean;
  status: string;
  market_cap_usd: number | null;
  price_usd: number | null;
  price_sol: number | null;
  sol_volume: number;
  unique_buyers: number;
  unique_sellers: number;
  buy_sell_ratio: number | null;
  bonding_curve_progress_pct: number | null;
  opportunity_score: number | null;
  score_classification: string | null;
  risk_classification: string;
  hard_rejected: boolean;
}

export interface TokenDetailData {
  token: {
    mint: string;
    name: string | null;
    symbol: string | null;
    uri: string | null;
    bonding_curve: string | null;
    creator_wallet: string;
    creation_signature: string;
    creation_slot: number;
    created_at: string;
    discovered_at: string;
    discovery_age_seconds: number;
    graduated: boolean;
    status: string;
    solscan_url: string;
    pumpfun_url: string;
  };
  creator_history: Array<{
    mint: string;
    launched_at: string;
    creator_sell_count: number;
    dumped_early: boolean;
    creator_holding_pct: number | null;
  }>;
  holders: {
    data_status: string;
    top1_holder_pct?: number | null;
    top5_holder_pct?: number | null;
    top10_holder_pct?: number | null;
    creator_holding_pct?: number | null;
    top_holders: Array<{ address: string; ui_amount: number; pct: number }>;
  };
  risk_assessment: {
    classification: string;
    hard_rejected: boolean;
    hard_rejection_reasons: string[];
    risk_flags: string[];
    wallet_cluster_summary: string | null;
    cluster_confidence: string | null;
    missing_fields: string[];
    summary: string;
    assessed_at: string;
  } | null;
  opportunity_score: {
    total_score: number;
    raw_score_before_risk: number;
    classification: string;
    overridden_by_risk: boolean;
    breakdown: Array<{ name: string; score: number; max_score: number; reason: string }>;
    explanation: string;
    scored_at: string;
  } | null;
  observations: Array<{
    observed_at: string;
    window_label: string | null;
    token_age_seconds: number;
    price_usd: number | null;
    price_sol: number | null;
    market_cap_usd: number | null;
    sol_spent: number;
    sol_received: number;
    unique_buyers: number;
    unique_sellers: number;
    bonding_curve_progress_pct: number | null;
    exit_liquidity_usd: number | null;
  }>;
  transactions: Array<{
    signature: string;
    slot: number;
    tx_timestamp: string;
    side: string;
    wallet: string;
    sol_amount: number;
    token_amount: number;
    price_sol: number | null;
    is_creator: boolean;
  }>;
}

export interface PaperTradeItem {
  id: number;
  mint: string;
  strategy: string;
  status: string;
  alert_timestamp: string;
  entry_timestamp: string;
  exit_timestamp: string | null;
  position_size_usd: number;
  entry_price_usd: number;
  current_price_usd: number | null;
  exit_price_usd: number | null;
  entry_fee_usd: number;
  entry_slippage_usd: number;
  exit_fee_usd: number | null;
  exit_slippage_usd: number | null;
  highest_price_usd: number;
  lowest_price_usd: number;
  max_unrealised_profit_usd: number;
  max_unrealised_loss_usd: number;
  unrealised_pnl_usd: number | null;
  realised_pnl_usd: number | null;
  realised_pnl_pct: number | null;
  exit_reason: string | null;
  entry_data_source: string;
}

export interface PaperTradesResponse {
  paper_trading_only: boolean;
  real_money_spent_usd: number;
  strategy_balances_usd: Record<string, number>;
  trades: PaperTradeItem[];
}

export interface StrategyMetrics {
  total_trades: number;
  open_trades: number;
  closed_trades: number;
  winning_trades: number;
  losing_trades: number;
  unverifiable_trades: number;
  win_rate_pct: number | null;
  avg_profit_usd: number | null;
  avg_loss_usd: number | null;
  net_pnl_usd: number;
  max_drawdown_usd: number;
  avg_hold_seconds: number | null;
  equity_curve: Array<{
    timestamp: string;
    equity_usd: number;
    trade_pnl_usd: number;
    strategy: string;
    mint: string;
  }>;
}

export interface PerformanceReport {
  period: string;
  generated_at: string;
  total_tokens_detected: number;
  total_shortlisted: number;
  total_opportunity_alerts: number;
  starting_balance_usd: number;
  overall: StrategyMetrics;
  best_strategy: string | null;
  worst_strategy: string | null;
  by_strategy: Record<string, StrategyMetrics>;
  by_launch_age: Record<string, StrategyMetrics>;
  by_score_range: Record<string, StrategyMetrics>;
  by_risk_classification: Record<string, StrategyMetrics>;
}

export interface PublicSettings {
  target_max_launch_age_seconds: number;
  monitor_poll_interval_seconds: number;
  monitor_shortlist_duration_seconds: number;
  score_watchlist_threshold: number;
  score_opportunity_threshold: number;
  score_high_priority_threshold: number;
  paper_trading_enabled: boolean;
  paper_starting_balance_usd: number;
  paper_position_size_usd: number;
  paper_max_concurrent_positions: number;
  paper_slippage_bps: number;
  paper_fee_bps: number;
  paper_price_impact_coeff: number;
  telegram_enabled: boolean;
  telegram_configured: boolean;
  helius_configured: boolean;
  rpc_max_rps: number;
  dexscreener_max_rpm: number;
  scoring_weights: Record<string, number>;
  strategy_config: Record<string, number>;
}

export interface SystemHealthData {
  websocket: {
    connected: boolean;
    endpoint: string;
    reconnect_count: number;
    messages_processed: number;
    last_message_at: string | null;
    last_discovery_at: string | null;
    last_trade_at: string | null;
    last_error: string | null;
  };
  rpc: {
    helius_configured: boolean;
    last_success_at: string | null;
    error_count: number;
    rate_limit_warnings: number;
    last_error: string | null;
  };
  dexscreener: {
    last_success_at: string | null;
    error_count: number;
    rate_limit_warnings: number;
    last_error: string | null;
  };
  telegram: {
    enabled: boolean;
    configured: boolean;
  };
  database: {
    status: string;
    total_tokens: number;
  };
  recent_logs: Array<{
    id: number;
    created_at: string;
    level: string;
    component: string;
    event_type: string;
    message: string;
  }>;
}

export interface AiPreset {
  id: string;
  label: string;
  platform: string;
  tone: string;
  prompt: string;
}

export interface AiChatResponse {
  reply: string;
  mode: string;
  gemini_configured: boolean;
  used_token: {
    mint: string;
    name: string;
    symbol: string;
    unique_buyers: number;
    sol_volume: number;
    score: number | null;
    risk_class: string;
  } | null;
  timestamp_utc: string;
}
