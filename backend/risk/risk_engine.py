"""Module 4: Dedicated Risk Detection Engine.

Classifications:
- LOW RISK SIGNALS
- MODERATE RISK SIGNALS
- HIGH RISK SIGNALS
- INSUFFICIENT DATA

Hard rejection rules override opportunity scores. Missing critical risk data
must never silently pass as LOW RISK.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import List, Optional

from backend.db.repository import Repository
from backend.intelligence.wallet_analyzer import WalletIntelligenceReport
from backend.monitoring.token_monitor import TokenMetricsSnapshot

RISK_LOW = "LOW RISK SIGNALS"
RISK_MODERATE = "MODERATE RISK SIGNALS"
RISK_HIGH = "HIGH RISK SIGNALS"
RISK_INSUFFICIENT = "INSUFFICIENT DATA"


@dataclass
class RiskEvaluation:
    mint: str
    classification: str
    hard_rejected: bool
    hard_rejection_reasons: List[str] = field(default_factory=list)
    risk_flags: List[str] = field(default_factory=list)
    missing_fields: List[str] = field(default_factory=list)
    wallet_cluster_summary: str = ""
    cluster_confidence: Optional[str] = None
    summary: str = ""


class RiskEngine:
    """Evaluates on-chain, holder, liquidity, and wallet-cluster risk signals."""

    def __init__(
        self,
        *,
        max_creator_holding_pct: float = 15.0,
        hard_reject_creator_holding_pct: float = 30.0,
        max_top10_holder_pct: float = 45.0,
        hard_reject_top10_holder_pct: float = 70.0,
        min_exit_liquidity_usd: float = 1500.0,
        hard_reject_exit_liquidity_usd: float = 400.0,
    ) -> None:
        self.max_creator_holding_pct = max_creator_holding_pct
        self.hard_reject_creator_holding_pct = hard_reject_creator_holding_pct
        self.max_top10_holder_pct = max_top10_holder_pct
        self.hard_reject_top10_holder_pct = hard_reject_top10_holder_pct
        self.min_exit_liquidity_usd = min_exit_liquidity_usd
        self.hard_reject_exit_liquidity_usd = hard_reject_exit_liquidity_usd

    def evaluate(
        self,
        metrics: TokenMetricsSnapshot,
        wallet_intel: WalletIntelligenceReport,
    ) -> RiskEvaluation:
        flags: List[str] = []
        hard_reasons: List[str] = []
        missing: List[str] = []

        # 1. Check critical data availability
        if metrics.price_usd is None and metrics.price_sol is None:
            missing.append("token_price")
        if metrics.exit_liquidity_usd is None:
            missing.append("exit_liquidity_usd")
        if not wallet_intel.holder_data_available or wallet_intel.top10_holder_pct is None:
            missing.append("holder_concentration")

        # 2. Creator dumping & creator ownership
        if wallet_intel.creator_sold_current_token:
            hard_reasons.append("Creator sold tokens during early launch window")
            flags.append("CREATOR_DUMPING")
        if wallet_intel.creator_early_dump_count >= 2:
            hard_reasons.append(
                f"Serial creator early-dump history ({wallet_intel.creator_early_dump_count} prior dumps)"
            )
            flags.append("SERIAL_CREATOR_DUMPER")

        if wallet_intel.creator_holding_pct is not None:
            if wallet_intel.creator_holding_pct >= self.hard_reject_creator_holding_pct:
                hard_reasons.append(
                    f"Extreme creator ownership ({wallet_intel.creator_holding_pct:.1f}% >= {self.hard_reject_creator_holding_pct:.0f}%)"
                )
                flags.append("EXTREME_CREATOR_OWNERSHIP")
            elif wallet_intel.creator_holding_pct >= self.max_creator_holding_pct:
                flags.append(f"HIGH_CREATOR_OWNERSHIP ({wallet_intel.creator_holding_pct:.1f}%)")

        # 3. Holder concentration
        if wallet_intel.top10_holder_pct is not None:
            if wallet_intel.top10_holder_pct >= self.hard_reject_top10_holder_pct:
                hard_reasons.append(
                    f"Extreme top-10 concentration ({wallet_intel.top10_holder_pct:.1f}% >= {self.hard_reject_top10_holder_pct:.0f}%)"
                )
                flags.append("EXTREME_TOP10_CONCENTRATION")
            elif wallet_intel.top10_holder_pct >= self.max_top10_holder_pct:
                flags.append(f"ELEVATED_TOP10_CONCENTRATION ({wallet_intel.top10_holder_pct:.1f}%)")

        # 4. Suspicious wallet clusters
        if wallet_intel.highest_cluster_confidence == "HIGH":
            hard_reasons.append(f"High-confidence coordinated wallet cluster: {wallet_intel.cluster_summary}")
            flags.append("HIGH_CONFIDENCE_WALLET_CLUSTER")
        elif wallet_intel.highest_cluster_confidence == "MEDIUM":
            flags.append("MEDIUM_CONFIDENCE_WALLET_CLUSTER")
        elif wallet_intel.highest_cluster_confidence == "LOW":
            flags.append("LOW_CONFIDENCE_WALLET_CLUSTER")

        # 5. Wash trading & artificial volume
        if len(wallet_intel.wash_trade_suspect_wallets) >= 2:
            hard_reasons.append(
                f"Wash-trading pattern across {len(wallet_intel.wash_trade_suspect_wallets)} wallets"
            )
            flags.append("WASH_TRADING_DETECTED")
        elif len(wallet_intel.wash_trade_suspect_wallets) == 1:
            flags.append("POSSIBLE_WASH_TRADING")

        if metrics.total_buys >= 10 and metrics.unique_buyers > 0:
            buys_per_unique = metrics.total_buys / metrics.unique_buyers
            if buys_per_unique >= 4.0:
                flags.append(f"ARTIFICIAL_VOLUME_PATTERN ({buys_per_unique:.1f} buys/wallet)")

        # 6. Sudden selling pressure & unusual buy/sell behavior
        if metrics.selling_pressure_ratio is not None and metrics.selling_pressure_ratio >= 0.65:
            flags.append(f"HEAVY_SELLING_PRESSURE ({metrics.selling_pressure_ratio * 100:.0f}% sell vol)")
            if metrics.selling_pressure_ratio >= 0.80 and metrics.total_sells >= 5:
                hard_reasons.append("Severe selling pressure (>=80% sell volume)")

        # 7. Exit liquidity
        if metrics.exit_liquidity_usd is not None:
            if metrics.exit_liquidity_usd < self.hard_reject_exit_liquidity_usd:
                hard_reasons.append(
                    f"Critically low exit liquidity (${metrics.exit_liquidity_usd:.0f} < ${self.hard_reject_exit_liquidity_usd:.0f})"
                )
                flags.append("CRITICAL_LOW_LIQUIDITY")
            elif metrics.exit_liquidity_usd < self.min_exit_liquidity_usd:
                flags.append(f"LOW_EXIT_LIQUIDITY (${metrics.exit_liquidity_usd:.0f})")

        # Determine final classification
        if hard_reasons:
            classification = RISK_HIGH
            hard_rejected = True
        elif len(missing) >= 2 or "token_price" in missing:
            classification = RISK_INSUFFICIENT
            hard_rejected = True
            hard_reasons.append(f"Critical risk data unavailable: {', '.join(missing)}")
        elif missing:
            # Single missing critical field (e.g. holder_concentration) still cannot pass as LOW RISK
            classification = RISK_INSUFFICIENT if "holder_concentration" in missing else RISK_MODERATE
            hard_rejected = "holder_concentration" in missing
            if hard_rejected:
                hard_reasons.append("Holder concentration data unavailable — cannot auto-pass risk screening")
        elif len(flags) >= 3:
            classification = RISK_HIGH
            hard_rejected = True
            hard_reasons.append(f"Accumulated risk signals ({len(flags)} flags)")
        elif len(flags) >= 1:
            classification = RISK_MODERATE
            hard_rejected = False
        else:
            classification = RISK_LOW
            hard_rejected = False

        summary_parts = [f"Classification: {classification}."]
        if hard_reasons:
            summary_parts.append("Hard rejections: " + "; ".join(hard_reasons) + ".")
        if flags:
            summary_parts.append("Flags: " + ", ".join(flags) + ".")
        if missing:
            summary_parts.append("Unavailable fields: " + ", ".join(missing) + ".")

        return RiskEvaluation(
            mint=metrics.mint,
            classification=classification,
            hard_rejected=hard_rejected,
            hard_rejection_reasons=hard_reasons,
            risk_flags=flags,
            missing_fields=missing,
            wallet_cluster_summary=wallet_intel.cluster_summary,
            cluster_confidence=wallet_intel.highest_cluster_confidence,
            summary=" ".join(summary_parts),
        )

    async def evaluate_and_persist(
        self,
        repo: Repository,
        metrics: TokenMetricsSnapshot,
        wallet_intel: WalletIntelligenceReport,
    ) -> RiskEvaluation:
        result = self.evaluate(metrics, wallet_intel)
        await repo.add_risk_assessment(
            mint=result.mint,
            classification=result.classification,
            hard_rejected=result.hard_rejected,
            hard_rejection_reasons_json=json.dumps(result.hard_rejection_reasons),
            risk_flags_json=json.dumps(result.risk_flags),
            wallet_cluster_summary=result.wallet_cluster_summary,
            cluster_confidence=result.cluster_confidence,
            missing_fields_json=json.dumps(result.missing_fields),
            summary=result.summary,
        )
        return result
