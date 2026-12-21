"""Central Async Orchestrator for AYOLYN EARLY PUMP INTELLIGENCE.

Coordinates:
- LaunchDetector (Pump.fun WebSocket logsSubscribe)
- TokenMonitor (per-token lifecycle polling & metrics)
- WalletAnalyzer (creator history, holder concentration, cluster heuristics)
- RiskEngine (risk classification & hard rejections)
- OpportunityScorer (transparent 0-100 scoring)
- TelegramAlertService (deduplicated notifications)
- PaperTradingEngine (simulated-only trading across Strategies A/B/C/D)

Every token evaluation is isolated in try/except so a single token error
never crashes the scanner.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import httpx

from backend.alerts.telegram_alerts import (
    TelegramAlertService,
    format_opportunity_alert,
    format_paper_trade_entry_alert,
    format_paper_trade_exit_alert,
)
from backend.clients.dexscreener import DexScreenerClient
from backend.clients.sol_price import SolPriceProvider
from backend.clients.solana_rpc import SolanaRPCClient
from backend.clients.telegram_client import TelegramClient
from backend.config import ScoringWeights, Settings, StrategyConfig
from backend.db.repository import Repository
from backend.discovery.launch_detector import LaunchDetector
from backend.discovery.pump_parser import (
    ParsedCompleteEvent,
    ParsedCreateEvent,
    ParsedTradeEvent,
)
from backend.intelligence.wallet_analyzer import WalletAnalyzer
from backend.monitoring.token_monitor import TokenMonitor
from backend.risk.risk_engine import RiskEngine
from backend.scoring.opportunity_scorer import (
    CLASS_HIGH_PRIORITY,
    CLASS_OPPORTUNITY,
    CLASS_WATCHLIST,
    OpportunityScorer,
)
from backend.trading.analytics import PerformanceAnalytics
from backend.trading.paper_engine import ExecutableQuote, PaperTradingEngine

logger = logging.getLogger(__name__)


class AyolynOrchestrator:
    """Owns all live services and coordinates the end-to-end intelligence pipeline."""

    def __init__(self, settings: Settings, repo: Repository) -> None:
        self.settings = settings
        self.repo = repo

        self.rpc = SolanaRPCClient(
            settings.effective_rpc_url,
            max_rps=settings.rpc_max_rps,
        )
        self.dex = DexScreenerClient(
            settings.dexscreener_base_url,
            max_rpm=settings.dexscreener_max_rpm,
        )
        self.sol_price = SolPriceProvider(self.dex)
        self.telegram_client = TelegramClient(
            settings.telegram_bot_token,
            settings.telegram_chat_id,
            enabled=settings.telegram_enabled,
        )

        self.monitor = TokenMonitor(repo, self.rpc, self.dex, self.sol_price)
        self.wallet_analyzer = WalletAnalyzer(repo, self.rpc)
        self.risk_engine = RiskEngine()
        self.scorer = OpportunityScorer(
            weights=settings.scoring_weights,
            watchlist_threshold=settings.score_watchlist_threshold,
            opportunity_threshold=settings.score_opportunity_threshold,
            high_priority_threshold=settings.score_high_priority_threshold,
        )
        self.alerts = TelegramAlertService(repo, self.telegram_client)
        self.paper_engine = PaperTradingEngine(
            repo,
            starting_balance_usd=settings.paper_starting_balance_usd,
            position_size_usd=settings.paper_position_size_usd,
            max_concurrent_positions=settings.paper_max_concurrent_positions,
            slippage_bps=settings.paper_slippage_bps,
            fee_bps=settings.paper_fee_bps,
            price_impact_coeff=settings.paper_price_impact_coeff,
            strategy_config=settings.strategy_config,
        )
        self.analytics = PerformanceAnalytics(
            repo,
            starting_balance_usd=settings.paper_starting_balance_usd,
        )

        self.detector = LaunchDetector(
            settings.effective_ws_url,
            self.rpc,
            repo,
            max_launch_age_seconds=settings.target_max_launch_age_seconds,
            on_create=self._on_token_created,
            on_trade=self._on_trade_observed,
            on_complete=self._on_token_graduated,
        )

        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._social_cache: Dict[str, Optional[int]] = {}
        self._metadata_http = httpx.AsyncClient(timeout=5.0)

    async def apply_saved_settings(self) -> None:
        """Load persisted non-secret runtime settings from SQLite."""
        saved = await self.repo.get_all_settings()
        if not saved:
            return
        self.update_runtime_settings(saved)

    def update_runtime_settings(self, updates: Dict[str, Any]) -> None:
        """Update configurable thresholds, weights, and paper-trading parameters safely."""
        if "score_watchlist_threshold" in updates:
            val = float(updates["score_watchlist_threshold"])
            self.settings.score_watchlist_threshold = val
            self.scorer.watchlist_threshold = val
        if "score_opportunity_threshold" in updates:
            val = float(updates["score_opportunity_threshold"])
            self.settings.score_opportunity_threshold = val
            self.scorer.opportunity_threshold = val
        if "score_high_priority_threshold" in updates:
            val = float(updates["score_high_priority_threshold"])
            self.settings.score_high_priority_threshold = val
            self.scorer.high_priority_threshold = val
        if "monitor_poll_interval_seconds" in updates:
            self.settings.monitor_poll_interval_seconds = max(5, int(updates["monitor_poll_interval_seconds"]))
        if "monitor_shortlist_duration_seconds" in updates:
            self.settings.monitor_shortlist_duration_seconds = max(300, int(updates["monitor_shortlist_duration_seconds"]))
        if "paper_trading_enabled" in updates:
            self.settings.paper_trading_enabled = bool(updates["paper_trading_enabled"])
        if "paper_starting_balance_usd" in updates:
            val = max(1.0, float(updates["paper_starting_balance_usd"]))
            self.settings.paper_starting_balance_usd = val
            self.paper_engine.starting_balance_usd = val
            self.analytics.starting_balance_usd = val
        if "paper_position_size_usd" in updates:
            val = max(0.5, float(updates["paper_position_size_usd"]))
            self.settings.paper_position_size_usd = val
            self.paper_engine.position_size_usd = val
        if "paper_max_concurrent_positions" in updates:
            val = max(1, int(updates["paper_max_concurrent_positions"]))
            self.settings.paper_max_concurrent_positions = val
            self.paper_engine.max_concurrent_positions = val
        if "telegram_enabled" in updates:
            val = bool(updates["telegram_enabled"])
            self.settings.telegram_enabled = val
            self.telegram_client.enabled = val
        if "scoring_weights" in updates and isinstance(updates["scoring_weights"], dict):
            w = ScoringWeights(**updates["scoring_weights"])
            self.settings.scoring_weights = w
            self.scorer.weights = w
        if "strategy_config" in updates and isinstance(updates["strategy_config"], dict):
            sc = StrategyConfig(**updates["strategy_config"])
            self.settings.strategy_config = sc
            self.paper_engine.strategy_config = sc

    async def start_scanner(self) -> None:
        if self._running:
            return
        self._running = True
        await self.apply_saved_settings()
        self._tasks = [
            asyncio.create_task(self.detector.run_forever(), name="pump_ws_detector"),
            asyncio.create_task(self._monitoring_loop(), name="token_monitor_loop"),
        ]
        logger.info("AYOLYN scanner background tasks started.")

    async def stop(self) -> None:
        self._running = False
        self.detector.stop()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        await self.rpc.close()
        await self.dex.close()
        await self.telegram_client.close()
        await self._metadata_http.aclose()

    async def _on_token_created(self, event: ParsedCreateEvent) -> None:
        self.monitor.register_token(
            mint=event.mint,
            creator_wallet=event.creator_wallet,
            bonding_curve=event.bonding_curve,
            created_at=event.timestamp,
        )
        if event.uri:
            asyncio.create_task(self._fetch_metadata_socials(event.mint, event.uri))

    async def _on_trade_observed(self, event: ParsedTradeEvent) -> None:
        await self.monitor.ingest_trade(event)

    async def _on_token_graduated(self, event: ParsedCompleteEvent) -> None:
        logger.info("Token %s graduated bonding curve at slot %d", event.mint, event.slot)

    async def _fetch_metadata_socials(self, mint: str, uri: str) -> None:
        """Best-effort fetch of off-chain token JSON metadata to count verified social links."""
        if not (uri.startswith("http://") or uri.startswith("https://")):
            self._social_cache[mint] = None
            return
        try:
            resp = await self._metadata_http.get(uri)
            if resp.status_code != 200:
                self._social_cache[mint] = None
                return
            data = resp.json()
            if not isinstance(data, dict):
                self._social_cache[mint] = None
                return
            socials = sum(
                1
                for key in ("twitter", "telegram", "website")
                if isinstance(data.get(key), str) and data[key].strip().startswith("http")
            )
            self._social_cache[mint] = socials
            await self.repo.update_token_fields(mint, metadata_json=json.dumps(data))
        except Exception:
            self._social_cache[mint] = None

    async def _monitoring_loop(self) -> None:
        """Periodically evaluates all active tokens concurrently with batched DexScreener & SOL/USD."""
        sem = asyncio.Semaphore(6)

        while self._running:
            try:
                mints = self.monitor.active_mints()
                if mints:
                    sol_usd = await self.sol_price.get_sol_usd()
                    dex_batch = await self.dex.get_tokens_pairs_batch(mints)

                    async def _eval_one(m: str) -> None:
                        async with sem:
                            try:
                                await self.evaluate_token_cycle(
                                    m,
                                    prefetched_sol_usd=sol_usd,
                                    prefetched_dex_pairs=dex_batch.get(m, []),
                                )
                            except Exception as exc:
                                logger.exception("Isolated failure evaluating token %s: %s", m, exc)
                                await self.repo.add_system_log(
                                    "ERROR",
                                    "orchestrator",
                                    "token_eval_error",
                                    f"Token evaluation error for {m}: {exc}",
                                )

                    await asyncio.gather(*(_eval_one(m) for m in mints))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Monitoring loop iteration error: %s", exc)

            await asyncio.sleep(self.settings.monitor_poll_interval_seconds)

    async def evaluate_token_cycle(
        self,
        mint: str,
        *,
        fetch_external: bool = True,
        prefetched_sol_usd: Optional[float] = None,
        prefetched_dex_pairs: Optional[list] = None,
    ) -> None:
        """Run one full observation -> wallet intel -> risk -> score -> alert -> paper trade cycle."""
        token = await self.repo.get_token(mint)
        if token is None:
            self.monitor.unregister_token(mint)
            return

        snap = await self.monitor.capture_observation(
            mint,
            fetch_external=fetch_external,
            prefetched_sol_usd=prefetched_sol_usd,
            prefetched_dex_pairs=prefetched_dex_pairs,
        )
        if snap is None:
            return

        # Credit-smart RPC holder snapshots: fetch only for tokens with real buying activity (>= 3 buys)
        existing_holders = await self.repo.get_latest_holder_snapshot(mint)
        need_holders = (
            fetch_external
            and snap.total_buys >= 3
            and (existing_holders is None or snap.window_label in ("30s", "60s", "2m", "5m"))
        )

        wallet_intel = await self.wallet_analyzer.analyze_token_wallets(
            mint,
            token.creator_wallet,
            bonding_curve=token.bonding_curve,
            fetch_holders_via_rpc=need_holders,
        )
        risk = await self.risk_engine.evaluate_and_persist(self.repo, snap, wallet_intel)
        score = await self.scorer.score_and_persist(
            self.repo,
            snap,
            wallet_intel,
            risk,
            social_signals_count=self._social_cache.get(mint),
        )

        # Shortlist management & lifecycle expiration
        if score.classification in (CLASS_WATCHLIST, CLASS_OPPORTUNITY, CLASS_HIGH_PRIORITY):
            self.monitor.mark_shortlisted(mint)
            await self.repo.update_token_fields(mint, status=score.classification.lower().replace(" ", "_"))

        # Dispatch qualifying Telegram alerts & paper trades
        if score.classification in (CLASS_OPPORTUNITY, CLASS_HIGH_PRIORITY) and not risk.hard_rejected:
            alert_ts = datetime.now(timezone.utc)
            cat = "high_priority" if score.classification == CLASS_HIGH_PRIORITY else "opportunity"
            paper_status = "PENDING ENTRY" if self.settings.paper_trading_enabled else "NOT EXECUTED"
            msg = format_opportunity_alert(
                token_name=token.name,
                ticker=token.symbol,
                mint=mint,
                metrics=snap,
                wallet_intel=wallet_intel,
                risk=risk,
                score=score,
                paper_status=paper_status,
                timestamp=alert_ts,
            )
            sent_status = await self.alerts.send_deduplicated(mint=mint, category=cat, message_text=msg)

            # Open simulated paper trades ONLY on first qualifying alert with a valid post-alert quote
            if (
                sent_status is not None
                and self.settings.paper_trading_enabled
                and snap.price_usd is not None
                and snap.price_usd > 0
            ):
                quote = ExecutableQuote(
                    price_usd=snap.price_usd,
                    quoted_at=datetime.now(timezone.utc),
                    data_source=snap.price_source or "pump_bonding_curve_event",
                    exit_liquidity_usd=snap.exit_liquidity_usd,
                )
                opened = await self.paper_engine.open_positions_for_signal(
                    mint=mint,
                    alert_timestamp=alert_ts,
                    quote=quote,
                    token_age_seconds=snap.token_age_seconds,
                    opportunity_score=score.total_score,
                    risk_classification=risk.classification,
                )
                for tr in opened:
                    entry_msg = format_paper_trade_entry_alert(
                        mint=mint,
                        symbol=token.symbol,
                        strategy=tr.strategy,
                        entry_price_usd=tr.entry_price_usd,
                        position_size_usd=tr.position_size_usd,
                        fee_usd=tr.entry_fee_usd,
                        slippage_usd=tr.entry_slippage_usd,
                        data_source=tr.entry_data_source,
                    )
                    await self.alerts.send_deduplicated(
                        mint=mint,
                        category="paper_entry",
                        message_text=entry_msg,
                        dedup_suffix=f"{tr.strategy}:{tr.id}",
                    )

        # Mark-to-market & exit checks for any open paper trades on this mint
        quote_now: Optional[ExecutableQuote] = None
        if snap.price_usd is not None and snap.price_usd > 0:
            quote_now = ExecutableQuote(
                price_usd=snap.price_usd,
                quoted_at=snap.observed_at,
                data_source=snap.price_source or "pump_bonding_curve_event",
                exit_liquidity_usd=snap.exit_liquidity_usd,
            )
        closed_trades = await self.paper_engine.evaluate_open_trades(mint, quote_now)
        for tr in closed_trades:
            exit_msg = format_paper_trade_exit_alert(
                mint=mint,
                symbol=token.symbol,
                strategy=tr.strategy,
                entry_price_usd=tr.entry_price_usd,
                exit_price_usd=tr.exit_price_usd,
                realised_pnl_usd=tr.realised_pnl_usd,
                realised_pnl_pct=tr.realised_pnl_pct,
                exit_reason=tr.exit_reason or tr.status,
            )
            await self.alerts.send_deduplicated(
                mint=mint,
                category="paper_exit",
                message_text=exit_msg,
                dedup_suffix=f"{tr.strategy}:{tr.id}",
            )

        # Unregister non-shortlisted tokens after target window + grace period if no open trades
        open_for_mint = [t for t in await self.repo.list_paper_trades(status="open") if t.mint == mint]
        max_age = (
            self.settings.monitor_shortlist_duration_seconds
            if (open_for_mint or score.classification != "IGNORE")
            else max(360, self.settings.target_max_launch_age_seconds + 60)
        )
        if snap.token_age_seconds > max_age and not open_for_mint:
            self.monitor.unregister_token(mint)
            await self.repo.update_token_fields(mint, status="archived")
