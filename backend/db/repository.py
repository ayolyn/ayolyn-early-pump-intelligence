"""Data access repository for AYOLYN EARLY PUMP INTELLIGENCE.

Provides clean async CRUD operations with duplicate prevention and UTC timestamps.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import desc, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.db.models import (
    CreatorHistory,
    HolderSnapshot,
    OpportunityScore,
    PaperTrade,
    RiskAssessment,
    SettingRecord,
    StrategyPerformance,
    SystemLog,
    TelegramAlert,
    Token,
    TokenObservation,
    TradeObservation,
    Transaction,
    Wallet,
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Repository:
    """Async repository encapsulating all SQLite persistence."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    # --- Tokens ---
    async def create_token_if_not_exists(self, **kwargs: Any) -> tuple[Token, bool]:
        """Insert a token if its mint/signature does not already exist. Returns (token, created)."""
        async with self._sf() as session:
            existing = await session.execute(select(Token).where(Token.mint == kwargs["mint"]))
            token = existing.scalar_one_or_none()
            if token is not None:
                return token, False

            token = Token(**kwargs)
            session.add(token)
            try:
                await session.commit()
                await session.refresh(token)
                return token, True
            except IntegrityError:
                await session.rollback()
                existing = await session.execute(select(Token).where(Token.mint == kwargs["mint"]))
                found = existing.scalar_one()
                return found, False

    async def get_token(self, mint: str) -> Optional[Token]:
        async with self._sf() as session:
            res = await session.execute(select(Token).where(Token.mint == mint))
            return res.scalar_one_or_none()

    async def list_tokens(self, limit: int = 100, offset: int = 0) -> Sequence[Token]:
        async with self._sf() as session:
            res = await session.execute(
                select(Token).order_by(desc(Token.discovered_at)).limit(limit).offset(offset)
            )
            return res.scalars().all()

    async def update_token_fields(self, mint: str, **fields: Any) -> None:
        async with self._sf() as session:
            res = await session.execute(select(Token).where(Token.mint == mint))
            token = res.scalar_one_or_none()
            if token is None:
                return
            for k, v in fields.items():
                if hasattr(token, k):
                    setattr(token, k, v)
            await session.commit()

    async def count_tokens(self) -> int:
        async with self._sf() as session:
            res = await session.execute(select(func.count(Token.id)))
            return int(res.scalar() or 0)

    # --- Transactions ---
    async def add_transaction_if_not_exists(self, **kwargs: Any) -> tuple[Optional[Transaction], bool]:
        async with self._sf() as session:
            existing = await session.execute(
                select(Transaction).where(Transaction.signature == kwargs["signature"])
            )
            tx = existing.scalar_one_or_none()
            if tx is not None:
                return tx, False

            tx = Transaction(**kwargs)
            session.add(tx)
            try:
                await session.commit()
                await session.refresh(tx)
                return tx, True
            except IntegrityError:
                await session.rollback()
                return None, False

    async def get_token_transactions(self, mint: str, limit: int = 500) -> Sequence[Transaction]:
        async with self._sf() as session:
            res = await session.execute(
                select(Transaction)
                .where(Transaction.mint == mint)
                .order_by(Transaction.tx_timestamp.asc())
                .limit(limit)
            )
            return res.scalars().all()

    # --- Token Observations ---
    async def add_token_observation(self, **kwargs: Any) -> TokenObservation:
        async with self._sf() as session:
            obs = TokenObservation(**kwargs)
            session.add(obs)
            await session.commit()
            await session.refresh(obs)
            return obs

    async def get_token_observations(self, mint: str, limit: int = 200) -> Sequence[TokenObservation]:
        async with self._sf() as session:
            res = await session.execute(
                select(TokenObservation)
                .where(TokenObservation.mint == mint)
                .order_by(TokenObservation.observed_at.asc())
                .limit(limit)
            )
            return res.scalars().all()

    async def get_latest_observation(self, mint: str) -> Optional[TokenObservation]:
        async with self._sf() as session:
            res = await session.execute(
                select(TokenObservation)
                .where(TokenObservation.mint == mint)
                .order_by(desc(TokenObservation.observed_at))
                .limit(1)
            )
            return res.scalar_one_or_none()

    # --- Wallets & Creator History ---
    async def upsert_wallet(
        self,
        address: str,
        *,
        funding_source: Optional[str] = None,
        estimated_wallet_age_seconds: Optional[float] = None,
        inc_launches: int = 0,
        inc_participations: int = 0,
        notes: Optional[Dict[str, Any]] = None,
    ) -> Wallet:
        async with self._sf() as session:
            res = await session.execute(select(Wallet).where(Wallet.address == address))
            wallet = res.scalar_one_or_none()
            now = _utcnow()
            if wallet is None:
                wallet = Wallet(
                    address=address,
                    first_seen_at=now,
                    last_seen_at=now,
                    funding_source=funding_source,
                    estimated_wallet_age_seconds=estimated_wallet_age_seconds,
                    total_launches_created=inc_launches,
                    total_early_participations=inc_participations,
                    notes_json=json.dumps(notes) if notes else None,
                )
                session.add(wallet)
            else:
                wallet.last_seen_at = now
                if funding_source and not wallet.funding_source:
                    wallet.funding_source = funding_source
                if estimated_wallet_age_seconds is not None:
                    wallet.estimated_wallet_age_seconds = estimated_wallet_age_seconds
                wallet.total_launches_created += inc_launches
                wallet.total_early_participations += inc_participations
                if notes:
                    wallet.notes_json = json.dumps(notes)
            await session.commit()
            await session.refresh(wallet)
            return wallet

    async def get_wallet(self, address: str) -> Optional[Wallet]:
        async with self._sf() as session:
            res = await session.execute(select(Wallet).where(Wallet.address == address))
            return res.scalar_one_or_none()

    async def upsert_creator_history(self, creator_wallet: str, mint: str, **fields: Any) -> CreatorHistory:
        async with self._sf() as session:
            res = await session.execute(
                select(CreatorHistory).where(
                    CreatorHistory.creator_wallet == creator_wallet,
                    CreatorHistory.mint == mint,
                )
            )
            rec = res.scalar_one_or_none()
            if rec is None:
                rec = CreatorHistory(creator_wallet=creator_wallet, mint=mint, **fields)
                session.add(rec)
            else:
                for k, v in fields.items():
                    if hasattr(rec, k):
                        setattr(rec, k, v)
                rec.updated_at = _utcnow()
            await session.commit()
            await session.refresh(rec)
            return rec

    async def get_creator_history(self, creator_wallet: str) -> Sequence[CreatorHistory]:
        async with self._sf() as session:
            res = await session.execute(
                select(CreatorHistory)
                .where(CreatorHistory.creator_wallet == creator_wallet)
                .order_by(desc(CreatorHistory.launched_at))
            )
            return res.scalars().all()

    # --- Holder Snapshots ---
    async def add_holder_snapshot(self, **kwargs: Any) -> HolderSnapshot:
        async with self._sf() as session:
            snap = HolderSnapshot(**kwargs)
            session.add(snap)
            await session.commit()
            await session.refresh(snap)
            return snap

    async def get_latest_holder_snapshot(self, mint: str) -> Optional[HolderSnapshot]:
        async with self._sf() as session:
            res = await session.execute(
                select(HolderSnapshot)
                .where(HolderSnapshot.mint == mint)
                .order_by(desc(HolderSnapshot.captured_at))
                .limit(1)
            )
            return res.scalar_one_or_none()

    # --- Risk Assessments ---
    async def add_risk_assessment(self, **kwargs: Any) -> RiskAssessment:
        async with self._sf() as session:
            ra = RiskAssessment(**kwargs)
            session.add(ra)
            await session.commit()
            await session.refresh(ra)
            return ra

    async def get_latest_risk_assessment(self, mint: str) -> Optional[RiskAssessment]:
        async with self._sf() as session:
            res = await session.execute(
                select(RiskAssessment)
                .where(RiskAssessment.mint == mint)
                .order_by(desc(RiskAssessment.assessed_at))
                .limit(1)
            )
            return res.scalar_one_or_none()

    # --- Opportunity Scores ---
    async def add_opportunity_score(self, **kwargs: Any) -> OpportunityScore:
        async with self._sf() as session:
            score = OpportunityScore(**kwargs)
            session.add(score)
            await session.commit()
            await session.refresh(score)
            return score

    async def get_latest_opportunity_score(self, mint: str) -> Optional[OpportunityScore]:
        async with self._sf() as session:
            res = await session.execute(
                select(OpportunityScore)
                .where(OpportunityScore.mint == mint)
                .order_by(desc(OpportunityScore.scored_at))
                .limit(1)
            )
            return res.scalar_one_or_none()

    # --- Telegram Alerts ---
    async def alert_exists(self, dedup_key: str) -> bool:
        async with self._sf() as session:
            res = await session.execute(
                select(TelegramAlert.id).where(TelegramAlert.dedup_key == dedup_key)
            )
            return res.scalar_one_or_none() is not None

    async def record_telegram_alert(self, **kwargs: Any) -> Optional[TelegramAlert]:
        async with self._sf() as session:
            alert = TelegramAlert(**kwargs)
            session.add(alert)
            try:
                await session.commit()
                await session.refresh(alert)
                return alert
            except IntegrityError:
                await session.rollback()
                return None

    async def list_alerts(self, limit: int = 100) -> Sequence[TelegramAlert]:
        async with self._sf() as session:
            res = await session.execute(
                select(TelegramAlert).order_by(desc(TelegramAlert.created_at)).limit(limit)
            )
            return res.scalars().all()

    # --- Paper Trades ---
    async def create_paper_trade(self, **kwargs: Any) -> Optional[PaperTrade]:
        async with self._sf() as session:
            trade = PaperTrade(**kwargs)
            session.add(trade)
            try:
                await session.commit()
                await session.refresh(trade)
                return trade
            except IntegrityError:
                await session.rollback()
                return None

    async def update_paper_trade(self, trade_id: int, **fields: Any) -> Optional[PaperTrade]:
        async with self._sf() as session:
            res = await session.execute(select(PaperTrade).where(PaperTrade.id == trade_id))
            trade = res.scalar_one_or_none()
            if trade is None:
                return None
            for k, v in fields.items():
                if hasattr(trade, k):
                    setattr(trade, k, v)
            await session.commit()
            await session.refresh(trade)
            return trade

    async def list_paper_trades(
        self,
        *,
        status: Optional[str] = None,
        strategy: Optional[str] = None,
        limit: int = 500,
    ) -> Sequence[PaperTrade]:
        async with self._sf() as session:
            stmt = select(PaperTrade).order_by(desc(PaperTrade.entry_timestamp)).limit(limit)
            if status:
                stmt = stmt.where(PaperTrade.status == status)
            if strategy:
                stmt = stmt.where(PaperTrade.strategy == strategy)
            res = await session.execute(stmt)
            return res.scalars().all()

    async def add_trade_observation(self, **kwargs: Any) -> TradeObservation:
        async with self._sf() as session:
            obs = TradeObservation(**kwargs)
            session.add(obs)
            await session.commit()
            await session.refresh(obs)
            return obs

    async def save_strategy_performance(self, **kwargs: Any) -> StrategyPerformance:
        async with self._sf() as session:
            sp = StrategyPerformance(**kwargs)
            session.add(sp)
            await session.commit()
            await session.refresh(sp)
            return sp

    # --- System Logs ---
    async def add_system_log(
        self,
        level: str,
        component: str,
        event_type: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> SystemLog:
        async with self._sf() as session:
            log = SystemLog(
                level=level.upper(),
                component=component,
                event_type=event_type,
                message=message,
                details_json=json.dumps(details, default=str) if details else None,
            )
            session.add(log)
            await session.commit()
            await session.refresh(log)
            return log

    async def list_system_logs(
        self,
        *,
        level: Optional[str] = None,
        limit: int = 100,
    ) -> Sequence[SystemLog]:
        async with self._sf() as session:
            stmt = select(SystemLog).order_by(desc(SystemLog.created_at)).limit(limit)
            if level:
                stmt = stmt.where(SystemLog.level == level.upper())
            res = await session.execute(stmt)
            return res.scalars().all()

    # --- Runtime Settings ---
    async def set_setting(self, key: str, value: Any) -> SettingRecord:
        async with self._sf() as session:
            res = await session.execute(select(SettingRecord).where(SettingRecord.key == key))
            rec = res.scalar_one_or_none()
            encoded = json.dumps(value)
            if rec is None:
                rec = SettingRecord(key=key, value_json=encoded)
                session.add(rec)
            else:
                rec.value_json = encoded
                rec.updated_at = _utcnow()
            await session.commit()
            await session.refresh(rec)
            return rec

    async def get_all_settings(self) -> Dict[str, Any]:
        async with self._sf() as session:
            res = await session.execute(select(SettingRecord))
            out: Dict[str, Any] = {}
            for rec in res.scalars().all():
                try:
                    out[rec.key] = json.loads(rec.value_json)
                except json.JSONDecodeError:
                    out[rec.key] = rec.value_json
            return out
