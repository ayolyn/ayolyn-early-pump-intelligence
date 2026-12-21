# SYSTEM ARCHITECTURE

AYOLYN EARLY PUMP INTELLIGENCE uses a local-first, asynchronous Python + SQLite backend paired with a dark-themed React/TypeScript dashboard. No Docker, Redis, or paid infrastructure is required.

## Pipeline Data Flow

```text
Solana Mainnet (Helius WSS logsSubscribe: 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P)
   │
   ▼
[Module 1] LaunchDetector + PumpParser (Anchor Borsh CreateEvent / TradeEvent / CompleteEvent)
   │
   ▼
[Module 2] TokenMonitor (30s, 60s, 2m, 3m, 5m + shortlisted; SOL/USD & DexScreener enrichment)
   │
   ▼
[Module 3] WalletAnalyzer (Creator history, Top-10 holders, same-slot bundles, wash suspects)
   │
   ▼
[Module 4] RiskEngine (LOW / MODERATE / HIGH / INSUFFICIENT DATA + hard rejection overrides)
   │
   ▼
[Module 5] OpportunityScorer (Configurable 100-pt transparent score + explanations)
   │
   ├──► [Module 6] TelegramAlertService (Deduplicated Bot API alerts)
   └──► [Module 7] PaperTradingEngine ($100 virtual, $5 pos, Strategies A/B/C/D)
              │
              ▼
        [Module 8] PerformanceAnalytics ──► SQLite (14 tables, WAL mode) ──► FastAPI ──► React UI
```

## SQLite Database Schema (14 Tables)

All timestamps are stored in UTC (`DateTime(timezone=True)`), WAL mode is enabled, and unique constraints prevent duplicate tokens, transactions, and alerts:

1. `tokens` — Discovered Pump.fun mints (`mint` UNIQUE, `creation_signature` UNIQUE)
2. `token_observations` — Time-series transaction, momentum, bonding curve, and market snapshots
3. `transactions` — Individual buy/sell trades (`signature` UNIQUE)
4. `wallets` — Observed creator and trader wallets (`address` UNIQUE)
5. `creator_history` — Creator-to-mint launch and early-selling history (`(creator_wallet, mint)` UNIQUE)
6. `holder_snapshots` — Top-1, Top-5, Top-10, and creator concentration snapshots
7. `risk_assessments` — Risk classification, hard-rejection reasons, flags, and cluster summaries
8. `opportunity_scores` — 0–100 score, breakdown JSON, and risk-override status
9. `telegram_alerts` — Sent/skipped alert log with `dedup_key` UNIQUE
10. `paper_trades` — Simulated positions with entry/exit quotes, fees, slippage, MFE/MAE, and PnL
11. `trade_observations` — Mark-to-market price series for open paper trades
12. `strategy_performance` — Aggregated strategy metrics snapshots
13. `system_logs` — Structured health, WebSocket, and API error/rate-limit logs
14. `settings` — Persistent non-secret runtime settings
