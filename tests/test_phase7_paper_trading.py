"""Phase 7 tests: Paper trading entries, fees/slippage, SL/TP, trailing, time exits, and unverifiable quotes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.config import StrategyConfig
from backend.trading.analytics import PerformanceAnalytics
from backend.trading.paper_engine import (
    ExecutableQuote,
    PaperTradingEngine,
    compute_execution_costs,
)
from tests.fixtures.pump_events import make_pubkey


def test_fee_and_slippage_and_price_impact_calculations():
    eff_buy, fee_buy, slip_buy = compute_execution_costs(
        quote_price_usd=0.01,
        notional_usd=5.0,
        side="buy",
        slippage_bps=150.0,
        fee_bps=100.0,
        price_impact_coeff=0.5,
        exit_liquidity_usd=2500.0,
    )
    assert fee_buy == pytest.approx(0.05, abs=1e-6)
    assert eff_buy > 0.01  # Adverse slippage + impact on buy
    assert slip_buy > 0

    eff_sell, fee_sell, _ = compute_execution_costs(
        quote_price_usd=0.01,
        notional_usd=5.0,
        side="sell",
        slippage_bps=150.0,
        fee_bps=100.0,
        price_impact_coeff=0.5,
        exit_liquidity_usd=2500.0,
    )
    assert fee_sell == pytest.approx(0.05, abs=1e-6)
    assert eff_sell < 0.01  # Adverse slippage + impact on sell


@pytest.mark.asyncio
async def test_paper_trading_strategies_a_b_c_d_and_post_alert_rule(db_repo):
    mint = make_pubkey(100)
    creator = make_pubkey(101)
    t0 = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
    await db_repo.create_token_if_not_exists(
        mint=mint, name="PaperCoin", symbol="PPR", uri=None,
        bonding_curve=make_pubkey(102), creator_wallet=creator,
        creation_signature="SigPaperCreate", creation_slot=600_000_000,
        created_at=t0 - timedelta(seconds=90), discovered_at=t0 - timedelta(seconds=88),
        discovery_age_seconds=2.0,
    )

    engine = PaperTradingEngine(
        db_repo,
        starting_balance_usd=100.0,
        position_size_usd=5.0,
        max_concurrent_positions=5,
        slippage_bps=100.0,
        fee_bps=100.0,
        price_impact_coeff=0.5,
        strategy_config=StrategyConfig(
            strategy_a_stop_loss_pct=-20.0,
            strategy_a_take_profit_pct=40.0,
            strategy_b_activation_pct=20.0,
            strategy_b_trailing_drawdown_pct=10.0,
            strategy_c_exit_minutes=15,
            strategy_d_max_hold_minutes=60,
        ),
    )

    # Reject quote BEFORE alert timestamp (never backfill launch price)
    early_quote = ExecutableQuote(price_usd=0.001, quoted_at=t0 - timedelta(seconds=10), data_source="pump")
    rejected = await engine.open_positions_for_signal(
        mint=mint, alert_timestamp=t0, quote=early_quote,
        token_age_seconds=90.0, opportunity_score=80.0, risk_classification="LOW RISK SIGNALS",
    )
    assert rejected == []

    # Valid post-alert quote opens all 4 independent strategies
    entry_quote = ExecutableQuote(
        price_usd=0.01, quoted_at=t0 + timedelta(seconds=2),
        data_source="pump_bonding_curve_event", exit_liquidity_usd=5000.0,
    )
    opened = await engine.open_positions_for_signal(
        mint=mint, alert_timestamp=t0, quote=entry_quote,
        token_age_seconds=92.0, opportunity_score=80.0, risk_classification="LOW RISK SIGNALS",
    )
    assert len(opened) == 4

    # +45% rally at +5m -> STRATEGY_A hits take-profit (+40%), STRATEGY_B activates trailing
    rally_quote = ExecutableQuote(
        price_usd=0.015, quoted_at=t0 + timedelta(minutes=5),
        data_source="pump_bonding_curve_event", exit_liquidity_usd=8000.0,
    )
    closed1 = await engine.evaluate_open_trades(mint, rally_quote, now=t0 + timedelta(minutes=5))
    assert any(t.strategy == "STRATEGY_A" and "Take-profit" in (t.exit_reason or "") for t in closed1)
    assert not any(t.strategy == "STRATEGY_B" for t in closed1)

    # Pullback 12% from peak ($0.015 -> $0.013) at +8m -> STRATEGY_B triggers trailing exit
    pullback_quote = ExecutableQuote(
        price_usd=0.013, quoted_at=t0 + timedelta(minutes=8),
        data_source="pump_bonding_curve_event", exit_liquidity_usd=7000.0,
    )
    closed2 = await engine.evaluate_open_trades(mint, pullback_quote, now=t0 + timedelta(minutes=8))
    assert len(closed2) == 1 and closed2[0].strategy == "STRATEGY_B"
    assert "Trailing-profit" in (closed2[0].exit_reason or "")

    # At +16m -> STRATEGY_C triggers 15m time exit
    t16_quote = ExecutableQuote(
        price_usd=0.011, quoted_at=t0 + timedelta(minutes=16),
        data_source="pump_bonding_curve_event", exit_liquidity_usd=6000.0,
    )
    closed3 = await engine.evaluate_open_trades(mint, t16_quote, now=t0 + timedelta(minutes=16))
    assert len(closed3) == 1 and closed3[0].strategy == "STRATEGY_C"

    # At +61m with NO reliable quote -> STRATEGY_D marked unverifiable_exit (never fabricated!)
    closed4 = await engine.evaluate_open_trades(mint, None, now=t0 + timedelta(minutes=61))
    assert len(closed4) == 1 and closed4[0].strategy == "STRATEGY_D"
    assert closed4[0].status == "unverifiable_exit"

    # Verify analytics report
    report = await PerformanceAnalytics(db_repo, starting_balance_usd=100.0).build_report("all_time")
    assert report["overall"]["closed_trades"] == 3
    assert report["overall"]["unverifiable_trades"] == 1
    assert report["best_strategy"] == "STRATEGY_A"


@pytest.mark.asyncio
async def test_stop_loss_trigger(db_repo):
    mint = make_pubkey(110)
    t0 = datetime(2026, 6, 1, 13, 0, 0, tzinfo=timezone.utc)
    await db_repo.create_token_if_not_exists(
        mint=mint, name="DropCoin", symbol="DRP", uri=None,
        bonding_curve=make_pubkey(112), creator_wallet=make_pubkey(111),
        creation_signature="SigDropCreate", creation_slot=600_000_100,
        created_at=t0 - timedelta(seconds=60), discovered_at=t0 - timedelta(seconds=59),
        discovery_age_seconds=1.0,
    )
    engine = PaperTradingEngine(db_repo)
    await engine.open_positions_for_signal(
        mint=mint,
        alert_timestamp=t0,
        quote=ExecutableQuote(price_usd=0.01, quoted_at=t0 + timedelta(seconds=1), data_source="pump", exit_liquidity_usd=5000.0),
        token_age_seconds=61.0,
        opportunity_score=75.0,
        risk_classification="MODERATE RISK SIGNALS",
        strategies=("STRATEGY_A",),
    )
    closed = await engine.evaluate_open_trades(
        mint,
        ExecutableQuote(price_usd=0.0075, quoted_at=t0 + timedelta(minutes=2), data_source="pump", exit_liquidity_usd=4000.0),
        now=t0 + timedelta(minutes=2),
    )
    assert len(closed) == 1
    assert "Stop-loss" in (closed[0].exit_reason or "")
    assert (closed[0].realised_pnl_usd or 0.0) < 0
