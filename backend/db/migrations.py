"""Lightweight SQLite schema initialization and migration runner."""

from __future__ import annotations

import logging
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from backend.db.database import Base
from backend.db.models import SchemaMigration

logger = logging.getLogger(__name__)

CURRENT_SCHEMA_VERSION = 1


async def run_migrations(
    engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
) -> int:
    """Create all tables idempotently and record schema version."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        result = await session.execute(
            select(SchemaMigration).where(SchemaMigration.version == CURRENT_SCHEMA_VERSION)
        )
        existing = result.scalar_one_or_none()
        if existing is None:
            session.add(
                SchemaMigration(
                    version=CURRENT_SCHEMA_VERSION,
                    name="initial_14_table_schema",
                )
            )
            await session.commit()
            logger.info("Applied database migration v%d: initial_14_table_schema", CURRENT_SCHEMA_VERSION)
    return CURRENT_SCHEMA_VERSION
