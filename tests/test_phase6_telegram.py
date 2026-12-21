"""Phase 6 tests: Telegram alert formatting and per-(mint, category) deduplication."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.alerts.telegram_alerts import (
    TelegramAlertService,
    format_opportunity_alert,
)
from backend.clients.telegram_client import TelegramClient
from backend.intelligence.wallet_analyzer import WalletIntelligenceReport
from backend.monitoring.token_monitor import TokenMetricsSnapshot
from backend.risk.risk_engine import RISK_LOW, RiskEvaluation
from backend.scoring.opportunity_scorer import CLASS_OPPORTUNITY, OpportunityEvaluation
from tests.fixtures.pump_events import make_pubkey


@pytest.mark.asyncio
async def test_telegram_formatting_and_deduplication(db_repo):
    mint = make_pubkey(90)
    creator = make_pubkey(91)
    now = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)

    metrics = TokenMetricsSnapshot(
        mint=mint, observed_at=now, window_label="2m", token_age_seconds=95.0,
        total_buys=24, total_sells=4, unique_buyers=20, unique_sellers=4,
        sol_spent=15.0, sol_received=2.0, tx_frequency_per_min=17.6, buy_sell_ratio=6.0,
        tx_acceleration=5.0, new_buyer_growth_rate=10.0, volume_acceleration=8.0,
        rolling_1m_buys=15, rolling_1m_sol_volume=10.0, selling_pressure_ratio=0.11,
        price_sol=0.00004, price_usd=0.006, market_cap_usd=60_000.0,
        bonding_curve_progress_pct=22.5, virtual_sol_reserves=45.0, real_sol_reserves=15.0,
        exit_liquidity_usd=2250.0, graduated=False, total_supply=1_000_000_000.0,
        price_source="pump_bonding_curve_event",
    )
    wallet = WalletIntelligenceReport(
        mint=mint, creator_wallet=creator, creator_previous_launches=0,
        creator_early_dump_count=0, creator_sold_current_token=False,
        creator_holding_pct=3.5, top1_holder_pct=5.0, top5_holder_pct=16.0,
        top10_holder_pct=24.0, holder_data_available=True, unique_early_buyers=20,
        repeat_buyer_ratio=0.1,
    )
    risk = RiskEvaluation(mint=mint, classification=RISK_LOW, hard_rejected=False)
    score = OpportunityEvaluation(
        mint=mint, total_score=78.5, raw_score_before_risk=78.5,
        classification=CLASS_OPPORTUNITY, overridden_by_risk=False,
        explanation="Strong unique buyer growth and clean holder distribution.",
    )

    msg = format_opportunity_alert(
        token_name="AlphaPump",
        ticker="APMP",
        mint=mint,
        metrics=metrics,
        wallet_intel=wallet,
        risk=risk,
        score=score,
        timestamp=now,
    )
    assert "🚨 EARLY PUMP OPPORTUNITY" in msg
    assert mint in msg
    assert "2026-06-01 12:00:00 UTC" in msg
    assert f"https://solscan.io/token/{mint}" in msg
    assert f"https://pump.fun/coin/{mint}" in msg
    assert "DYOR. This is automated research, not financial advice." in msg

    client = TelegramClient("", "", enabled=False)
    svc = TelegramAlertService(db_repo, client)
    st1 = await svc.send_deduplicated(mint=mint, category="opportunity", message_text=msg)
    st2 = await svc.send_deduplicated(mint=mint, category="opportunity", message_text=msg)
    assert st1 == "skipped_unconfigured"
    assert st2 is None  # Deduplicated!
    alerts = await db_repo.list_alerts()
    assert len(alerts) == 1
    await client.close()
