"""Shared pytest fixtures for async SQLite testing."""

from __future__ import annotations

import pytest_asyncio

from backend.db.database import create_engine_and_sessionmaker
from backend.db.migrations import run_migrations
from backend.db.repository import Repository


@pytest_asyncio.fixture
async def db_repo():
    """Fresh in-memory async SQLite database with all 14 tables migrated."""
    engine, sf = create_engine_and_sessionmaker("sqlite+aiosqlite:///:memory:")
    await run_migrations(engine, sf)
    repo = Repository(sf)
    yield repo
    await engine.dispose()
