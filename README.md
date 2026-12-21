# AYOLYN EARLY PUMP INTELLIGENCE

**AYOLYN EARLY PUMP INTELLIGENCE** is a local-first, modular Solana memecoin discovery, on-chain intelligence, Telegram alerting, and simulated paper-trading platform built for newly launched Pump.fun tokens (0–5 minutes).

> **STRICT PAPER-TRADING ONLY ($0 REAL FUNDS):** This software never connects to a trading wallet, never requests or stores private keys or seed phrases, never signs blockchain transactions, and never executes live purchases or sales.

---

## What the Application Does

1. **Live On-Chain Discovery:** Subscribes directly to the verified Pump.fun Solana program (`6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`) via WebSocket `logsSubscribe` to detect new token launches (`CreateEvent`) and trades (`TradeEvent`) within 0–5 minutes — without waiting for DexScreener indexing.
2. **Lifecycle Monitoring:** Tracks buys, sells, unique buyer/seller wallets, SOL volume, transaction/volume acceleration, bonding curve progress, and optional DexScreener enrichment across 30s, 60s, 2m, 3m, 5m, and shortlisted windows.
3. **Creator & Wallet Intelligence:** Analyses creator launch history, early selling, top-holder concentration, same-slot bundled buys, wash trading, and shared funding-source heuristics with explicit `LOW` / `MEDIUM` / `HIGH` confidence levels.
4. **Dedicated Risk Engine:** Classifies every token (`LOW RISK SIGNALS`, `MODERATE RISK SIGNALS`, `HIGH RISK SIGNALS`, `INSUFFICIENT DATA`) and enforces hard rejection overrides so missing critical risk data or creator dumps never pass.
5. **Transparent Opportunity Scoring (0–100):** Scores tokens across 7 configurable categories, awarding 0 points for unavailable data and providing full explanations.
6. **Telegram Alerts:** Sends formatted, deduplicated alerts for qualifying opportunities, paper trade entries/exits, and summaries.
7. **Multi-Strategy Paper Trading:** Automatically simulates `$5` positions from a `$100` virtual balance (max 5 open per strategy) across 4 independent exit strategies (`STRATEGY_A`, `STRATEGY_B`, `STRATEGY_C`, `STRATEGY_D`) using post-alert executable quotes with modeled slippage, price impact, and fees.
8. **Web Dashboard:** Dark trading-terminal React + TypeScript + Tailwind + Recharts dashboard with Overview, Live Discovery, Token Analysis, Paper Trading, Performance, Settings, and System Health views.

---

## Quick Start

### 1. Install
See [INSTALLATION.md](./INSTALLATION.md) for full OS-specific instructions.

```powershell
# Backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
Copy-Item .env.example .env

# Frontend
cd frontend
npm install
cd ..
```

### 2. Configure Free API Credentials & Telegram
See [API_CONFIGURATION.md](./API_CONFIGURATION.md) for step-by-step instructions to obtain:
- A free **Helius** Solana RPC/WebSocket key (`1,000,000 credits/month`, `10 RPS`) at [https://dev.helius.xyz/](https://dev.helius.xyz/).
- A free **Telegram Bot Token** from `@BotFather` and your `TELEGRAM_CHAT_ID`.
- **DexScreener** requires no API key.

### 3. Start the Scanner & Local API

```powershell
# Run both live Pump.fun scanner + local FastAPI backend (http://127.0.0.1:8000)
.\.venv\Scripts\python.exe -m backend.main

# Or run API only (without opening a live WebSocket stream)
.\.venv\Scripts\python.exe -m backend.main --api-only

# Or run headless scanner only
.\.venv\Scripts\python.exe -m backend.main --scanner-only
```

### 4. Start the Web Dashboard

```powershell
cd frontend
npm run dev
```
Open [http://localhost:5173](http://localhost:5173) in your browser.

---

## Inspecting Paper Trades & Interpreting Opportunity Scores

- **Paper Trades:** Open the **Paper Trading** and **Performance** tabs in the dashboard (or query `GET http://127.0.0.1:8000/api/paper-trades` and `GET http://127.0.0.1:8000/api/performance`). All positions are stored permanently in SQLite (`data/ayolyn.db` -> `paper_trades` and `trade_observations`).
- **Opportunity Scores (0–100):**
  - `0–49`: **IGNORE** (or hard-rejected by Risk Engine)
  - `50–69`: **WATCHLIST** (continued monitoring, no paper trade)
  - `70–84`: **OPPORTUNITY ALERT** (qualifies for Telegram alert + paper trade)
  - `85–100`: **HIGH-PRIORITY REVIEW** (highest-tier alert + paper trade)
- Scores are research screening signals, **not guarantees of profit or safety**.

---

## Documentation Index

- [INSTALLATION.md](./INSTALLATION.md) — Environment setup and startup commands
- [DATA_SOURCES.md](./DATA_SOURCES.md) — Verified Pump.fun program ID, Anchor events, Helius & DexScreener limits
- [ARCHITECTURE.md](./ARCHITECTURE.md) — System design, modules, and 14-table SQLite schema
- [TRADING_LOGIC.md](./TRADING_LOGIC.md) — Paper trading execution model, slippage/fees, and Strategies A–D
- [RISK_MODEL.md](./RISK_MODEL.md) — Risk classifications, hard rejections, and wallet clustering heuristics
- [API_CONFIGURATION.md](./API_CONFIGURATION.md) — Obtaining free Helius & Telegram credentials
- [TESTING.md](./TESTING.md) — Running unit and integration tests
