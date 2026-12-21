# API & CREDENTIAL CONFIGURATION ($0 FREE TIER)

All secrets live strictly in `.env` (git-ignored) and are never exposed to the frontend.

## 1. Helius Solana RPC & WebSocket (Free Tier)
1. Sign up for a free account at [https://dev.helius.xyz/](https://dev.helius.xyz/).
2. Create a new project and copy your **Mainnet API Key**.
3. Update `.env`:
   ```env
   HELIUS_API_KEY=your_actual_key
   SOLANA_RPC_URL=https://mainnet.helius-rpc.com/?api-key=your_actual_key
   SOLANA_WS_URL=wss://mainnet.helius-rpc.com/?api-key=your_actual_key
   ```
4. **Free-Tier Limits:** `1,000,000 credits/month`, `10 RPS` (system caps at `8.0 RPS`), `5 concurrent WebSocket connections` (system uses `1`), `10-minute inactivity timeout` (system sends 30s pings).
5. **Without Helius:** The system falls back to `https://api.mainnet-beta.solana.com`, which is heavily rate-limited and not recommended for continuous Pump.fun scanning.

## 2. DexScreener Public API (Free, No Key Required)
- Default `DEXSCREENER_BASE_URL=https://api.dexscreener.com` works out of the box.
- Rate limit: `300 req/min` (system caps at `240 req/min`).

## 3. Telegram Bot API (Free)
1. Message `@BotFather` on Telegram and run `/newbot`.
2. Copy the HTTP API token into `TELEGRAM_BOT_TOKEN` in `.env`.
3. Send a message to your new bot, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` in your browser to find your `chat.id`.
4. Set in `.env`:
   ```env
   TELEGRAM_ENABLED=true
   TELEGRAM_BOT_TOKEN=your_bot_token
   TELEGRAM_CHAT_ID=your_chat_id
   ```
5. When `TELEGRAM_ENABLED=false` or credentials are omitted, alerts are still formatted, deduplicated, and stored in SQLite (`telegram_alerts` with status `skipped_unconfigured`).
