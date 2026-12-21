"""SQLAlchemy ORM models for all 14 required SQLite tables.

All timestamps are stored in UTC. Missing/unavailable market data is stored as
explicit NULL rather than fabricated zeros.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.db.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Token(Base):
    """1. Newly discovered Pump.fun tokens."""

    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    symbol: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    uri: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    bonding_curve: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    creator_wallet: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    creation_signature: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    creation_slot: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    discovery_age_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    total_supply: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    graduated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="monitoring", nullable=False, index=True)
    # Metadata/socials availability (JSON string)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class TokenObservation(Base):
    """2. Periodic time-series observations of token activity and metrics."""

    __tablename__ = "token_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    window_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    token_age_seconds: Mapped[float] = mapped_column(Float, nullable=False)

    # Transaction metrics
    total_buys: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_sells: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unique_buyers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unique_sellers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sol_spent: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    sol_received: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tx_frequency_per_min: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    buy_sell_ratio: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Momentum metrics
    tx_acceleration: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    new_buyer_growth_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    volume_acceleration: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    rolling_1m_buys: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rolling_1m_sol_volume: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    selling_pressure_ratio: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Token & Market metrics (explicit NULL when unavailable)
    price_sol: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    market_cap_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bonding_curve_progress_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    virtual_sol_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    real_sol_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_liquidity_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    graduated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    price_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    __table_args__ = (Index("ix_token_obs_mint_time", "mint", "observed_at"),)


class Transaction(Base):
    """3. Individual on-chain buy/sell/create transactions for monitored tokens."""

    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    signature: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    tx_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    side: Mapped[str] = mapped_column(String(16), nullable=False)  # buy | sell | create
    wallet: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sol_amount: Mapped[float] = mapped_column(Float, nullable=False)
    token_amount: Mapped[float] = mapped_column(Float, nullable=False)
    price_sol: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    virtual_sol_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    virtual_token_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    real_sol_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    real_token_reserves: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_creator: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="onchain_event", nullable=False)

    __table_args__ = (Index("ix_tx_mint_time", "mint", "tx_timestamp"),)


class Wallet(Base):
    """4. Observed Solana wallets (creators and early traders)."""

    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    address: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    estimated_wallet_age_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    funding_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    total_launches_created: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_early_participations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class CreatorHistory(Base):
    """5. Creator-to-token launch history and selling behavior."""

    __tablename__ = "creator_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    creator_wallet: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    launched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    creator_initial_buy_sol: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    creator_sold_tokens: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    creator_sell_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    creator_holding_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    dumped_early: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("creator_wallet", "mint", name="uq_creator_mint"),)


class HolderSnapshot(Base):
    """6. Token holder concentration snapshots."""

    __tablename__ = "holder_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    top1_holder_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    top5_holder_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    top10_holder_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    creator_holding_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    holders_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    data_status: Mapped[str] = mapped_column(String(32), default="available", nullable=False)


class RiskAssessment(Base):
    """7. Dedicated risk engine evaluations."""

    __tablename__ = "risk_assessments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    assessed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    # LOW RISK SIGNALS | MODERATE RISK SIGNALS | HIGH RISK SIGNALS | INSUFFICIENT DATA
    hard_rejected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    hard_rejection_reasons_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    risk_flags_json: Mapped[str] = mapped_column(Text, nullable=False)
    wallet_cluster_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cluster_confidence: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    missing_fields_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)


class OpportunityScore(Base):
    """8. Transparent 0-100 opportunity score evaluations."""

    __tablename__ = "opportunity_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    scored_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    total_score: Mapped[float] = mapped_column(Float, nullable=False)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    # IGNORE | WATCHLIST | OPPORTUNITY ALERT | HIGH-PRIORITY REVIEW
    raw_score_before_risk: Mapped[float] = mapped_column(Float, nullable=False)
    overridden_by_risk: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    breakdown_json: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)


class TelegramAlert(Base):
    """9. Telegram notification log with deduplication per (mint, category)."""

    __tablename__ = "telegram_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    # new_token | watchlist | opportunity | high_priority | risk_warning | paper_entry | paper_exit | daily_summary
    dedup_key: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    message_text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)  # sent | failed | skipped_unconfigured
    telegram_message_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class PaperTrade(Base):
    """10. Simulated paper-trading positions (NO REAL FUNDS)."""

    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mint: Mapped[str] = mapped_column(String(64), ForeignKey("tokens.mint"), nullable=False, index=True)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # STRATEGY_A | STRATEGY_B | STRATEGY_C | STRATEGY_D
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False, index=True)
    # open | closed | unverifiable_exit

    alert_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entry_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    exit_timestamp: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    position_size_usd: Mapped[float] = mapped_column(Float, nullable=False)
    entry_quote_price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    entry_price_usd: Mapped[float] = mapped_column(Float, nullable=False)  # after slippage + impact
    entry_data_source: Mapped[str] = mapped_column(String(64), nullable=False)
    token_quantity: Mapped[float] = mapped_column(Float, nullable=False)
    entry_fee_usd: Mapped[float] = mapped_column(Float, nullable=False)
    entry_slippage_usd: Mapped[float] = mapped_column(Float, nullable=False)

    current_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_fee_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_slippage_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    highest_price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    lowest_price_usd: Mapped[float] = mapped_column(Float, nullable=False)
    max_unrealised_profit_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_unrealised_loss_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unrealised_pnl_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    realised_pnl_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    realised_pnl_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    exit_reason: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    trailing_activated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # Snapshot metadata at entry for analytics segmentation
    entry_token_age_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    entry_opportunity_score: Mapped[float] = mapped_column(Float, nullable=False)
    entry_risk_classification: Mapped[str] = mapped_column(String(32), nullable=False)

    __table_args__ = (
        UniqueConstraint("mint", "strategy", "alert_timestamp", name="uq_trade_mint_strategy_alert"),
    )


class TradeObservation(Base):
    """11. Mark-to-market price observations for open paper trades."""

    __tablename__ = "trade_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trade_id: Mapped[int] = mapped_column(Integer, ForeignKey("paper_trades.id"), nullable=False, index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unrealised_pnl_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unrealised_pnl_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    price_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class StrategyPerformance(Base):
    """12. Aggregated performance snapshots per strategy and period."""

    __tablename__ = "strategy_performance"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    strategy: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    period: Mapped[str] = mapped_column(String(32), nullable=False)  # all_time | daily | weekly | monthly
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    total_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    winning_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    losing_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unverifiable_trades: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    win_rate_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_profit_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_loss_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    net_pnl_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    max_drawdown_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_hold_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class SystemLog(Base):
    """13. Structured system health, API error, and rate-limit warning logs."""

    __tablename__ = "system_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
    level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    component: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    details_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class SettingRecord(Base):
    """14. Persistent runtime-configurable settings (non-secret only)."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
