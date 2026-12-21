"""Module 2: Live Token Monitoring & Metric Extraction.

Tracks per-token on-chain trades, rolling momentum windows (30s, 60s, 2m, 3m, 5m + shortlisted),
bonding curve state, and secondary DexScreener enrichment.
Never fabricates missing market data; uses explicit None when unavailable.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set

from backend.clients.dexscreener import DexScreenerClient
from backend.clients.sol_price import SolPriceProvider
from backend.clients.solana_rpc import SolanaRPCClient
from backend.constants import PUMP_DEFAULT_TOTAL_SUPPLY, PUMP_TOKEN_SCALE
from backend.db.repository import Repository
from backend.discovery.pump_parser import (
    ParsedTradeEvent,
    decode_bonding_curve_account,
)

logger = logging.getLogger(__name__)

MONITORING_WINDOWS = [
    ("30s", 30),
    ("60s", 60),
    ("2m", 120),
    ("3m", 180),
    ("5m", 300),
]


@dataclass
class TokenMetricsSnapshot:
    mint: str
    observed_at: datetime
    window_label: Optional[str]
    token_age_seconds: float

    # A. Transaction metrics
    total_buys: int
    total_sells: int
    unique_buyers: int
    unique_sellers: int
    sol_spent: float
    sol_received: float
    tx_frequency_per_min: Optional[float]
    buy_sell_ratio: Optional[float]

    # B. Momentum metrics
    tx_acceleration: Optional[float]
    new_buyer_growth_rate: Optional[float]
    volume_acceleration: Optional[float]
    rolling_1m_buys: int
    rolling_1m_sol_volume: float
    selling_pressure_ratio: Optional[float]

    # C. Token & market metrics (None when unavailable)
    price_sol: Optional[float]
    price_usd: Optional[float]
    market_cap_usd: Optional[float]
    bonding_curve_progress_pct: Optional[float]
    virtual_sol_reserves: Optional[float]
    real_sol_reserves: Optional[float]
    exit_liquidity_usd: Optional[float]
    graduated: bool
    total_supply: Optional[float]
    price_source: Optional[str]


@dataclass
class _TradePoint:
    timestamp: datetime
    slot: int
    side: str  # "buy" | "sell"
    wallet: str
    sol_amount: float
    token_amount: float
    price_sol: Optional[float]
    virtual_sol_reserves: Optional[float]
    real_sol_reserves: Optional[float]
    bonding_curve_progress_pct: Optional[float]


@dataclass
class _MonitoredTokenState:
    mint: str
    creator_wallet: str
    bonding_curve: Optional[str]
    created_at: datetime
    graduated: bool = False
    shortlisted: bool = False
    total_supply: Optional[float] = None
    trades: List[_TradePoint] = field(default_factory=list)
    completed_windows: Set[str] = field(default_factory=set)
    prev_tx_rate: Optional[float] = None
    prev_unique_buyers: int = 0
    prev_sol_volume: float = 0.0
    last_observed_at: Optional[datetime] = None


class TokenMonitor:
    """Maintains live in-memory + SQLite observations for active tokens."""

    def __init__(
        self,
        repo: Repository,
        rpc_client: SolanaRPCClient,
        dex_client: DexScreenerClient,
        sol_price: SolPriceProvider,
    ) -> None:
        self.repo = repo
        self.rpc = rpc_client
        self.dex = dex_client
        self.sol_price = sol_price
        self._sessions: Dict[str, _MonitoredTokenState] = {}

    @property
    def active_count(self) -> int:
        return len(self._sessions)

    def active_mints(self) -> List[str]:
        return list(self._sessions.keys())

    def register_token(
        self,
        *,
        mint: str,
        creator_wallet: str,
        bonding_curve: Optional[str],
        created_at: datetime,
        total_supply: Optional[float] = None,
    ) -> None:
        if mint in self._sessions:
            return
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        self._sessions[mint] = _MonitoredTokenState(
            mint=mint,
            creator_wallet=creator_wallet,
            bonding_curve=bonding_curve,
            created_at=created_at,
            total_supply=total_supply,
        )

    def mark_shortlisted(self, mint: str) -> None:
        if mint in self._sessions:
            self._sessions[mint].shortlisted = True

    def unregister_token(self, mint: str) -> None:
        self._sessions.pop(mint, None)

    async def ingest_trade(self, event: ParsedTradeEvent) -> None:
        """Record an on-chain buy/sell TradeEvent for a monitored token."""
        state = self._sessions.get(event.mint)
        if state is None:
            return

        side = "buy" if event.is_buy else "sell"
        _, inserted = await self.repo.add_transaction_if_not_exists(
            signature=event.signature,
            mint=event.mint,
            slot=event.slot,
            tx_timestamp=event.timestamp,
            side=side,
            wallet=event.wallet,
            sol_amount=event.sol_amount,
            token_amount=event.token_amount,
            price_sol=event.price_sol,
            virtual_sol_reserves=event.virtual_sol_reserves,
            virtual_token_reserves=event.virtual_token_reserves,
            real_sol_reserves=event.real_sol_reserves,
            real_token_reserves=event.real_token_reserves,
            is_creator=(event.wallet == state.creator_wallet),
            source="onchain_event",
        )
        if not inserted:
            return

        state.trades.append(
            _TradePoint(
                timestamp=event.timestamp,
                slot=event.slot,
                side=side,
                wallet=event.wallet,
                sol_amount=event.sol_amount,
                token_amount=event.token_amount,
                price_sol=event.price_sol,
                virtual_sol_reserves=event.virtual_sol_reserves,
                real_sol_reserves=event.real_sol_reserves,
                bonding_curve_progress_pct=event.bonding_curve_progress_pct,
            )
        )

        # Update creator history if creator traded
        if event.wallet == state.creator_wallet:
            if side == "sell":
                creator_sells = [t for t in state.trades if t.wallet == state.creator_wallet and t.side == "sell"]
                total_sold = sum(t.token_amount for t in creator_sells)
                age = max(0.0, (event.timestamp - state.created_at).total_seconds())
                await self.repo.upsert_creator_history(
                    state.creator_wallet,
                    event.mint,
                    launched_at=state.created_at,
                    creator_sold_tokens=total_sold,
                    creator_sell_count=len(creator_sells),
                    dumped_early=(age <= 300 and total_sold > 0),
                )
            else:
                await self.repo.upsert_creator_history(
                    state.creator_wallet,
                    event.mint,
                    launched_at=state.created_at,
                    creator_initial_buy_sol=event.sol_amount,
                )

        # Track early wallet participation
        if side == "buy":
            await self.repo.upsert_wallet(event.wallet, inc_participations=1)

    def determine_window_label(self, state: _MonitoredTokenState, age_seconds: float) -> Optional[str]:
        for label, threshold in MONITORING_WINDOWS:
            if age_seconds >= threshold and label not in state.completed_windows:
                state.completed_windows.add(label)
                return label
        if state.shortlisted and age_seconds > 300:
            return "shortlisted"
        return "live"

    async def capture_observation(
        self,
        mint: str,
        *,
        now: Optional[datetime] = None,
        fetch_external: bool = True,
        prefetched_sol_usd: Optional[float] = None,
        prefetched_dex_pairs: Optional[List[Dict[str, object]]] = None,
    ) -> Optional[TokenMetricsSnapshot]:
        """Compute full transaction, momentum, and market metrics and persist to SQLite."""
        state = self._sessions.get(mint)
        if state is None:
            return None

        ref_now = now or datetime.now(timezone.utc)
        age_seconds = max(1.0, (ref_now - state.created_at).total_seconds())
        window_label = self.determine_window_label(state, age_seconds)

        buys = [t for t in state.trades if t.side == "buy"]
        sells = [t for t in state.trades if t.side == "sell"]
        total_buys = len(buys)
        total_sells = len(sells)
        unique_buyers = len({t.wallet for t in buys})
        unique_sellers = len({t.wallet for t in sells})
        sol_spent = sum(t.sol_amount for t in buys)
        sol_received = sum(t.sol_amount for t in sells)

        total_txs = total_buys + total_sells
        tx_frequency_per_min = (total_txs / (age_seconds / 60.0)) if age_seconds > 0 else None
        buy_sell_ratio = (
            (total_buys / total_sells)
            if total_sells > 0
            else (float(total_buys) if total_buys > 0 else None)
        )

        # Rolling 60-second window metrics
        one_min_ago = ref_now - timedelta(seconds=60)
        recent_trades = [t for t in state.trades if t.timestamp >= one_min_ago]
        rolling_1m_buys = sum(1 for t in recent_trades if t.side == "buy")
        rolling_1m_sol_volume = sum(t.sol_amount for t in recent_trades)

        total_sol_vol = sol_spent + sol_received
        selling_pressure_ratio = (sol_received / total_sol_vol) if total_sol_vol > 0 else None

        # Momentum / acceleration relative to previous observation
        tx_acceleration: Optional[float] = None
        new_buyer_growth_rate: Optional[float] = None
        volume_acceleration: Optional[float] = None
        if state.last_observed_at is not None:
            dt_min = max(1.0 / 60.0, (ref_now - state.last_observed_at).total_seconds() / 60.0)
            if state.prev_tx_rate is not None and tx_frequency_per_min is not None:
                tx_acceleration = round(tx_frequency_per_min - state.prev_tx_rate, 4)
            new_buyer_growth_rate = round((unique_buyers - state.prev_unique_buyers) / dt_min, 4)
            volume_acceleration = round((total_sol_vol - state.prev_sol_volume) / dt_min, 4)

        state.prev_tx_rate = tx_frequency_per_min
        state.prev_unique_buyers = unique_buyers
        state.prev_sol_volume = total_sol_vol
        state.last_observed_at = ref_now

        # Token & market metrics: primary from latest on-chain TradeEvent or BondingCurve account
        price_sol: Optional[float] = None
        virtual_sol: Optional[float] = None
        real_sol: Optional[float] = None
        curve_progress: Optional[float] = None
        price_source: Optional[str] = None
        graduated = state.graduated

        if state.trades:
            latest_t = state.trades[-1]
            price_sol = latest_t.price_sol
            virtual_sol = latest_t.virtual_sol_reserves
            real_sol = latest_t.real_sol_reserves
            curve_progress = latest_t.bonding_curve_progress_pct
            if price_sol is not None:
                price_source = "pump_bonding_curve_event"

        # Optional RPC BondingCurve account refresh if no trade price yet
        if fetch_external and price_sol is None and state.bonding_curve:
            try:
                acct = await self.rpc.get_account_info_base64(state.bonding_curve)
                val = (acct or {}).get("value")
                data_field = (val or {}).get("data")
                if isinstance(data_field, list) and data_field:
                    bc = decode_bonding_curve_account(data_field[0])
                    if bc is not None:
                        price_sol = bc.price_sol
                        virtual_sol = bc.virtual_sol_reserves
                        real_sol = bc.real_sol_reserves
                        curve_progress = bc.bonding_curve_progress_pct
                        graduated = bc.complete
                        state.graduated = bc.complete
                        state.total_supply = bc.token_total_supply
                        price_source = "pump_bonding_curve_rpc"
            except Exception as exc:
                logger.debug("Bonding curve RPC lookup failed for %s: %s", mint, exc)

        sol_usd: Optional[float] = prefetched_sol_usd
        if fetch_external and sol_usd is None:
            sol_usd = await self.sol_price.get_sol_usd()

        price_usd: Optional[float] = (
            price_sol * sol_usd if (price_sol is not None and sol_usd is not None) else None
        )
        effective_supply = state.total_supply or (PUMP_DEFAULT_TOTAL_SUPPLY / PUMP_TOKEN_SCALE)
        market_cap_usd: Optional[float] = (
            price_usd * effective_supply if price_usd is not None else None
        )
        # Available exit liquidity on bonding curve = real SOL reserves (converted to USD)
        exit_liquidity_usd: Optional[float] = (
            real_sol * sol_usd if (real_sol is not None and sol_usd is not None) else None
        )

        # Secondary enrichment from DexScreener (especially important if graduated or already indexed)
        if fetch_external:
            pairs = (
                prefetched_dex_pairs
                if prefetched_dex_pairs is not None
                else await self.dex.get_token_pairs(mint)
            )
            best = self.dex.select_best_pair(pairs)
            if best:
                try:
                    dex_price_usd = float(best["priceUsd"]) if best.get("priceUsd") else None
                except (TypeError, ValueError):
                    dex_price_usd = None
                try:
                    dex_liq = float((best.get("liquidity") or {}).get("usd") or 0.0) or None
                except (TypeError, ValueError):
                    dex_liq = None
                try:
                    dex_mc = float(best.get("marketCap") or best.get("fdv") or 0.0) or None
                except (TypeError, ValueError):
                    dex_mc = None

                if price_usd is None and dex_price_usd is not None:
                    price_usd = dex_price_usd
                    price_source = f"dexscreener:{best.get('dexId', 'unknown')}"
                if dex_liq is not None and (exit_liquidity_usd is None or graduated):
                    exit_liquidity_usd = dex_liq
                if dex_mc is not None and (market_cap_usd is None or graduated):
                    market_cap_usd = dex_mc

        snap = TokenMetricsSnapshot(
            mint=mint,
            observed_at=ref_now,
            window_label=window_label,
            token_age_seconds=round(age_seconds, 2),
            total_buys=total_buys,
            total_sells=total_sells,
            unique_buyers=unique_buyers,
            unique_sellers=unique_sellers,
            sol_spent=round(sol_spent, 6),
            sol_received=round(sol_received, 6),
            tx_frequency_per_min=round(tx_frequency_per_min, 4) if tx_frequency_per_min is not None else None,
            buy_sell_ratio=round(buy_sell_ratio, 4) if buy_sell_ratio is not None else None,
            tx_acceleration=tx_acceleration,
            new_buyer_growth_rate=new_buyer_growth_rate,
            volume_acceleration=volume_acceleration,
            rolling_1m_buys=rolling_1m_buys,
            rolling_1m_sol_volume=round(rolling_1m_sol_volume, 6),
            selling_pressure_ratio=round(selling_pressure_ratio, 4) if selling_pressure_ratio is not None else None,
            price_sol=price_sol,
            price_usd=price_usd,
            market_cap_usd=round(market_cap_usd, 2) if market_cap_usd is not None else None,
            bonding_curve_progress_pct=curve_progress,
            virtual_sol_reserves=virtual_sol,
            real_sol_reserves=real_sol,
            exit_liquidity_usd=round(exit_liquidity_usd, 2) if exit_liquidity_usd is not None else None,
            graduated=graduated,
            total_supply=state.total_supply,
            price_source=price_source,
        )

        await self.repo.add_token_observation(
            mint=snap.mint,
            observed_at=snap.observed_at,
            window_label=snap.window_label,
            token_age_seconds=snap.token_age_seconds,
            total_buys=snap.total_buys,
            total_sells=snap.total_sells,
            unique_buyers=snap.unique_buyers,
            unique_sellers=snap.unique_sellers,
            sol_spent=snap.sol_spent,
            sol_received=snap.sol_received,
            tx_frequency_per_min=snap.tx_frequency_per_min,
            buy_sell_ratio=snap.buy_sell_ratio,
            tx_acceleration=snap.tx_acceleration,
            new_buyer_growth_rate=snap.new_buyer_growth_rate,
            volume_acceleration=snap.volume_acceleration,
            rolling_1m_buys=snap.rolling_1m_buys,
            rolling_1m_sol_volume=snap.rolling_1m_sol_volume,
            selling_pressure_ratio=snap.selling_pressure_ratio,
            price_sol=snap.price_sol,
            price_usd=snap.price_usd,
            market_cap_usd=snap.market_cap_usd,
            bonding_curve_progress_pct=snap.bonding_curve_progress_pct,
            virtual_sol_reserves=snap.virtual_sol_reserves,
            real_sol_reserves=snap.real_sol_reserves,
            exit_liquidity_usd=snap.exit_liquidity_usd,
            graduated=snap.graduated,
            price_source=snap.price_source,
        )
        return snap
