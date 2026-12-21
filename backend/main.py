"""Main entrypoint for AYOLYN EARLY PUMP INTELLIGENCE.

Usage:
  python -m backend.main                 # Runs FastAPI server + live Pump.fun scanner
  python -m backend.main --api-only      # Runs local FastAPI dashboard API only
  python -m backend.main --scanner-only  # Runs headless Pump.fun scanner + Telegram + Paper engine
"""

from __future__ import annotations

import argparse
import asyncio
import logging

import uvicorn

from backend.api.app import create_app
from backend.config import get_settings
from backend.db.database import create_engine_and_sessionmaker
from backend.db.migrations import run_migrations
from backend.db.repository import Repository
from backend.logging_setup import setup_logging
from backend.orchestrator import AyolynOrchestrator

logger = logging.getLogger(__name__)


async def _init_orchestrator() -> tuple[AyolynOrchestrator, object]:
    settings = get_settings()
    setup_logging(settings.log_level)
    engine, sf = create_engine_and_sessionmaker(settings.database_url)
    await run_migrations(engine, sf)
    repo = Repository(sf)
    orchestrator = AyolynOrchestrator(settings, repo)
    await orchestrator.apply_saved_settings()
    return orchestrator, engine


async def run_scanner_only() -> None:
    orchestrator, engine = await _init_orchestrator()
    await orchestrator.start_scanner()
    logger.info("Running in --scanner-only mode. Press Ctrl+C to stop.")
    try:
        while True:
            await asyncio.sleep(3600)
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    finally:
        await orchestrator.stop()
        await engine.dispose()


async def run_api_and_optional_scanner(enable_scanner: bool) -> None:
    orchestrator, engine = await _init_orchestrator()
    app = create_app(orchestrator, start_scanner_on_startup=enable_scanner)
    config = uvicorn.Config(
        app,
        host=orchestrator.settings.api_host,
        port=orchestrator.settings.api_port,
        log_level=orchestrator.settings.log_level.lower(),
    )
    server = uvicorn.Server(config)
    try:
        await server.serve()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="AYOLYN EARLY PUMP INTELLIGENCE")
    parser.add_argument("--api-only", action="store_true", help="Start FastAPI server without live WS scanner")
    parser.add_argument("--scanner-only", action="store_true", help="Start headless scanner without FastAPI")
    args = parser.parse_args()

    if args.scanner_only:
        asyncio.run(run_scanner_only())
    else:
        asyncio.run(run_api_and_optional_scanner(enable_scanner=not args.api_only))


if __name__ == "__main__":
    main()
