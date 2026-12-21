"""Phase 2 tests: Pump.fun event decoding, launch detection, age calculation, and WS reconnect."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from backend.clients.solana_rpc import SolanaRPCClient
from backend.discovery.launch_detector import LaunchDetector, calculate_token_age_seconds
from backend.discovery.pump_parser import (
    decode_bonding_curve_account,
    parse_program_logs,
)
from tests.fixtures.pump_events import (
    build_bonding_curve_account_b64,
    build_create_event_b64,
    build_trade_event_b64,
    make_pubkey,
)


def test_token_age_calculation():
    now = datetime(2026, 6, 1, 12, 5, 0, tzinfo=timezone.utc)
    created = now - timedelta(seconds=95)
    assert calculate_token_age_seconds(created, now) == 95.0
    # Negative clock skew clamped to 0
    future = now + timedelta(seconds=10)
    assert calculate_token_age_seconds(future, now) == 0.0


def test_parse_create_and_trade_events_and_bonding_curve():
    mint = make_pubkey(1)
    curve = make_pubkey(2)
    creator = make_pubkey(3)
    buyer = make_pubkey(4)

    create_b64 = build_create_event_b64(
        name="Ayolyn Test",
        symbol="AYO",
        uri="https://ipfs.io/ipfs/QmTest",
        mint=mint,
        bonding_curve=curve,
        creator=creator,
    )
    trade_b64 = build_trade_event_b64(
        mint=mint,
        sol_amount=1.25,
        token_amount=35_000_000.0,
        is_buy=True,
        user=buyer,
        timestamp=1_750_000_000,
        virtual_sol_reserves=31.25,
        virtual_token_reserves=1_000_000_000.0,
        real_sol_reserves=1.25,
        real_token_reserves=758_100_000.0,
    )

    logs = [
        "Program 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P invoke [1]",
        "Program log: Instruction: Create",
        f"Program data: {create_b64}",
        f"Program data: {trade_b64}",
        "Program 6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P success",
    ]
    parsed = parse_program_logs(logs, signature="SigCreateTrade1", slot=310_000_000)
    assert len(parsed["creates"]) == 1
    assert len(parsed["trades"]) == 1
    assert parsed["needs_tx_fetch"] is False

    ce = parsed["creates"][0]
    assert ce.mint == mint
    assert ce.bonding_curve == curve
    assert ce.creator_wallet == creator
    assert ce.name == "Ayolyn Test"
    assert ce.symbol == "AYO"

    te = parsed["trades"][0]
    assert te.mint == mint
    assert te.wallet == buyer
    assert te.is_buy is True
    assert abs(te.sol_amount - 1.25) < 1e-6
    assert te.price_sol is not None and te.price_sol > 0

    bc_b64 = build_bonding_curve_account_b64(real_sol_reserves=21.25, real_token_reserves=594_825_000.0)
    bc = decode_bonding_curve_account(bc_b64)
    assert bc is not None
    assert bc.complete is False
    assert bc.bonding_curve_progress_pct == pytest.approx(25.0, abs=0.2)


@pytest.mark.asyncio
async def test_launch_detector_deduplication_and_ws_reconnect(db_repo):
    mint = make_pubkey(10)
    curve = make_pubkey(11)
    creator = make_pubkey(12)
    create_b64 = build_create_event_b64(
        name="FreshCoin",
        symbol="FRESH",
        uri="https://arweave.net/abc",
        mint=mint,
        bonding_curve=curve,
        creator=creator,
    )
    notif = {
        "jsonrpc": "2.0",
        "method": "logsNotification",
        "params": {
            "result": {
                "context": {"slot": 320_000_000},
                "value": {
                    "signature": "SigLaunchUnique1",
                    "err": None,
                    "logs": [f"Program data: {create_b64}"],
                },
            }
        },
    }

    rpc = SolanaRPCClient("http://localhost:9999")
    received_creates = []

    async def on_create(ev):
        received_creates.append(ev)

    detector = LaunchDetector(
        "wss://example.invalid/?api-key=secret",
        rpc,
        db_repo,
        on_create=on_create,
    )
    assert "secret" not in detector.health.ws_url_masked

    await detector.process_log_notification(notif)
    # Duplicate notification with same signature and different signature same mint
    await detector.process_log_notification(notif)
    notif2 = json.loads(json.dumps(notif))
    notif2["params"]["result"]["value"]["signature"] = "SigLaunchDupMint2"
    await detector.process_log_notification(notif2)

    assert len(received_creates) == 1
    assert await db_repo.count_tokens() == 1

    # Test WebSocket reconnection after simulated drop
    attempts = {"count": 0}

    class FakeWS:
        async def __aenter__(self):
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise ConnectionError("Simulated drop")
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def send(self, _msg):
            return None

        async def recv(self):
            detector.stop()
            return json.dumps({"jsonrpc": "2.0", "result": 1, "id": 1})

        async def ping(self):
            fut = asyncio.get_running_loop().create_future()
            fut.set_result(None)
            return fut

    def fake_connect(*_args, **_kwargs):
        return FakeWS()

    await asyncio.wait_for(detector.run_forever(connect_fn=fake_connect), timeout=5.0)
    assert attempts["count"] >= 2
    assert detector.health.reconnect_count >= 1
    await rpc.close()
