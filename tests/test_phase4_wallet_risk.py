"""Phase 4 tests: wallet concentration, cluster heuristics, and risk rejection rules."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.clients.solana_rpc import SolanaRPCClient
from backend.intelligence.wallet_analyzer import WalletAnalyzer
from backend.monitoring.token_monitor import TokenMetricsSnapshot
from backend.risk.risk_engine import (
    RISK_HIGH,
    RISK_INSUFFICIENT,
    RISK_LOW,
    RiskEngine,
)
from tests.fixtures.pump_events import make_pubkey


def _sample_metrics(mint: str, **overrides) -> TokenMetricsSnapshot:
    base = dict(
        mint=mint,
        observed_at=datetime.now(timezone.utc),
        window_label="60s",
        token_age_seconds=60.0,
        total_buys=25,
        total_sells=5,
        unique_buyers=22,
        unique_sellers=5,
        sol_spent=18.0,
        sol_received=2.5,
        tx_frequency_per_min=30.0,
        buy_sell_ratio=5.0,
        tx_acceleration=10.0,
        new_buyer_growth_rate=15.0,
        volume_acceleration=12.0,
        rolling_1m_buys=25,
        rolling_1m_sol_volume=20.5,
        selling_pressure_ratio=0.12,
        price_sol=0.00004,
        price_usd=0.006,
        market_cap_usd=60_000.0,
        bonding_curve_progress_pct=20.0,
        virtual_sol_reserves=45.0,
        real_sol_reserves=15.0,
        exit_liquidity_usd=2500.0,
        graduated=False,
        total_supply=1_000_000_000.0,
        price_source="pump_bonding_curve_event",
    )
    base.update(overrides)
    return TokenMetricsSnapshot(**base)


@pytest.mark.asyncio
async def test_wallet_concentration_and_same_slot_cluster_hard_reject(db_repo):
    mint = make_pubkey(40)
    creator = make_pubkey(41)
    now = datetime.now(timezone.utc)

    await db_repo.create_token_if_not_exists(
        mint=mint, name="BundleCoin", symbol="BND", uri=None,
        bonding_curve=make_pubkey(42), creator_wallet=creator,
        creation_signature="SigBndCreate", creation_slot=500_000_000,
        created_at=now, discovered_at=now, discovery_age_seconds=1.0,
    )
    # 5 distinct wallets buying in identical slot -> HIGH confidence bundle cluster
    for i in range(5):
        await db_repo.add_transaction_if_not_exists(
            signature=f"SigBundle{i}", mint=mint, slot=500_000_001,
            tx_timestamp=now + timedelta(seconds=1), side="buy",
            wallet=make_pubkey(50 + i), sol_amount=1.0, token_amount=5_000_000.0,
        )

    await db_repo.add_holder_snapshot(
        mint=mint, top1_holder_pct=12.0, top5_holder_pct=35.0,
        top10_holder_pct=42.0, creator_holding_pct=5.0, data_status="available",
    )

    rpc = SolanaRPCClient("http://localhost:9999")
    analyzer = WalletAnalyzer(db_repo, rpc)
    intel = await analyzer.analyze_token_wallets(mint, creator, fetch_holders_via_rpc=False)
    assert intel.highest_cluster_confidence == "HIGH"
    assert intel.bundled_buy_count == 5

    risk = await RiskEngine().evaluate_and_persist(db_repo, _sample_metrics(mint), intel)
    assert risk.classification == RISK_HIGH
    assert risk.hard_rejected is True
    await rpc.close()


@pytest.mark.asyncio
async def test_missing_holder_data_cannot_auto_pass(db_repo):
    mint = make_pubkey(60)
    creator = make_pubkey(61)
    now = datetime.now(timezone.utc)
    await db_repo.create_token_if_not_exists(
        mint=mint, name="NoHolders", symbol="NOH", uri=None,
        bonding_curve=make_pubkey(62), creator_wallet=creator,
        creation_signature="SigNoH", creation_slot=500_000_010,
        created_at=now, discovered_at=now, discovery_age_seconds=1.0,
    )
    rpc = SolanaRPCClient("http://localhost:9999")
    intel = await WalletAnalyzer(db_repo, rpc).analyze_token_wallets(mint, creator)
    risk = RiskEngine().evaluate(_sample_metrics(mint), intel)
    assert risk.classification == RISK_INSUFFICIENT
    assert risk.hard_rejected is True
    await rpc.close()


@pytest.mark.asyncio
async def test_clean_token_gets_low_risk_signals(db_repo):
    mint = make_pubkey(70)
    creator = make_pubkey(71)
    now = datetime.now(timezone.utc)
    await db_repo.create_token_if_not_exists(
        mint=mint, name="CleanCoin", symbol="CLN", uri=None,
        bonding_curve=make_pubkey(72), creator_wallet=creator,
        creation_signature="SigCln", creation_slot=500_000_020,
        created_at=now, discovered_at=now, discovery_age_seconds=1.0,
    )
    await db_repo.add_holder_snapshot(
        mint=mint, top1_holder_pct=6.0, top5_holder_pct=18.0,
        top10_holder_pct=28.0, creator_holding_pct=4.0, data_status="available",
    )
    rpc = SolanaRPCClient("http://localhost:9999")
    intel = await WalletAnalyzer(db_repo, rpc).analyze_token_wallets(mint, creator)
    risk = RiskEngine().evaluate(_sample_metrics(mint), intel)
    assert risk.classification == RISK_LOW
    assert risk.hard_rejected is False
    await rpc.close()
