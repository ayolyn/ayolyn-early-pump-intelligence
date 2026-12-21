"""Phase 5 tests: Opportunity scoring engine, unavailable data 0-point rule, and risk override."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.config import ScoringWeights
from backend.intelligence.wallet_analyzer import WalletIntelligenceReport
from backend.monitoring.token_monitor import TokenMetricsSnapshot
from backend.risk.risk_engine import RISK_HIGH, RISK_LOW, RiskEvaluation
from backend.scoring.opportunity_scorer import (
    CLASS_HIGH_PRIORITY,
    CLASS_IGNORE,
    CLASS_OPPORTUNITY,
    OpportunityScorer,
)
from tests.fixtures.pump_events import make_pubkey


def _strong_metrics(mint: str) -> TokenMetricsSnapshot:
    return TokenMetricsSnapshot(
        mint=mint,
        observed_at=datetime.now(timezone.utc),
        window_label="2m",
        token_age_seconds=90.0,
        total_buys=40,
        total_sells=8,
        unique_buyers=35,
        unique_sellers=7,
        sol_spent=30.0,
        sol_received=3.0,
        tx_frequency_per_min=32.0,
        buy_sell_ratio=5.0,
        tx_acceleration=12.0,
        new_buyer_growth_rate=15.0,
        volume_acceleration=15.0,
        rolling_1m_buys=25,
        rolling_1m_sol_volume=18.0,
        selling_pressure_ratio=0.09,
        price_sol=0.00005,
        price_usd=0.0075,
        market_cap_usd=75_000.0,
        bonding_curve_progress_pct=35.0,
        virtual_sol_reserves=60.0,
        real_sol_reserves=30.0,
        exit_liquidity_usd=5500.0,
        graduated=False,
        total_supply=1_000_000_000.0,
        price_source="pump_bonding_curve_event",
    )


def _clean_wallet(mint: str) -> WalletIntelligenceReport:
    return WalletIntelligenceReport(
        mint=mint,
        creator_wallet=make_pubkey(81),
        creator_previous_launches=1,
        creator_early_dump_count=0,
        creator_sold_current_token=False,
        creator_holding_pct=4.5,
        top1_holder_pct=6.0,
        top5_holder_pct=15.0,
        top10_holder_pct=22.0,
        holder_data_available=True,
        unique_early_buyers=35,
        repeat_buyer_ratio=0.1,
    )


def test_high_priority_scoring_and_breakdown():
    mint = make_pubkey(80)
    scorer = OpportunityScorer(ScoringWeights())
    risk = RiskEvaluation(mint=mint, classification=RISK_LOW, hard_rejected=False)
    ev = scorer.score(_strong_metrics(mint), _clean_wallet(mint), risk, social_signals_count=3)
    assert ev.total_score >= 85.0
    assert ev.classification == CLASS_HIGH_PRIORITY
    assert ev.overridden_by_risk is False
    assert len(ev.breakdown) == 7


def test_unavailable_fields_get_zero_points():
    mint = make_pubkey(82)
    scorer = OpportunityScorer(ScoringWeights())
    metrics = _strong_metrics(mint)
    metrics.exit_liquidity_usd = None
    wallet = _clean_wallet(mint)
    wallet.holder_data_available = False
    wallet.top10_holder_pct = None
    wallet.creator_holding_pct = None
    risk = RiskEvaluation(mint=mint, classification=RISK_LOW, hard_rejected=False)

    ev = scorer.score(metrics, wallet, risk, social_signals_count=None)
    by_name = {c.name: c.score for c in ev.breakdown}
    assert by_name["holder_distribution"] == 0.0
    assert by_name["creator_wallet_history"] == 0.0
    assert by_name["liquidity_exit_conditions"] == 0.0
    assert by_name["organic_community_activity"] == 0.0
    assert ev.total_score < 60.0


def test_hard_risk_rejection_overrides_opportunity_score():
    mint = make_pubkey(83)
    scorer = OpportunityScorer(ScoringWeights())
    risk = RiskEvaluation(
        mint=mint,
        classification=RISK_HIGH,
        hard_rejected=True,
        hard_rejection_reasons=["Creator sold tokens during early launch window"],
    )
    ev = scorer.score(_strong_metrics(mint), _clean_wallet(mint), risk, social_signals_count=3)
    assert ev.raw_score_before_risk >= 85.0
    assert ev.overridden_by_risk is True
    assert ev.classification == CLASS_IGNORE
    assert ev.total_score <= 49.0
    assert "RISK OVERRIDE" in ev.explanation
