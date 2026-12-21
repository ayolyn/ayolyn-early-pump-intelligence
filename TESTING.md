# TESTING GUIDE

## Automated Unit & API Test Suite

Run all tests using the project virtual environment:

```powershell
.\.venv\Scripts\pytest.exe -v
```

### Coverage Map
- `tests/test_phase1_db_config.py` — Verified Pump.fun Anchor discriminators, default settings/secret redaction, 14-table SQLite migrations, duplicate token/transaction prevention.
- `tests/test_phase2_discovery.py` — Pump.fun `CreateEvent`, `TradeEvent`, and `BondingCurve` Borsh decoding, token age calculation, launch deduplication, and WebSocket automatic reconnection.
- `tests/test_phase3_monitoring.py` — Buy/sell classification, unique buyer counting (preventing double-counting repeat wallets), momentum metrics, and explicit `None` when USD feed is unavailable.
- `tests/test_phase4_wallet_risk.py` — Same-slot bundle detection, holder concentration, missing-data rejection (`INSUFFICIENT DATA`), and clean low-risk classification.
- `tests/test_phase5_scoring.py` — 100-point scoring breakdown, 0-point rule for unavailable data, and hard risk rejection override.
- `tests/test_phase6_telegram.py` — Exact alert formatting (mint, UTC timestamp, Solscan/Pump.fun links, DYOR footer) and per-`(mint, category)` deduplication.
- `tests/test_phase7_paper_trading.py` — Fee/slippage/price-impact math, post-alert entry enforcement, Strategies A (SL/TP), B (trailing), C (15m time exit), D (unverifiable exit handling), and performance analytics.
- `tests/test_phase8_api_analytics.py` — FastAPI `/api/overview`, `/api/tokens`, `/api/tokens/{mint}`, `/api/paper-trades`, `/api/performance`, `/api/settings`, and `/api/health`.

## Frontend Verification

```powershell
cd frontend
npm run build
```

## Live Integration Verification
When valid `HELIUS_API_KEY` credentials are configured in `.env`, run:
```powershell
.\.venv\Scripts\python.exe -m backend.main --scanner-only
```
and verify live `Detected Pump.fun launch:` entries in stdout / `logs/ayolyn.log` and in the **System Health** page of the dashboard.
