"""Module 1: Live Pump.fun Launch Detector via Solana WebSocket logsSubscribe.

Features:
- Primary on-chain discovery via logsSubscribe on Pump.fun program ID
- Extracts mint, creator, bonding curve, signature, slot, creation timestamp, token age
- Target launch age filtering (0-5 minutes configurable)
- Duplicate prevention in memory and SQLite
- Automatic reconnection with exponential backoff & 30s ping/pong heartbeat
- Optional RPC backfill via getSignaturesForAddress
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional, Set

import websockets

from backend.clients.solana_rpc import SolanaRPCClient
from backend.constants import PUMP_FUN_PROGRAM_ID
from backend.db.repository import Repository
from backend.discovery.pump_parser import (
    ParsedCompleteEvent,
    ParsedCreateEvent,
    ParsedTradeEvent,
    parse_get_transaction_response,
    parse_program_logs,
)

logger = logging.getLogger(__name__)

CreateCallback = Callable[[ParsedCreateEvent], Awaitable[None]]
TradeCallback = Callable[[ParsedTradeEvent], Awaitable[None]]
CompleteCallback = Callable[[ParsedCompleteEvent], Awaitable[None]]


def calculate_token_age_seconds(
    created_at: datetime,
    now: Optional[datetime] = None,
) -> float:
    """Calculate token age in seconds using UTC timestamps, clamping negative clock skew to 0."""
    ref = now or datetime.now(timezone.utc)
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return max(0.0, (ref - created_at).total_seconds())


@dataclass
class DetectorHealth:
    ws_connected: bool = False
    ws_url_masked: str = ""
    reconnect_count: int = 0
    last_message_at: Optional[datetime] = None
    last_discovery_at: Optional[datetime] = None
    last_trade_at: Optional[datetime] = None
    last_error: Optional[str] = None
    messages_processed: int = 0
    tokens_detected: int = 0
    trades_observed: int = 0


class LaunchDetector:
    """Continuously listens to Pump.fun on-chain logs for launches and trades."""

    def __init__(
        self,
        ws_url: str,
        rpc_client: SolanaRPCClient,
        repo: Repository,
        *,
        max_launch_age_seconds: int = 300,
        heartbeat_interval_seconds: float = 30.0,
        on_create: Optional[CreateCallback] = None,
        on_trade: Optional[TradeCallback] = None,
        on_complete: Optional[CompleteCallback] = None,
    ) -> None:
        self.ws_url = ws_url
        self.rpc = rpc_client
        self.repo = repo
        self.max_launch_age_seconds = max_launch_age_seconds
        self.heartbeat_interval_seconds = heartbeat_interval_seconds
        self.on_create = on_create
        self.on_trade = on_trade
        self.on_complete = on_complete

        self._stop_event = asyncio.Event()
        self._seen_mints: Set[str] = set()
        self._seen_signatures: Set[str] = set()
        self.health = DetectorHealth(ws_url_masked=self._mask_url(ws_url))

    @staticmethod
    def _mask_url(url: str) -> str:
        if "api-key=" in url:
            base, _ = url.split("api-key=", 1)
            return f"{base}api-key=***"
        return url

    def stop(self) -> None:
        self._stop_event.set()

    async def process_log_notification(self, notification: dict) -> None:
        """Process a single Solana logsNotification JSON payload."""
        self.health.messages_processed += 1
        self.health.last_message_at = datetime.now(timezone.utc)

        params = notification.get("params") or {}
        result = params.get("result") or {}
        context = result.get("context") or {}
        value = result.get("value") or {}

        if value.get("err") is not None:
            return

        signature = value.get("signature")
        logs = value.get("logs") or []
        slot = int(context.get("slot") or 0)
        if not signature or not isinstance(logs, list):
            return

        if signature in self._seen_signatures:
            return
        self._seen_signatures.add(signature)
        if len(self._seen_signatures) > 50_000:
            # Bound memory footprint
            self._seen_signatures = set(list(self._seen_signatures)[-25_000:])

        parsed = parse_program_logs(logs, signature=signature, slot=slot)

        if parsed.get("needs_tx_fetch"):
            try:
                tx_res = await self.rpc.get_transaction(signature)
                if tx_res:
                    parsed = parse_get_transaction_response(tx_res, signature)
            except Exception as exc:
                logger.warning("Failed fallback getTransaction for %s: %s", signature, exc)

        for ce in parsed.get("creates", []):
            await self._handle_create_event(ce)
        for te in parsed.get("trades", []):
            await self._handle_trade_event(te)
        for comp in parsed.get("completes", []):
            await self._handle_complete_event(comp)

    async def _handle_create_event(self, event: ParsedCreateEvent) -> None:
        now = datetime.now(timezone.utc)
        age_seconds = calculate_token_age_seconds(event.timestamp, now)

        if event.mint in self._seen_mints:
            return
        self._seen_mints.add(event.mint)

        if age_seconds > self.max_launch_age_seconds:
            logger.debug(
                "Skipping %s (age %.1fs > max %ds)",
                event.mint,
                age_seconds,
                self.max_launch_age_seconds,
            )
            return

        _, created = await self.repo.create_token_if_not_exists(
            mint=event.mint,
            name=event.name or None,
            symbol=event.symbol or None,
            uri=event.uri or None,
            bonding_curve=event.bonding_curve or None,
            creator_wallet=event.creator_wallet,
            creation_signature=event.signature,
            creation_slot=event.slot,
            created_at=event.timestamp,
            discovered_at=now,
            discovery_age_seconds=age_seconds,
            status="monitoring",
        )
        if not created:
            return

        await self.repo.upsert_wallet(event.creator_wallet, inc_launches=1)
        await self.repo.upsert_creator_history(
            event.creator_wallet,
            event.mint,
            launched_at=event.timestamp,
        )

        self.health.tokens_detected += 1
        self.health.last_discovery_at = now
        logger.info(
            "Detected Pump.fun launch: %s (%s) mint=%s age=%.1fs creator=%s",
            event.name,
            event.symbol,
            event.mint,
            age_seconds,
            event.creator_wallet,
        )

        if self.on_create is not None:
            try:
                await self.on_create(event)
            except Exception as exc:
                logger.exception("Error in on_create callback for %s: %s", event.mint, exc)

    async def _handle_trade_event(self, event: ParsedTradeEvent) -> None:
        self.health.trades_observed += 1
        self.health.last_trade_at = datetime.now(timezone.utc)
        if self.on_trade is not None:
            try:
                await self.on_trade(event)
            except Exception as exc:
                logger.exception("Error in on_trade callback for %s: %s", event.mint, exc)

    async def _handle_complete_event(self, event: ParsedCompleteEvent) -> None:
        await self.repo.update_token_fields(event.mint, graduated=True)
        if self.on_complete is not None:
            try:
                await self.on_complete(event)
            except Exception as exc:
                logger.exception("Error in on_complete callback for %s: %s", event.mint, exc)

    async def backfill_recent_launches(self, limit: int = 15) -> int:
        """Backfill recent Pump.fun signatures using documented getSignaturesForAddress RPC."""
        discovered = 0
        try:
            sigs = await self.rpc.get_signatures_for_address(PUMP_FUN_PROGRAM_ID, limit=limit)
        except Exception as exc:
            logger.warning("Historical backfill failed: %s", exc)
            return 0

        for item in sigs:
            if item.get("err") is not None:
                continue
            sig = item.get("signature")
            if not sig or sig in self._seen_signatures:
                continue
            try:
                tx = await self.rpc.get_transaction(sig)
                if not tx:
                    continue
                parsed = parse_get_transaction_response(tx, sig)
                for ce in parsed.get("creates", []):
                    before = self.health.tokens_detected
                    await self._handle_create_event(ce)
                    if self.health.tokens_detected > before:
                        discovered += 1
            except Exception as exc:
                logger.debug("Backfill tx %s failed: %s", sig, exc)
        return discovered

    async def run_forever(self, connect_fn=None) -> None:
        """Main WebSocket loop with non-blocking worker queue, exponential backoff, and ping heartbeat."""
        ws_connect = connect_fn or websockets.connect
        backoff = 1.0
        max_backoff = 60.0
        queue: asyncio.Queue[dict] = asyncio.Queue(maxsize=2000)

        async def _worker() -> None:
            while not self._stop_event.is_set():
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue
                try:
                    await self.process_log_notification(msg)
                except Exception as exc:
                    logger.debug("Worker error processing log notification: %s", exc)
                finally:
                    queue.task_done()

        workers = [asyncio.create_task(_worker(), name=f"ws_worker_{i}") for i in range(4)]

        try:
            while not self._stop_event.is_set():
                try:
                    logger.info("Connecting to Solana WebSocket: %s", self.health.ws_url_masked)
                    async with ws_connect(
                        self.ws_url,
                        ping_interval=20.0,
                        ping_timeout=30.0,
                        max_size=4 * 1024 * 1024,
                        max_queue=256,
                    ) as ws:
                        self.health.ws_connected = True
                        self.health.last_error = None
                        backoff = 1.0

                        sub_req = {
                            "jsonrpc": "2.0",
                            "id": 1,
                            "method": "logsSubscribe",
                            "params": [
                                {"mentions": [PUMP_FUN_PROGRAM_ID]},
                                {"commitment": "confirmed"},
                            ],
                        }
                        await ws.send(json.dumps(sub_req))
                        await self.repo.add_system_log(
                            "INFO",
                            "launch_detector",
                            "ws_connected",
                            f"Subscribed to Pump.fun logs on {self.health.ws_url_masked}",
                        )

                        while not self._stop_event.is_set():
                            try:
                                raw_msg = await asyncio.wait_for(
                                    ws.recv(), timeout=self.heartbeat_interval_seconds
                                )
                            except asyncio.TimeoutError:
                                pong = await ws.ping()
                                await asyncio.wait_for(pong, timeout=15.0)
                                continue

                            try:
                                msg = json.loads(raw_msg)
                            except json.JSONDecodeError:
                                continue

                            if msg.get("method") == "logsNotification":
                                try:
                                    queue.put_nowait(msg)
                                except asyncio.QueueFull:
                                    # Drop oldest frame if saturated to keep stream real-time
                                    try:
                                        queue.get_nowait()
                                        queue.task_done()
                                    except asyncio.QueueEmpty:
                                        pass
                                    queue.put_nowait(msg)

                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    self.health.ws_connected = False
                    self.health.reconnect_count += 1
                    self.health.last_error = str(exc)
                    logger.warning(
                        "WebSocket disconnected (%s). Reconnecting in %.1fs (attempt #%d)",
                        exc,
                        backoff,
                        self.health.reconnect_count,
                    )
                    try:
                        await self.repo.add_system_log(
                            "WARNING",
                            "launch_detector",
                            "ws_disconnected",
                            f"WebSocket error: {exc}",
                            {"reconnect_count": self.health.reconnect_count, "backoff_s": backoff},
                        )
                    except Exception:
                        pass
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                    except asyncio.TimeoutError:
                        pass
                    backoff = min(max_backoff, backoff * 2.0)
        finally:
            self.health.ws_connected = False
            for w in workers:
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
