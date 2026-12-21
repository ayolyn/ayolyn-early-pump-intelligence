"""Module 3: Creator and Wallet Intelligence Engine.

Distinguishes observed on-chain facts from heuristic clustering conclusions,
and assigns explicit confidence levels (LOW | MEDIUM | HIGH) to suspected
insider/coordinated relationships.
"""

from __future__ import annotations

import json
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from backend.clients.solana_rpc import SolanaRPCClient
from backend.db.models import Transaction
from backend.db.repository import Repository

logger = logging.getLogger(__name__)


@dataclass
class SuspectedCluster:
    wallets: List[str]
    evidence_type: str  # shared_funding | same_slot_bundle | rapid_coordinated_buys | repeat_co_participation
    confidence: str  # LOW | MEDIUM | HIGH
    observed_fact: str
    heuristic_note: str


@dataclass
class WalletIntelligenceReport:
    mint: str
    creator_wallet: str
    # Observed facts
    creator_previous_launches: int
    creator_early_dump_count: int
    creator_sold_current_token: bool
    creator_holding_pct: Optional[float]
    top1_holder_pct: Optional[float]
    top5_holder_pct: Optional[float]
    top10_holder_pct: Optional[float]
    holder_data_available: bool
    unique_early_buyers: int
    repeat_buyer_ratio: Optional[float]
    wash_trade_suspect_wallets: List[str] = field(default_factory=list)
    bundled_buy_count: int = 0
    # Heuristic conclusions with confidence levels
    suspected_clusters: List[SuspectedCluster] = field(default_factory=list)
    highest_cluster_confidence: Optional[str] = None
    cluster_summary: str = "No coordinated wallet clusters observed."


