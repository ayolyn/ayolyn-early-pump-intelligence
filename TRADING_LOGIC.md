# PAPER TRADING & SCORING LOGIC

## 1. Strict Paper-Trading-Only Guarantee
- Virtual starting balance: **$100.00** (configurable)
- Simulated position size: **$5.00** per entry
- Maximum concurrent open positions: **5** per strategy
- Real funds spent: **$0.00**
- No wallet private keys, no transaction signing, no live execution.

## 2. Realistic Execution Model
- **Post-Alert Entry Rule:** Simulated entries are strictly rejected if the quote timestamp precedes `alert_timestamp`. Launch prices are never backfilled.
- **Cost Modeling (Entry & Exit):**
  - **Trading Fee:** `notional * (fee_bps / 10_000)` (default `100 bps` = 1.0% Pump.fun protocol fee).
  - **Base Slippage:** `slippage_bps / 10_000` (default `150 bps` = 1.5%).
  - **Liquidity Price Impact:** `min(0.25, price_impact_coeff * (notional / exit_liquidity_usd))` (conservative `1%` fallback when pool depth is unavailable).
  - Buys execute at `quote * (1 + slippage + impact)`; sells execute at `quote * (1 - slippage - impact)`.
- **Unverifiable Exit Handling:** If a time-based exit is reached and no reliable executable quote is available, the trade is marked `unverifiable_exit` rather than assuming it could have been sold.

## 3. Four Independent Exit Strategies
Every qualifying opportunity signal opens independent simulated positions across all four strategies so they can be compared head-to-head:
- **STRATEGY_A:** Fixed Stop-Loss `-20%` / Take-Profit `+40%`.
- **STRATEGY_B:** Trailing Profit activated once price reaches `+20%`, exiting on a configurable drawdown from peak (default `12%`), with a hard stop-loss (`-25%`).
- **STRATEGY_C:** Fixed time-based exit after `15 minutes`.
- **STRATEGY_D:** Maximum holding period exit after `60 minutes`.

## 4. Opportunity Scoring Engine (100 Points)
Default configurable weights:
- Trading volume & acceleration: `20` pts (discounted when wash trading or high repeat-wallet ratios are detected)
- Unique buyer growth: `20` pts
- Buy/sell activity: `15` pts
- Holder distribution: `15` pts (`0` pts if holder snapshot unavailable)
- Creator wallet history: `10` pts (`0` pts if creator dumped or holdings unavailable)
- Liquidity & exit conditions: `10` pts (`0` pts if exit liquidity unavailable)
- Organic community activity: `10` pts (`0` pts if verified metadata social links unavailable)

**Classifications:** `0–49 IGNORE`, `50–69 WATCHLIST`, `70–84 OPPORTUNITY ALERT`, `85–100 HIGH-PRIORITY REVIEW`. Any hard risk rejection overrides the score to `IGNORE` (`<= 49`).
