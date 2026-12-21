"""Module 7: Realistic Simulated Paper-Trading Engine ($0 Real Money).

Non-negotiable rules:
- Virtual starting balance: $100 (configurable), position size: $5, max 5 concurrent open positions per strategy.
- NEVER signs transactions, connects wallets, or executes live trades.
- Entry occurs strictly AFTER the alert using the first valid executable quote after alert_timestamp.
- Models slippage, liquidity-based price impact, and trading fees on both entry and exit.
- Runs 4 independent exit strategies side-by-side on identical qualifying signals:
  * STRATEGY_A: Stop-loss -20%, Take-profit +40%
  * STRATEGY_B: Trailing profit activated at +20%, exit on configurable trailing drawdown (default 12%)
  * STRATEGY_C: Time-based exit after 15 minutes
  * STRATEGY_D: Maximum holding period of 60 minutes
- If a reliable executable exit quote is unavailable when exit is triggered, marks position
  as 'unverifiable_exit' instead of assuming it could have been sold.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from backend.config import StrategyConfig
from backend.db.models import PaperTrade
from backend.db.repository import Repository

logger = logging.getLogger(__name__)

STRATEGIES = ("STRATEGY_A", "STRATEGY_B", "STRATEGY_C", "STRATEGY_D")


@dataclass
class ExecutableQuote:
    price_usd: float
    quoted_at: datetime
    data_source: str
    exit_liquidity_usd: Optional[float] = None


def compute_execution_costs(
    *,
    quote_price_usd: float,
    notional_usd: float,
    side: str,  # "buy" | "sell"
    slippage_bps: float,
    fee_bps: float,
    price_impact_coeff: float,
    exit_liquidity_usd: Optional[float],
) -> Tuple[float, float, float]:
    """Return (effective_price_usd, fee_usd, slippage_and_impact_usd).

    Price impact scales with notional / exit_liquidity_usd when liquidity is known,
    or falls back to an extra conservative 100 bps impact when liquidity is low/unknown.
    """
    slippage_rate = slippage_bps / 10_000.0
    if exit_liquidity_usd and exit_liquidity_usd > 0:
        impact_rate = min(0.25, price_impact_coeff * (notional_usd / exit_liquidity_usd))
    else:
        impact_rate = 0.01  # conservative 1% fallback impact when pool depth unknown

    total_adverse_rate = min(0.50, slippage_rate + impact_rate)
    fee_usd = round(notional_usd * (fee_bps / 10_000.0), 6)
    slippage_usd = round(notional_usd * total_adverse_rate, 6)

    if side == "buy":
        effective_price = quote_price_usd * (1.0 + total_adverse_rate)
    else:
        effective_price = max(1e-12, quote_price_usd * (1.0 - total_adverse_rate))
    return effective_price, fee_usd, slippage_usd


class PaperTradingEngine:
    """Manages independent simulated positions across Strategies A, B, C, and D."""

    def __init__(
        self,
        repo: Repository,
        *,
        starting_balance_usd: float = 100.0,
        position_size_usd: float = 5.0,
        max_concurrent_positions: int = 5,
        slippage_bps: float = 150.0,
        fee_bps: float = 100.0,
        price_impact_coeff: float = 0.5,
        strategy_config: Optional[StrategyConfig] = None,
    ) -> None:
        self.repo = repo
        self.starting_balance_usd = starting_balance_usd
        self.position_size_usd = position_size_usd
        self.max_concurrent_positions = max_concurrent_positions
        self.slippage_bps = slippage_bps
        self.fee_bps = fee_bps
        self.price_impact_coeff = price_impact_coeff
        self.strategy_config = strategy_config or StrategyConfig()

    async def get_strategy_cash_balance(self, strategy: str) -> float:
        """Compute remaining virtual cash for a strategy: start - open_cost + closed_net_pnl."""
        trades = await self.repo.list_paper_trades(strategy=strategy, limit=10_000)
        balance = self.starting_balance_usd
        for t in trades:
            if t.status == "open":
                balance -= t.position_size_usd
            elif t.status == "closed" and t.realised_pnl_usd is not None:
                balance += t.realised_pnl_usd
            elif t.status == "unverifiable_exit":
                # Conservative: treat unverifiable exit as capital locked/unrecovered
                balance -= t.position_size_usd
        return round(balance, 4)

    async def open_positions_for_signal(
        self,
        *,
        mint: str,
        alert_timestamp: datetime,
        quote: ExecutableQuote,
        token_age_seconds: float,
        opportunity_score: float,
        risk_classification: str,
        strategies: Tuple[str, ...] = STRATEGIES,
    ) -> List[PaperTrade]:
        """Open independent simulated positions for each configured strategy after an alert."""
        if alert_timestamp.tzinfo is None:
            alert_timestamp = alert_timestamp.replace(tzinfo=timezone.utc)
        q_time = quote.quoted_at
        if q_time.tzinfo is None:
            q_time = q_time.replace(tzinfo=timezone.utc)

        # Enforce: entry MUST occur strictly at or after the alert (never backfill launch price)
        if q_time < alert_timestamp:
            logger.warning(
                "Rejected paper entry for %s: quote timestamp %s precedes alert %s",
                mint,
                q_time.isoformat(),
                alert_timestamp.isoformat(),
            )
            return []

        if quote.price_usd <= 0:
            return []

        opened: List[PaperTrade] = []
        for strat in strategies:
            open_trades = await self.repo.list_paper_trades(status="open", strategy=strat)
            if len(open_trades) >= self.max_concurrent_positions:
                logger.info(
                    "Skipping %s entry for %s: max concurrent positions (%d) reached",
                    strat,
                    mint,
                    self.max_concurrent_positions,
                )
                continue
            if any(t.mint == mint for t in open_trades):
                continue

            cash = await self.get_strategy_cash_balance(strat)
            if cash < self.position_size_usd:
                logger.info(
                    "Skipping %s entry for %s: insufficient virtual cash ($%.2f < $%.2f)",
                    strat,
                    mint,
                    cash,
                    self.position_size_usd,
                )
                continue

            eff_price, fee_usd, slip_usd = compute_execution_costs(
                quote_price_usd=quote.price_usd,
                notional_usd=self.position_size_usd,
                side="buy",
                slippage_bps=self.slippage_bps,
                fee_bps=self.fee_bps,
                price_impact_coeff=self.price_impact_coeff,
                exit_liquidity_usd=quote.exit_liquidity_usd,
            )
            net_invested = max(0.0, self.position_size_usd - fee_usd)
            token_qty = net_invested / eff_price

            trade = await self.repo.create_paper_trade(
                mint=mint,
                strategy=strat,
                status="open",
                alert_timestamp=alert_timestamp,
                entry_timestamp=q_time,
                position_size_usd=self.position_size_usd,
                entry_quote_price_usd=quote.price_usd,
                entry_price_usd=eff_price,
                entry_data_source=quote.data_source,
                token_quantity=token_qty,
                entry_fee_usd=fee_usd,
                entry_slippage_usd=slip_usd,
                current_price_usd=quote.price_usd,
                highest_price_usd=eff_price,
                lowest_price_usd=eff_price,
                max_unrealised_profit_usd=0.0,
                max_unrealised_loss_usd=0.0,
                unrealised_pnl_usd=round(-fee_usd - slip_usd, 4),
                trailing_activated=False,
                entry_token_age_seconds=token_age_seconds,
                entry_opportunity_score=opportunity_score,
                entry_risk_classification=risk_classification,
            )
            if trade is not None:
                opened.append(trade)
        return opened

    async def evaluate_open_trades(
        self,
        mint: str,
        quote: Optional[ExecutableQuote],
        *,
        now: Optional[datetime] = None,
    ) -> List[PaperTrade]:
        """Update mark-to-market metrics and check exit rules for all open trades on `mint`.

        Returns list of trades that closed (or became unverifiable_exit) during this tick.
        """
        ref_now = now or datetime.now(timezone.utc)
        open_trades = [t for t in await self.repo.list_paper_trades(status="open") if t.mint == mint]
        closed_this_tick: List[PaperTrade] = []

        for trade in open_trades:
            entry_ts = trade.entry_timestamp
            if entry_ts.tzinfo is None:
                entry_ts = entry_ts.replace(tzinfo=timezone.utc)
            hold_minutes = max(0.0, (ref_now - entry_ts).total_seconds() / 60.0)

            cfg = self.strategy_config

            # Handle missing/unverifiable exit quote on time-expired positions
            if quote is None or quote.price_usd <= 0:
                time_expired = (
                    (trade.strategy == "STRATEGY_C" and hold_minutes >= cfg.strategy_c_exit_minutes)
                    or (trade.strategy == "STRATEGY_D" and hold_minutes >= cfg.strategy_d_max_hold_minutes)
                    or (hold_minutes >= cfg.strategy_d_max_hold_minutes)
                )
                if time_expired:
                    updated = await self.repo.update_paper_trade(
                        trade.id,
                        status="unverifiable_exit",
                        exit_timestamp=ref_now,
                        exit_reason="Unable to verify execution: no reliable executable exit quote available",
                    )
                    if updated:
                        closed_this_tick.append(updated)
                continue

            # Valid quote available — compute mark-to-market PnL (gross quote vs entry_price)
            spot = quote.price_usd
            highest = max(trade.highest_price_usd, spot)
            lowest = min(trade.lowest_price_usd, spot)

            # Estimate immediate net exit value if closed now
            est_exit_price, est_exit_fee, est_exit_slip = compute_execution_costs(
                quote_price_usd=spot,
                notional_usd=trade.token_quantity * spot,
                side="sell",
                slippage_bps=self.slippage_bps,
                fee_bps=self.fee_bps,
                price_impact_coeff=self.price_impact_coeff,
                exit_liquidity_usd=quote.exit_liquidity_usd,
            )
            net_exit_value = (trade.token_quantity * est_exit_price) - est_exit_fee
            unrealised_pnl_usd = round(net_exit_value - trade.position_size_usd, 4)
            unrealised_pnl_pct = round((unrealised_pnl_usd / trade.position_size_usd) * 100.0, 2)

            # Raw price return relative to effective entry price (used for SL/TP/Trailing triggers)
            price_return_pct = ((spot - trade.entry_price_usd) / trade.entry_price_usd) * 100.0

            max_profit = max(trade.max_unrealised_profit_usd, unrealised_pnl_usd)
            max_loss = min(trade.max_unrealised_loss_usd, unrealised_pnl_usd)
            trailing_active = trade.trailing_activated

            exit_reason: Optional[str] = None

            if trade.strategy == "STRATEGY_A":
                if price_return_pct <= cfg.strategy_a_stop_loss_pct:
                    exit_reason = f"Stop-loss triggered ({price_return_pct:.1f}% <= {cfg.strategy_a_stop_loss_pct:.1f}%)"
                elif price_return_pct >= cfg.strategy_a_take_profit_pct:
                    exit_reason = f"Take-profit triggered ({price_return_pct:.1f}% >= +{cfg.strategy_a_take_profit_pct:.1f}%)"

            elif trade.strategy == "STRATEGY_B":
                if price_return_pct >= cfg.strategy_b_activation_pct:
                    trailing_active = True
                if trailing_active:
                    drawdown_from_peak_pct = ((highest - spot) / highest) * 100.0 if highest > 0 else 0.0
                    if drawdown_from_peak_pct >= cfg.strategy_b_trailing_drawdown_pct:
                        exit_reason = (
                            f"Trailing-profit exit ({drawdown_from_peak_pct:.1f}% drawdown from peak ${highest:.8f})"
                        )
                elif price_return_pct <= cfg.strategy_b_hard_stop_loss_pct:
                    exit_reason = f"Hard stop-loss triggered ({price_return_pct:.1f}%)"

            elif trade.strategy == "STRATEGY_C":
                if hold_minutes >= cfg.strategy_c_exit_minutes:
                    exit_reason = f"Time-based exit ({hold_minutes:.1f}m >= {cfg.strategy_c_exit_minutes}m)"

            elif trade.strategy == "STRATEGY_D":
                if hold_minutes >= cfg.strategy_d_max_hold_minutes:
                    exit_reason = f"Max holding period exit ({hold_minutes:.1f}m >= {cfg.strategy_d_max_hold_minutes}m)"

            await self.repo.add_trade_observation(
                trade_id=trade.id,
                observed_at=ref_now,
                price_usd=spot,
                unrealised_pnl_usd=unrealised_pnl_usd,
                unrealised_pnl_pct=unrealised_pnl_pct,
                price_source=quote.data_source,
            )

            if exit_reason is not None:
                updated = await self.repo.update_paper_trade(
                    trade.id,
                    status="closed",
                    exit_timestamp=ref_now,
                    current_price_usd=spot,
                    exit_price_usd=est_exit_price,
                    exit_fee_usd=est_exit_fee,
                    exit_slippage_usd=est_exit_slip,
                    highest_price_usd=highest,
                    lowest_price_usd=lowest,
                    max_unrealised_profit_usd=max_profit,
                    max_unrealised_loss_usd=max_loss,
                    unrealised_pnl_usd=0.0,
                    realised_pnl_usd=unrealised_pnl_usd,
                    realised_pnl_pct=unrealised_pnl_pct,
                    exit_reason=exit_reason,
                    trailing_activated=trailing_active,
                )
                if updated:
                    closed_this_tick.append(updated)
            else:
                await self.repo.update_paper_trade(
                    trade.id,
                    current_price_usd=spot,
                    highest_price_usd=highest,
                    lowest_price_usd=lowest,
                    max_unrealised_profit_usd=max_profit,
                    max_unrealised_loss_usd=max_loss,
                    unrealised_pnl_usd=unrealised_pnl_usd,
                    trailing_activated=trailing_active,
                )

        return closed_this_tick
