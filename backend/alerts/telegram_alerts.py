"""Module 6: Telegram Notification Service with Deduplication & Exact Formatting.

Supports:
- new_token, watchlist, opportunity, high_priority, risk_warning,
  paper_entry, paper_exit, daily_summary.
Prevents duplicate alerts per (mint, category) via SQLite unique dedup_key.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from backend.clients.telegram_client import TelegramClient
from backend.db.repository import Repository
from backend.intelligence.wallet_analyzer import WalletIntelligenceReport
from backend.monitoring.token_monitor import TokenMetricsSnapshot
from backend.risk.risk_engine import RiskEvaluation
from backend.scoring.opportunity_scorer import OpportunityEvaluation


def _fmt_usd(val: Optional[float]) -> str:
    return f"${val:,.2f}" if val is not None else "Unavailable"


def _fmt_pct(val: Optional[float]) -> str:
    return f"{val:.1f}%" if val is not None else "Unavailable"


def _fmt_age(seconds: float) -> str:
    mins = int(seconds // 60)
    secs = int(seconds % 60)
    return f"{mins}m {secs}s" if mins > 0 else f"{secs}s"


def format_opportunity_alert(
    *,
    token_name: Optional[str],
    ticker: Optional[str],
    mint: str,
    metrics: TokenMetricsSnapshot,
    wallet_intel: WalletIntelligenceReport,
    risk: RiskEvaluation,
    score: OpportunityEvaluation,
    paper_status: str = "NOT EXECUTED",
    timestamp: Optional[datetime] = None,
) -> str:
    """Format an opportunity or high-priority alert following the exact specification."""
    ts = (timestamp or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")
    header = (
        "🚨 HIGH-PRIORITY EARLY PUMP REVIEW"
        if score.classification == "HIGH-PRIORITY REVIEW"
        else "🚨 EARLY PUMP OPPORTUNITY"
    )
    sol_vol = metrics.sol_spent + metrics.sol_received
    bs_ratio = f"{metrics.buy_sell_ratio:.2f}" if metrics.buy_sell_ratio is not None else "Unavailable"

    creator_history = (
        f"Prior launches: {wallet_intel.creator_previous_launches} | "
        f"Prior early dumps: {wallet_intel.creator_early_dump_count} | "
        f"Creator holding: {_fmt_pct(wallet_intel.creator_holding_pct)}"
    )
    holder_conc = f"Top-10 holders: {_fmt_pct(wallet_intel.top10_holder_pct)}"
    exit_liq = f"Exit liquidity: {_fmt_usd(metrics.exit_liquidity_usd)}"

    return (
        f"{header}\n\n"
        f"Timestamp: {ts}\n"
        f"Token: {token_name or 'Unknown'}\n"
        f"Ticker: {ticker or 'Unknown'}\n"
        f"Mint: {mint}\n\n"
        f"Launch age: {_fmt_age(metrics.token_age_seconds)}\n"
        f"Opportunity score: {score.total_score:.1f}/100\n\n"
        f"Market cap: {_fmt_usd(metrics.market_cap_usd)}\n"
        f"SOL volume: {sol_vol:.2f} SOL\n"
        f"Unique buyers: {metrics.unique_buyers}\n"
        f"Unique sellers: {metrics.unique_sellers}\n"
        f"Buy/sell ratio: {bs_ratio}\n"
        f"Bonding curve: {_fmt_pct(metrics.bonding_curve_progress_pct)}\n\n"
        f"CREATOR ANALYSIS\n"
        f"{wallet_intel.creator_wallet}\n"
        f"{creator_history}\n\n"
        f"RISK ANALYSIS\n"
        f"{holder_conc}\n"
        f"{wallet_intel.cluster_summary}\n"
        f"{exit_liq}\n\n"
        f"WHY IT WAS FLAGGED:\n"
        f"{score.explanation}\n\n"
        f"Risk classification: {risk.classification}\n\n"
        f"Paper-trading status: {paper_status}\n\n"
        f"Token explorer:\n"
        f"https://solscan.io/token/{mint}\n\n"
        f"Pump.fun:\n"
        f"https://pump.fun/coin/{mint}\n\n"
        f"DYOR. This is automated research, not financial advice."
    )


def format_paper_trade_entry_alert(
    *,
    mint: str,
    symbol: Optional[str],
    strategy: str,
    entry_price_usd: float,
    position_size_usd: float,
    fee_usd: float,
    slippage_usd: float,
    data_source: str,
    timestamp: Optional[datetime] = None,
) -> str:
    ts = (timestamp or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        f"📄 SIMULATED PAPER TRADE ENTRY ({strategy})\n\n"
        f"Timestamp: {ts}\n"
        f"Token: {symbol or 'Unknown'} | Mint: {mint}\n"
        f"Position Size: ${position_size_usd:.2f} (SIMULATED — $0 real money)\n"
        f"Effective Entry Price: ${entry_price_usd:.8f}\n"
        f"Est. Fee: ${fee_usd:.4f} | Est. Slippage/Impact: ${slippage_usd:.4f}\n"
        f"Quote Source: {data_source}\n\n"
        f"DYOR. This is automated simulated research, not financial advice."
    )


def format_paper_trade_exit_alert(
    *,
    mint: str,
    symbol: Optional[str],
    strategy: str,
    entry_price_usd: float,
    exit_price_usd: Optional[float],
    realised_pnl_usd: Optional[float],
    realised_pnl_pct: Optional[float],
    exit_reason: str,
    timestamp: Optional[datetime] = None,
) -> str:
    ts = (timestamp or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")
    pnl_str = (
        f"${realised_pnl_usd:+.2f} ({realised_pnl_pct:+.1f}%)"
        if realised_pnl_usd is not None and realised_pnl_pct is not None
        else "UNVERIFIABLE EXECUTION"
    )
    exit_p = f"${exit_price_usd:.8f}" if exit_price_usd is not None else "Unavailable"
    return (
        f"📊 SIMULATED PAPER TRADE EXIT ({strategy})\n\n"
        f"Timestamp: {ts}\n"
        f"Token: {symbol or 'Unknown'} | Mint: {mint}\n"
        f"Entry: ${entry_price_usd:.8f} -> Exit: {exit_p}\n"
        f"Simulated PnL: {pnl_str}\n"
        f"Exit Reason: {exit_reason}\n\n"
        f"Simulated paper trade only ($0 real funds)."
    )


def format_daily_summary(summary: Dict[str, Any], timestamp: Optional[datetime] = None) -> str:
    ts = (timestamp or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M:%S UTC")
    return (
        f"📈 AYOLYN DAILY INTELLIGENCE SUMMARY\n"
        f"Timestamp: {ts}\n\n"
        f"Tokens Detected: {summary.get('total_tokens_detected', 0)}\n"
        f"Opportunity Alerts: {summary.get('total_opportunity_alerts', 0)}\n"
        f"Simulated Trades: {summary.get('total_trades', 0)}\n"
        f"Win Rate: {summary.get('win_rate_pct', 'N/A')}%\n"
        f"Net Simulated PnL: ${summary.get('net_pnl_usd', 0.0):+.2f}\n"
        f"Best Strategy: {summary.get('best_strategy', 'N/A')}\n\n"
        f"Simulated paper trading only ($0 real money)."
    )


class TelegramAlertService:
    """Dispatches deduplicated Telegram notifications and logs them in SQLite."""

    def __init__(self, repo: Repository, client: TelegramClient) -> None:
        self.repo = repo
        self.client = client

    async def send_deduplicated(
        self,
        *,
        mint: Optional[str],
        category: str,
        message_text: str,
        dedup_suffix: Optional[str] = None,
    ) -> Optional[str]:
        """Send an alert once per unique (mint, category[, suffix]). Returns status or None if duplicate."""
        dedup_key = f"{category}:{mint or 'global'}"
        if dedup_suffix:
            dedup_key = f"{dedup_key}:{dedup_suffix}"

        if await self.repo.alert_exists(dedup_key):
            return None

        status, msg_id, error_detail = await self.client.send_message(message_text)
        await self.repo.record_telegram_alert(
            mint=mint,
            category=category,
            dedup_key=dedup_key,
            message_text=message_text,
            status=status,
            telegram_message_id=msg_id,
            error_detail=error_detail,
        )
        return status
