"""Module 5: Transparent 100-Point Opportunity Scoring Engine.

Rules:
- Configurable weights via ScoringWeights (default total: 100).
- Never awards points for unavailable/NULL information.
- Distinguishes unique buyers from repeated wallets.
- Penalizes wash trading and artificial volume.
- Applies hard risk rejection overrides before issuing opportunity alerts.
- Generates a clear human-readable explanation and per-category breakdown.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from backend.config import ScoringWeights
from backend.db.repository import Repository
from backend.intelligence.wallet_analyzer import WalletIntelligenceReport
from backend.monitoring.token_monitor import TokenMetricsSnapshot
from backend.risk.risk_engine import RiskEvaluation

CLASS_IGNORE = "IGNORE"
CLASS_WATCHLIST = "WATCHLIST"
CLASS_OPPORTUNITY = "OPPORTUNITY ALERT"
CLASS_HIGH_PRIORITY = "HIGH-PRIORITY REVIEW"


@dataclass
class ComponentScore:
    name: str
    score: float
    max_score: float
    reason: str


@dataclass
class OpportunityEvaluation:
    mint: str
    total_score: float
    raw_score_before_risk: float
    classification: str
    overridden_by_risk: bool
    breakdown: List[ComponentScore] = field(default_factory=list)
    explanation: str = ""


class OpportunityScorer:
    """Calculates a transparent 0-100 opportunity score with configurable weights."""

    def __init__(
        self,
        weights: Optional[ScoringWeights] = None,
        *,
        watchlist_threshold: float = 50.0,
        opportunity_threshold: float = 70.0,
        high_priority_threshold: float = 85.0,
    ) -> None:
        self.weights = weights or ScoringWeights()
        self.watchlist_threshold = watchlist_threshold
        self.opportunity_threshold = opportunity_threshold
        self.high_priority_threshold = high_priority_threshold

    def score(
        self,
        metrics: TokenMetricsSnapshot,
        wallet_intel: WalletIntelligenceReport,
        risk: RiskEvaluation,
        *,
        social_signals_count: Optional[int] = None,
    ) -> OpportunityEvaluation:
        w = self.weights
        components: List[ComponentScore] = []

        # 1. Trading volume & acceleration (default 20 pts)
        vol_max = w.trading_volume_acceleration
        total_sol_vol = metrics.sol_spent + metrics.sol_received
        wash_penalty = 0.5 if wallet_intel.wash_trade_suspect_wallets else 1.0
        if metrics.total_buys >= 10 and metrics.unique_buyers > 0 and (metrics.total_buys / metrics.unique_buyers) >= 4.0:
            wash_penalty *= 0.5

        if total_sol_vol <= 0:
            vol_pts = 0.0
            vol_reason = "No SOL trading volume observed."
        else:
            # 25+ SOL early volume gets full base share (70%), positive acceleration gets remaining 30%
            base_ratio = min(1.0, total_sol_vol / 25.0)
            accel_ratio = 0.0
            if metrics.volume_acceleration is not None and metrics.volume_acceleration > 0:
                accel_ratio = min(1.0, metrics.volume_acceleration / 10.0)
            elif metrics.rolling_1m_sol_volume > 0:
                accel_ratio = min(1.0, metrics.rolling_1m_sol_volume / 10.0)
            vol_pts = round(vol_max * (0.7 * base_ratio + 0.3 * accel_ratio) * wash_penalty, 2)
            vol_reason = (
                f"{total_sol_vol:.2f} SOL volume (1m: {metrics.rolling_1m_sol_volume:.2f} SOL)"
                + (" [wash/repeat discount applied]" if wash_penalty < 1.0 else "")
            )
        components.append(ComponentScore("trading_volume_acceleration", vol_pts, vol_max, vol_reason))

        # 2. Unique buyer growth (default 20 pts)
        ub_max = w.unique_buyer_growth
        if metrics.unique_buyers <= 0:
            ub_pts = 0.0
            ub_reason = "No unique buyers observed."
        else:
            # 30+ unique buyers gets full base share (75%); positive growth rate gets remaining 25%
            ub_base = min(1.0, metrics.unique_buyers / 30.0)
            growth_bonus = 0.0
            if metrics.new_buyer_growth_rate is not None and metrics.new_buyer_growth_rate > 0:
                growth_bonus = min(1.0, metrics.new_buyer_growth_rate / 12.0)
            elif metrics.unique_buyers >= 10 and metrics.token_age_seconds <= 180:
                growth_bonus = min(1.0, (metrics.unique_buyers / (metrics.token_age_seconds / 60.0)) / 12.0)
            ub_pts = round(ub_max * (0.75 * ub_base + 0.25 * growth_bonus), 2)
            ub_reason = f"{metrics.unique_buyers} unique buyers ({metrics.total_buys} total buys)."
        components.append(ComponentScore("unique_buyer_growth", ub_pts, ub_max, ub_reason))

        # 3. Buy/sell activity (default 15 pts)
        bs_max = w.buy_sell_activity
        if metrics.buy_sell_ratio is None or metrics.total_buys == 0:
            bs_pts = 0.0
            bs_reason = "Buy/sell ratio unavailable or zero buys."
        else:
            # Healthy buy/sell ratio >= 2.0 with low selling pressure (< 35%)
            ratio_score = min(1.0, metrics.buy_sell_ratio / 3.0)
            sell_pressure = metrics.selling_pressure_ratio if metrics.selling_pressure_ratio is not None else 0.5
            pressure_factor = max(0.0, 1.0 - max(0.0, sell_pressure - 0.25) * 1.5)
            bs_pts = round(bs_max * ratio_score * pressure_factor, 2)
            bs_reason = f"Buy/sell ratio {metrics.buy_sell_ratio:.2f} (sell vol share {sell_pressure * 100:.0f}%)."
        components.append(ComponentScore("buy_sell_activity", bs_pts, bs_max, bs_reason))

        # 4. Holder distribution (default 15 pts) — 0 pts if unavailable
        hd_max = w.holder_distribution
        if not wallet_intel.holder_data_available or wallet_intel.top10_holder_pct is None:
            hd_pts = 0.0
            hd_reason = "Holder concentration unavailable (0 pts awarded)."
        else:
            top10 = wallet_intel.top10_holder_pct
            if top10 <= 25.0:
                hd_ratio = 1.0
            elif top10 <= 45.0:
                hd_ratio = 0.7
            elif top10 <= 60.0:
                hd_ratio = 0.3
            else:
                hd_ratio = 0.0
            if wallet_intel.highest_cluster_confidence in ("MEDIUM", "HIGH"):
                hd_ratio *= 0.4
            hd_pts = round(hd_max * hd_ratio, 2)
            hd_reason = f"Top-10 concentration {top10:.1f}%."
        components.append(ComponentScore("holder_distribution", hd_pts, hd_max, hd_reason))

        # 5. Creator wallet history (default 10 pts)
        cr_max = w.creator_wallet_history
        if wallet_intel.creator_sold_current_token or wallet_intel.creator_early_dump_count > 0:
            cr_pts = 0.0
            cr_reason = "Creator sold early or has prior early-dump history."
        elif wallet_intel.creator_holding_pct is None:
            # Neutral partial credit only if creator has clean observed launch history, else 0 for unknown holdings
            cr_pts = 0.0
            cr_reason = "Creator holding percentage unavailable (0 pts awarded)."
        else:
            hold = wallet_intel.creator_holding_pct
            if hold <= 8.0 and wallet_intel.creator_previous_launches <= 3:
                cr_ratio = 1.0
            elif hold <= 15.0:
                cr_ratio = 0.6
            else:
                cr_ratio = 0.1
            cr_pts = round(cr_max * cr_ratio, 2)
            cr_reason = (
                f"Creator holds {hold:.1f}%, {wallet_intel.creator_previous_launches} prior launches, no early dump."
            )
        components.append(ComponentScore("creator_wallet_history", cr_pts, cr_max, cr_reason))

        # 6. Liquidity & exit conditions (default 10 pts)
        liq_max = w.liquidity_exit_conditions
        if metrics.exit_liquidity_usd is None:
            liq_pts = 0.0
            liq_reason = "Exit liquidity unavailable (0 pts awarded)."
        else:
            liq = metrics.exit_liquidity_usd
            # $5,000+ exit liquidity receives full marks
            liq_ratio = min(1.0, liq / 5000.0)
            liq_pts = round(liq_max * liq_ratio, 2)
            liq_reason = f"Estimated exit liquidity ${liq:,.0f}."
        components.append(ComponentScore("liquidity_exit_conditions", liq_pts, liq_max, liq_reason))

        # 7. Organic community activity (default 10 pts) — 0 pts if unavailable
        soc_max = w.organic_community_activity
        if social_signals_count is None or social_signals_count <= 0:
            soc_pts = 0.0
            soc_reason = "Verified community/social links unavailable (0 pts awarded)."
        else:
            # 3 verified social channels (e.g. X, Telegram, Website) = full marks
            soc_ratio = min(1.0, social_signals_count / 3.0)
            soc_pts = round(soc_max * soc_ratio, 2)
            soc_reason = f"{social_signals_count} verified social/metadata channels found."
        components.append(ComponentScore("organic_community_activity", soc_pts, soc_max, soc_reason))

        raw_score = round(min(100.0, sum(c.score for c in components)), 2)

        # Apply risk rejection override BEFORE issuing opportunity alerts
        overridden = False
        if risk.hard_rejected:
            overridden = True
            total_score = min(raw_score, 49.0)
            classification = CLASS_IGNORE
        else:
            total_score = raw_score
            if total_score >= self.high_priority_threshold:
                classification = CLASS_HIGH_PRIORITY
            elif total_score >= self.opportunity_threshold:
                classification = CLASS_OPPORTUNITY
            elif total_score >= self.watchlist_threshold:
                classification = CLASS_WATCHLIST
            else:
                classification = CLASS_IGNORE

        explanation_lines = [
            f"{c.name}: {c.score:.1f}/{c.max_score:.0f} — {c.reason}" for c in components
        ]
        if overridden:
            explanation_lines.append(
                f"RISK OVERRIDE: Hard-rejected ({risk.classification}) — "
                + "; ".join(risk.hard_rejection_reasons)
            )

        return OpportunityEvaluation(
            mint=metrics.mint,
            total_score=total_score,
            raw_score_before_risk=raw_score,
            classification=classification,
            overridden_by_risk=overridden,
            breakdown=components,
            explanation=" | ".join(explanation_lines),
        )

    async def score_and_persist(
        self,
        repo: Repository,
        metrics: TokenMetricsSnapshot,
        wallet_intel: WalletIntelligenceReport,
        risk: RiskEvaluation,
        *,
        social_signals_count: Optional[int] = None,
    ) -> OpportunityEvaluation:
        ev = self.score(
            metrics,
            wallet_intel,
            risk,
            social_signals_count=social_signals_count,
        )
        await repo.add_opportunity_score(
            mint=ev.mint,
            total_score=ev.total_score,
            classification=ev.classification,
            raw_score_before_risk=ev.raw_score_before_risk,
            overridden_by_risk=ev.overridden_by_risk,
            breakdown_json=json.dumps([c.__dict__ for c in ev.breakdown]),
            explanation=ev.explanation,
        )
        return ev
