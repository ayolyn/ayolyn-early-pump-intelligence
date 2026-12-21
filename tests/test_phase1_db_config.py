"""Phase 1 tests: configuration, Anchor discriminators, SQLite migrations, and persistence."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from sqlalchemy import inspect

from backend.config import ScoringWeights, Settings
from backend.constants import (
    ACCOUNT_BONDING_CURVE_DISCRIMINATOR,
    IX_CREATE_DISCRIMINATOR,
    IX_CREATE_V2_DISCRIMINATOR,
    PUMP_FUN_PROGRAM_ID,
)
from backend.db.database import create_engine_and_sessionmaker
from backend.db.migrations import CURRENT_SCHEMA_VERSION, run_migrations


def test_verified_pump_constants():
    assert PUMP_FUN_PROGRAM_ID == "6EF8rrecthR5Dkzon8Nwu78hRvfCKubJ14M5uBEwF6P"
    assert list(IX_CREATE_DISCRIMINATOR) == [24, 30, 200, 40, 5, 28, 7, 119]
    assert list(IX_CREATE_V2_DISCRIMINATOR) == [214, 144, 76, 236, 95, 139, 49, 180]
    assert list(ACCOUNT_BONDING_CURVE_DISCRIMINATOR) == [0x17, 0xB7, 0xF8, 0x37, 0x60, 0xD8, 0xAC, 0x60]


def test_default_settings_and_weights():
    settings = Settings()
    assert settings.paper_starting_balance_usd == 100.0
    assert settings.paper_position_size_usd == 5.0
    assert settings.paper_max_concurrent_positions == 5
    assert settings.scoring_weights.total() == 100.0
    pub = settings.public_settings_dict()
    assert "telegram_bot_token" not in pub
    assert "helius_api_key" not in pub
    assert ScoringWeights().total() == 100.0


@pytest.mark.asyncio
async def test_all_14_tables_created_and_migrated():
    engine, sf = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    version = await run_migrations(engine, sf)
    assert version == CURRENT_SCHEMA_VERSION

    async with engine.connect() as conn:
        table_names = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_table_names())

    expected_tables = {
        "tokens",
        "token_observations",
        "transactions",
        "wallets",
        "creator_history",
        "holder_snapshots",
        "risk_assessments",
        "opportunity_scores",
        "telegram_alerts",
        "paper_trades",
        "trade_observations",
        "strategy_performance",
        "system_logs",
        "settings",
        "schema_migrations",
    }
    assert expected_tables.issubset(set(table_names))
    await engine.dispose()


@pytest.mark.asyncio
async def test_duplicate_token_and_transaction_prevention(db_repo):
    now = datetime.now(timezone.utc)
    tok1, created1 = await db_repo.create_token_if_not_exists(
        mint="Mint111111111111111111111111111111111111111",
        name="TestToken",
        symbol="TEST",
        uri="https://example.com/meta.json",
        bonding_curve="Curve11111111111111111111111111111111111111",
        creator_wallet="Creator111111111111111111111111111111111111",
        creation_signature="SigCreate111",
        creation_slot=300_000_000,
        created_at=now,
        discovered_at=now,
        discovery_age_seconds=2.5,
    )
    tok2, created2 = await db_repo.create_token_if_not_exists(
        mint="Mint111111111111111111111111111111111111111",
        name="DuplicateToken",
        symbol="DUP",
        uri=None,
        bonding_curve=None,
        creator_wallet="Creator111111111111111111111111111111111111",
        creation_signature="SigCreate222",
        creation_slot=300_000_001,
        created_at=now,
        discovered_at=now,
        discovery_age_seconds=3.0,
    )
    assert created1 is True
    assert created2 is False
    assert tok1.id == tok2.id
    assert await db_repo.count_tokens() == 1

    tx1, tx_created1 = await db_repo.add_transaction_if_not_exists(
        signature="SigBuy111",
        mint=tok1.mint,
        slot=300_000_002,
        tx_timestamp=now,
        side="buy",
        wallet="Buyer111",
        sol_amount=0.5,
        token_amount=1_000_000.0,
    )
    tx2, tx_created2 = await db_repo.add_transaction_if_not_exists(
        signature="SigBuy111",
        mint=tok1.mint,
        slot=300_000_002,
        tx_timestamp=now,
        side="buy",
        wallet="Buyer111",
        sol_amount=0.5,
        token_amount=1_000_000.0,
    )
    assert tx_created1 is True
    assert tx_created2 is False
    assert tx1 is not None and tx2 is not None and tx1.id == tx2.id

    await db_repo.set_setting("score_opportunity_threshold", 72)
    saved = await db_repo.get_all_settings()
    assert saved["score_opportunity_threshold"] == 72
