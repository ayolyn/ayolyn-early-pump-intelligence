"""Phase 3 tests: live transaction monitoring, buy/sell classification, unique buyer counting, and momentum."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.clients.dexscreener import DexScreenerClient
from backend.clients.sol_price import SolPriceProvider
from backend.clients.solana_rpc import SolanaRPCClient
from backend.discovery.pump_parser import ParsedTradeEvent
from backend.monitoring.token_monitor import TokenMonitor
from tests.fixtures.pump_events import make_pubkey


@pytest.mark.asyncio
async def test_monitoring_buy_sell_unique_buyers_and_momentum(db_repo):
    mint = make_pubkey(20)
    creator = make_pubkey(21)
    curve = make_pubkey(22)
    created = datetime.now(timezone.utc) - timedelta(seconds=65)

    await db_repo.create_token_if_not_exists(
        mint=mint,
        name="MonToken",
        symbol="MON",
        uri=None,
        bonding_curve=curve,
        creator_wallet=creator,
        creation_signature="SigMonCreate",
        creation_slot=400_000_000,
        created_at=created,
        discovered_at=created,
        discovery_age_seconds=1.0,
    )

    rpc = SolanaRPCClient("http://localhost:9999")
    dex = DexScreenerClient("http://localhost:9999")
    sol_price = SolPriceProvider(dex)
    monitor = TokenMonitor(db_repo, rpc, dex, sol_price)
    monitor.register_token(mint=mint, creator_wallet=creator, bonding_curve=curve, created_at=created)

    buyer_a = make_pubkey(30)
    buyer_b = make_pubkey(31)

    # Buyer A buys twice (must count as 1 unique buyer, 2 buys!), Buyer B buys once, Buyer A sells once
    events = [
        ParsedTradeEvent(
            mint=mint, wallet=buyer_a, is_buy=True, sol_amount=1.0, token_amount=10_000_000.0,
            virtual_sol_reserves=31.0, virtual_token_reserves=990_000_000.0,
            real_sol_reserves=1.0, real_token_reserves=783_100_000.0,
            price_sol=31.0 / 990_000_000.0, bonding_curve_progress_pct=1.26,
            signature="SigT1", slot=400_000_001, timestamp=created + timedelta(seconds=10),
        ),
        ParsedTradeEvent(
            mint=mint, wallet=buyer_a, is_buy=True, sol_amount=0.5, token_amount=5_000_000.0,
            virtual_sol_reserves=31.5, virtual_token_reserves=985_000_000.0,
            real_sol_reserves=1.5, real_token_reserves=778_100_000.0,
            price_sol=31.5 / 985_000_000.0, bonding_curve_progress_pct=1.89,
            signature="SigT2", slot=400_000_002, timestamp=created + timedelta(seconds=20),
        ),
        ParsedTradeEvent(
            mint=mint, wallet=buyer_b, is_buy=True, sol_amount=2.0, token_amount=18_000_000.0,
            virtual_sol_reserves=33.5, virtual_token_reserves=967_000_000.0,
            real_sol_reserves=3.5, real_token_reserves=760_100_000.0,
            price_sol=33.5 / 967_000_000.0, bonding_curve_progress_pct=4.16,
            signature="SigT3", slot=400_000_003, timestamp=created + timedelta(seconds=35),
        ),
        ParsedTradeEvent(
            mint=mint, wallet=buyer_a, is_buy=False, sol_amount=0.4, token_amount=4_000_000.0,
            virtual_sol_reserves=33.1, virtual_token_reserves=971_000_000.0,
            real_sol_reserves=3.1, real_token_reserves=764_100_000.0,
            price_sol=33.1 / 971_000_000.0, bonding_curve_progress_pct=3.66,
            signature="SigT4", slot=400_000_004, timestamp=created + timedelta(seconds=50),
        ),
    ]
    for ev in events:
        await monitor.ingest_trade(ev)

    snap = await monitor.capture_observation(mint, now=created + timedelta(seconds=65), fetch_external=False)
    assert snap is not None
    assert snap.total_buys == 3
    assert snap.total_sells == 1
    assert snap.unique_buyers == 2  # Repeated buyer A NOT double counted
    assert snap.unique_sellers == 1
    assert snap.sol_spent == pytest.approx(3.5, abs=1e-6)
    assert snap.sol_received == pytest.approx(0.4, abs=1e-6)
    assert snap.buy_sell_ratio == pytest.approx(3.0, abs=1e-4)
    # Without external SOL/USD feed, USD metrics must be explicit None (never fabricated)
    assert snap.price_sol is not None
    assert snap.price_usd is None
    assert snap.market_cap_usd is None

    saved = await db_repo.get_token_observations(mint)
    assert len(saved) == 1
    await rpc.close()
    await dex.close()
