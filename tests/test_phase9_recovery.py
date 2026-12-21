"""Phase 9 tests: error isolation, invalid API response handling, and state persistence across restarts."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.clients.dexscreener import DexScreenerClient
from backend.config import Settings
from backend.db.database import create_engine_and_sessionmaker
from backend.db.migrations import run_migrations
from backend.db.repository import Repository
from backend.orchestrator import AyolynOrchestrator
from tests.fixtures.pump_events import make_pubkey


@pytest.mark.asyncio
async def test_dexscreener_handles_invalid_response_gracefully():
    client = DexScreenerClient("http://127.0.0.1:1")  # unreachable port
    pairs = await client.get_token_pairs(make_pubkey(130))
    assert pairs == []
    assert client.error_count >= 1
    await client.close()


@pytest.mark.asyncio
async def test_state_persists_across_engine_restart(tmp_path):
    db_file = tmp_path / "persist_test.db"
    db_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"

    # First run: insert token and setting
    eng1, sf1 = create_engine_and_sessionmaker(db_url)
    await run_migrations(eng1, sf1)
    repo1 = Repository(sf1)
    mint = make_pubkey(140)
    now = datetime.now(timezone.utc)
    await repo1.create_token_if_not_exists(
        mint=mint, name="PersistCoin", symbol="PST", uri=None,
        bonding_curve=make_pubkey(141), creator_wallet=make_pubkey(142),
        creation_signature="SigPersist1", creation_slot=800_000_000,
        created_at=now, discovered_at=now, discovery_age_seconds=1.0,
    )
    await repo1.set_setting("score_opportunity_threshold", 77.0)
    await eng1.dispose()

    # Second run: verify data and settings survived restart
    eng2, sf2 = create_engine_and_sessionmaker(db_url)
    await run_migrations(eng2, sf2)
    repo2 = Repository(sf2)
    tok = await repo2.get_token(mint)
    assert tok is not None and tok.symbol == "PST"

    orch = AyolynOrchestrator(Settings(), repo2)
    await orch.apply_saved_settings()
    assert orch.scorer.opportunity_threshold == 77.0
    await orch.stop()
    await eng2.dispose()