class WalletAnalyzer:
    """Analyses creator history, holder concentration, bundled buys, wash trading, and clusters."""

    def __init__(self, repo: Repository, rpc_client: SolanaRPCClient) -> None:
        self.repo = repo
        self.rpc = rpc_client

    async def fetch_and_store_holder_snapshot(
        self,
        mint: str,
        *,
        bonding_curve: Optional[str] = None,
        creator_wallet: Optional[str] = None,
    ) -> Dict[str, Optional[float]]:
        """Query on-chain getTokenLargestAccounts + getTokenSupply and persist snapshot."""
        try:
            supply_info = await self.rpc.get_token_supply(mint)
            largest = await self.rpc.get_token_largest_accounts(mint)
        except Exception as exc:
            logger.debug("Holder snapshot RPC failed for %s: %s", mint, exc)
            await self.repo.add_holder_snapshot(
                mint=mint,
                data_status="unavailable",
            )
            return {
                "top1_pct": None,
                "top5_pct": None,
                "top10_pct": None,
                "creator_pct": None,
                "available": False,
            }

        if not supply_info or not largest:
            await self.repo.add_holder_snapshot(mint=mint, data_status="unavailable")
            return {
                "top1_pct": None,
                "top5_pct": None,
                "top10_pct": None,
                "creator_pct": None,
                "available": False,
            }

        try:
            total_ui = float(supply_info.get("uiAmount") or 0.0)
        except (TypeError, ValueError):
            total_ui = 0.0

        if total_ui <= 0:
            await self.repo.add_holder_snapshot(mint=mint, data_status="unavailable")
            return {
                "top1_pct": None,
                "top5_pct": None,
                "top10_pct": None,
                "creator_pct": None,
                "available": False,
            }

        # Filter non-zero accounts and resolve true token account owners in 1 batch RPC call
        non_zero = [e for e in largest if float(e.get("uiAmount") or 0.0) > 0][:15]
        ata_addresses = [e.get("address", "") for e in non_zero if e.get("address")]
        owner_by_ata: Dict[str, str] = {}
        try:
            acct_infos = await self.rpc.get_multiple_accounts_json_parsed(ata_addresses)
            for ata, info in zip(ata_addresses, acct_infos):
                if not isinstance(info, dict):
                    continue
                parsed_owner = (
                    ((info.get("data") or {}).get("parsed") or {}).get("info") or {}
                ).get("owner")
                if isinstance(parsed_owner, str):
                    owner_by_ata[ata] = parsed_owner
        except Exception as exc:
            logger.debug("getMultipleAccounts owner resolution failed for %s: %s", mint, exc)

        # Exclude the bonding curve vault ATA (whose owner == bonding_curve PDA)
        user_holders: List[Dict[str, Any]] = []
        creator_pct: Optional[float] = 0.0 if owner_by_ata else None
        for entry in non_zero:
            addr = entry.get("address", "")
            amt = float(entry.get("uiAmount") or 0.0)
            pct = round((amt / total_ui) * 100.0, 4)
            owner = owner_by_ata.get(addr)
            if bonding_curve and (addr == bonding_curve or owner == bonding_curve):
                continue
            # Fallback when owner resolution unavailable: Pump.fun curve vault holds >75% at early launch
            if not owner_by_ata and bonding_curve and pct >= 75.0:
                continue
            user_holders.append(
                {
                    "address": owner or addr,
                    "token_account": addr,
                    "ui_amount": amt,
                    "pct": pct,
                }
            )
            if creator_wallet and (addr == creator_wallet or owner == creator_wallet):
                creator_pct = round((creator_pct or 0.0) + pct, 4)

        top1 = round(user_holders[0]["pct"], 2) if len(user_holders) >= 1 else 0.0
        top5 = round(sum(h["pct"] for h in user_holders[:5]), 2)
        top10 = round(sum(h["pct"] for h in user_holders[:10]), 2)

        await self.repo.add_holder_snapshot(
            mint=mint,
            top1_holder_pct=top1,
            top5_holder_pct=top5,
            top10_holder_pct=top10,
            creator_holding_pct=creator_pct,
            holders_json=json.dumps(user_holders[:15]),
            data_status="available",
        )
        return {
            "top1_pct": top1,
            "top5_pct": top5,
            "top10_pct": top10,
            "creator_pct": creator_pct,
            "available": True,
        }

    async def analyze_token_wallets(
        self,
        mint: str,
        creator_wallet: str,
        *,
        bonding_curve: Optional[str] = None,
        fetch_holders_via_rpc: bool = False,
    ) -> WalletIntelligenceReport:
        """Produce a complete wallet intelligence report separating facts from heuristics."""
        if fetch_holders_via_rpc:
            await self.fetch_and_store_holder_snapshot(
                mint, bonding_curve=bonding_curve, creator_wallet=creator_wallet
            )

        holder_snap = await self.repo.get_latest_holder_snapshot(mint)
        holder_available = holder_snap is not None and holder_snap.data_status == "available"

        creator_hist = await self.repo.get_creator_history(creator_wallet)
        prev_launches = sum(1 for h in creator_hist if h.mint != mint)
        early_dumps = sum(1 for h in creator_hist if h.dumped_early)
        current_creator_rec = next((h for h in creator_hist if h.mint == mint), None)
        creator_sold_current = bool(current_creator_rec and current_creator_rec.creator_sell_count > 0)

        txs: Sequence[Transaction] = await self.repo.get_token_transactions(mint)
        buys = [t for t in txs if t.side == "buy"]
        sells = [t for t in txs if t.side == "sell"]

        buyer_counts = Counter(t.wallet for t in buys)
        seller_counts = Counter(t.wallet for t in sells)
        unique_buyers = len(buyer_counts)
        repeat_buyers = sum(1 for c in buyer_counts.values() if c >= 2)
        repeat_buyer_ratio = (repeat_buyers / unique_buyers) if unique_buyers > 0 else None

        # Wash-trading heuristic: wallets that both buy AND sell >= 2 times each in early window
        wash_suspects = [
            w for w, b_cnt in buyer_counts.items() if b_cnt >= 2 and seller_counts.get(w, 0) >= 2
        ]

        # Bundled / same-slot buying detection (multiple distinct wallets buying in identical slot)
        slot_buyers: Dict[int, List[str]] = defaultdict(list)
        for b in buys:
            if b.wallet not in slot_buyers[b.slot]:
                slot_buyers[b.slot].append(b.wallet)

        clusters: List[SuspectedCluster] = []
        bundled_count = 0
        for slot, wallets in slot_buyers.items():
            if len(wallets) >= 3:
                bundled_count += len(wallets)
                conf = "HIGH" if len(wallets) >= 5 else "MEDIUM"
                clusters.append(
                    SuspectedCluster(
                        wallets=wallets,
                        evidence_type="same_slot_bundle",
                        confidence=conf,
                        observed_fact=f"{len(wallets)} distinct wallets executed buys in identical slot {slot}.",
                        heuristic_note="Same-slot multi-wallet buys may indicate Jito bundling or coordinated sniper entry; does not prove single ownership.",
                    )
                )

        # Shared funding-source detection (from locally observed Wallet.funding_source records)
        funder_groups: Dict[str, List[str]] = defaultdict(list)
        for w_addr in list(buyer_counts.keys())[:30]:
            w_rec = await self.repo.get_wallet(w_addr)
            if w_rec and w_rec.funding_source:
                funder_groups[w_rec.funding_source].append(w_addr)

        for funder, wallets in funder_groups.items():
            if len(wallets) >= 2:
                conf = "HIGH" if len(wallets) >= 3 else "MEDIUM"
                clusters.append(
                    SuspectedCluster(
                        wallets=wallets,
                        evidence_type="shared_funding",
                        confidence=conf,
                        observed_fact=f"{len(wallets)} early buyers share recorded funding source {funder[:8]}...",
                        heuristic_note="Shared funding source can indicate related wallets or a common exchange/faucet hot wallet.",
                    )
                )

        # Closely timed buys within 2 seconds of each other by >= 4 distinct wallets
        if len(buys) >= 4:
            sorted_buys = sorted(buys, key=lambda x: x.tx_timestamp)
            burst_wallets: List[str] = []
            start_ts = sorted_buys[0].tx_timestamp
            for b in sorted_buys:
                if (b.tx_timestamp - start_ts).total_seconds() <= 2.0:
                    if b.wallet not in burst_wallets:
                        burst_wallets.append(b.wallet)
            if len(burst_wallets) >= 4 and not any(c.evidence_type == "same_slot_bundle" for c in clusters):
                clusters.append(
                    SuspectedCluster(
                        wallets=burst_wallets,
                        evidence_type="rapid_coordinated_buys",
                        confidence="LOW",
                        observed_fact=f"{len(burst_wallets)} distinct wallets bought within a 2-second burst.",
                        heuristic_note="Rapid early burst could reflect automated snipers or coordinated wallets.",
                    )
                )

        # Determine highest cluster confidence
        conf_rank = {"LOW": 1, "MEDIUM": 2, "HIGH": 3}
        highest_conf: Optional[str] = None
        if clusters:
            highest_conf = max(clusters, key=lambda c: conf_rank.get(c.confidence, 0)).confidence
            summary = "; ".join(f"[{c.confidence}] {c.observed_fact}" for c in clusters[:3])
        else:
            summary = "No coordinated wallet clusters observed."

        creator_holding_pct = (
            holder_snap.creator_holding_pct
            if holder_available and holder_snap and holder_snap.creator_holding_pct is not None
            else (current_creator_rec.creator_holding_pct if current_creator_rec else None)
        )

        return WalletIntelligenceReport(
            mint=mint,
            creator_wallet=creator_wallet,
            creator_previous_launches=prev_launches,
            creator_early_dump_count=early_dumps,
            creator_sold_current_token=creator_sold_current,
            creator_holding_pct=creator_holding_pct,
            top1_holder_pct=holder_snap.top1_holder_pct if holder_available and holder_snap else None,
            top5_holder_pct=holder_snap.top5_holder_pct if holder_available and holder_snap else None,
            top10_holder_pct=holder_snap.top10_holder_pct if holder_available and holder_snap else None,
            holder_data_available=holder_available,
            unique_early_buyers=unique_buyers,
            repeat_buyer_ratio=round(repeat_buyer_ratio, 4) if repeat_buyer_ratio is not None else None,
            wash_trade_suspect_wallets=wash_suspects,
            bundled_buy_count=bundled_count,
            suspected_clusters=clusters,
            highest_cluster_confidence=highest_conf,
            cluster_summary=summary,
        )
