# DATA SOURCES & VALIDATION

This document records all verified data sources, endpoints, on-chain program identifiers, authentication requirements, free-tier restrictions, rate limits, and known limitations for **AYOLYN EARLY PUMP INTELLIGENCE**.

No program IDs, endpoints, discriminators, or schemas are invented. When a data source is unavailable or unconfigured, the system explicitly stores `NULL` / `"unavailable"` rather than fabricating values.

---

## 1. Pump.fun On-Chain Program (Solana Mainnet)

- **Data source:** Solana Mainnet via Helius RPC / WebSocket (primary) or public Solana RPC (fallback).
- **Authoritative Program ID:** `6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P`
- **Associated Verified Programs:**
  - PumpSwap AMM (post-graduation): `pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA`
  - Pump.fun Global State PDA: `4wTV1YmiEkRvAtNtsSGPtUrqRYQMe5SKy2uB4Jjaxnjf`
  - Metaplex Token Metadata Program: `metaqbxxUerdq28cj1RbAWkYQm3ybzjb6a8bt518x1s`
- **Anchor Instruction Discriminators (verified `sha256("global:<name>")[:8]`):**
  - `create`: `[24, 30, 200, 40, 5, 28, 7, 119]`
  - `create_v2`: `[214, 144, 76, 236, 95, 139, 49, 180]`
  - `buy`: `sha256("global:buy")[:8]`
  - `sell`: `sha256("global:sell")[:8]`
- **Anchor Event Discriminators (verified `sha256("event:<Name>")[:8]`):**
  - `CreateEvent`: emitted in `Program data:` logs or Anchor CPI self-log (`[228, 69, 165, 46, 81, 203, 154, 29]` prefix). Fields: `name` (String), `symbol` (String), `uri` (String), `mint` (Pubkey), `bonding_curve` (Pubkey), `user` (Pubkey).
  - `TradeEvent`: emitted on every bonding curve buy/sell. Fields: `mint` (Pubkey), `sol_amount` (u64), `token_amount` (u64), `is_buy` (bool), `user` (Pubkey), `timestamp` (i64), `virtual_sol_reserves` (u64), `virtual_token_reserves` (u64), `real_sol_reserves` (u64), `real_token_reserves` (u64).
  - `CompleteEvent`: emitted upon bonding curve graduation.
- **BondingCurve Account Layout (Borsh, verified `sha256("account:BondingCurve")[:8]` = `[0x17, 0xb7, 0xf8, 0x37, 0x60, 0xd8, 0xac, 0x60]`):**
  - `discriminator`: 8 bytes
  - `virtual_token_reserves`: `u64` (8 bytes)
  - `virtual_sol_reserves`: `u64` (8 bytes)
  - `real_token_reserves`: `u64` (8 bytes)
  - `real_sol_reserves`: `u64` (8 bytes)
  - `token_total_supply`: `u64` (8 bytes, typically `1_000_000_000 * 10^6`)
  - `complete`: `bool` (1 byte)
  - Optional trailing fields in newer program versions (e.g., `creator` Pubkey 32 bytes) are handled gracefully without failing deserialization.
- **Data Obtained Directly On-Chain:**
  - Token mint address, bonding curve PDA, creator wallet, transaction signature, slot, creation timestamp, token name/symbol/URI.
  - Real-time buy/sell trades (`TradeEvent`), SOL amounts, token amounts, trader wallet addresses, post-trade virtual & real reserves, and graduation status (`complete`).
  - Spot price in SOL derived directly from bonding curve virtual reserves: `price_sol = (virtual_sol_reserves / 1e9) / (virtual_token_reserves / 1e6)`.
  - Bonding curve progress derived from real reserves / graduation threshold (`~85 SOL` real reserves or `real_token_reserves` depletion from initial `793_100_000 * 10^6` tokens).
  - Largest token holders via `getTokenLargestAccounts`, total supply via `getTokenSupply`, and wallet transaction history via `getSignaturesForAddress`.
- **Known Limitations:**
  - `logsSubscribe` delivers program logs and signature/slot, not full parsed transaction accounts. When `Program data:` contains `CreateEvent` or `TradeEvent`, decoding requires zero extra RPC calls. When a transaction uses CPI-only logs or omits `Program data:`, a follow-up `getTransaction` RPC call is required.
  - Program upgrades can append fields to `CreateEvent`, `TradeEvent`, or `BondingCurve`; our Borsh parser reads the documented prefix fields safely and ignores unknown trailing bytes.

---

## 2. Helius Solana RPC & WebSocket

- **Data source:** Helius Solana Mainnet RPC & WebSocket.
- **Endpoints:**
  - HTTP JSON-RPC: `https://mainnet.helius-rpc.com/?api-key=<HELIUS_API_KEY>`
  - WebSocket: `wss://mainnet.helius-rpc.com/?api-key=<HELIUS_API_KEY>`
- **Subscription Method:** Standard Solana JSON-RPC `logsSubscribe` with filter `{"mentions": ["6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"]}` and commitment `"confirmed"`.
- **RPC Methods Used:**
  - `getTransaction` (JSON-parsed, `maxSupportedTransactionVersion: 0`)
  - `getAccountInfo` (`encoding: "base64"`) for `BondingCurve` PDA inspection
  - `getTokenLargestAccounts` for top-holder concentration
  - `getTokenSupply` for total supply verification
  - `getSignaturesForAddress` for creator history, funding-source inspection, and backfill
- **Authentication:** Free API key from [https://dev.helius.xyz/](https://dev.helius.xyz/) passed via `HELIUS_API_KEY` in `.env`.
- **Free-Tier Restrictions & Rate Limits:**
  - **1,000,000 credits/month**
  - **10 requests/second (RPS)** on standard RPC (configured default cap: `8.0 RPS` for safety headroom)
  - **Up to 5 concurrent WebSocket connections** (system uses 1 shared WebSocket connection)
  - **10-minute WebSocket inactivity timeout** (mitigated via 30-second client ping/pong heartbeats)
  - Paid extensions (`transactionSubscribe`, Yellowstone gRPC) are **not** used.
- **Free Alternative:** Public Solana RPC (`https://api.mainnet-beta.solana.com` / `wss://api.mainnet-beta.solana.com`) — no key required, but heavily rate-limited and prone to 429 errors under Pump.fun volume.

---

## 3. DexScreener Public REST API

- **Data source:** DexScreener Public API (external market indexing).
- **Base URL:** `https://api.dexscreener.com`
- **Endpoints Used:**
  - `GET /tokens/v1/solana/{tokenAddresses}` — fetch DEX pairs, USD price, liquidity, FDV/market cap, and rolling volumes for one or up to 30 comma-separated token mints.
  - `GET /latest/dex/pairs/solana/{pairAddresses}` — fetch specific pair snapshots (also used for SOL/USDC reference price via Raydium/Orca SOL-USDC pool `58oQChx4yWmvKdwLLZzBi4ChoCc2fqCUWBkwMihLYQo2`).
- **Authentication:** None required (free public API).
- **Rate Limits:**
  - `300 requests/minute` for `/tokens/v1/...` and `/latest/dex/pairs/...` (configured default cap: `240 req/min`).
  - `60 requests/minute` for `/token-profiles/...` (not required for core discovery).
- **Data Obtained:**
  - Post-graduation or indexed pair USD price, liquidity (USD), market cap / FDV, 5m/1h/24h volumes, pair URL, DEX ID.
  - Live SOL/USD reference price for converting on-chain SOL bonding curve prices and market caps into USD.
- **Known Limitations:**
  - Newly launched Pump.fun tokens (0–5 minutes) often trade exclusively on the Pump.fun bonding curve before appearing on DexScreener. Therefore, **DexScreener is strictly secondary enrichment**, never the primary discovery source.
  - No historical OHLC candles or WebSocket price streaming; snapshot polling only.

---

## 4. Telegram Bot API

- **Data source:** Official Telegram Bot API.
- **Endpoint:** `https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/sendMessage`
- **Authentication:** Free bot token from `@BotFather` + target `TELEGRAM_CHAT_ID` stored in `.env`.
- **Rate Limits:** ~30 messages/second globally; 1 message/second per individual chat (20 messages/minute in groups). System enforces per-chat throttling and alert deduplication.
- **Known Limitations:** Requires user-supplied bot token and chat ID; when disabled or unconfigured, alerts are logged locally and stored in `telegram_alerts` with status `"skipped_unconfigured"`.

---

## 5. On-Chain vs. External Indexing Summary

| Metric / Field | Primary Source | Fallback / Enrichment | If Unavailable |
|---|---|---|---|
| New token launch (mint, creator, slot, sig) | On-chain `logsSubscribe` (`CreateEvent`) | `getTransaction` fallback | Not recorded |
| Buy/sell trades & unique wallets | On-chain `TradeEvent` logs | `getSignaturesForAddress` + `getTransaction` | `NULL` / `0` observed |
| Bonding curve reserves & progress | On-chain `TradeEvent` & `getAccountInfo` | None | `NULL` |
| Spot token price (SOL) | On-chain virtual reserves | DexScreener `priceNative` | `NULL` (trade unexecutable) |
| SOL/USD & Token Price (USD) | DexScreener SOL/USDC pair | DexScreener token pair | `NULL` (USD fields unavailable) |
| Market Cap & Exit Liquidity | On-chain reserves × SOL/USD | DexScreener `marketCap` / `liquidity.usd` | `NULL` |
| Top-10 Holder Concentration | On-chain `getTokenLargestAccounts` + `getTokenSupply` | None | `NULL` (triggers risk caution) |
| Creator Launch History & Funding Source | On-chain `getSignaturesForAddress` + `getTransaction` + local SQLite | None | `NULL` / `"unavailable"` |
| Organic Community / Social Activity | Off-chain metadata URI (Twitter/Telegram/Website presence) | DexScreener pair info socials | `0` points awarded (never fabricated) |
