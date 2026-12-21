"""Module 8: Performance Analytics & Reporting Engine.

Computes portfolio KPIs, strategy comparisons, drawdown, age/score/risk breakdowns,
and daily/weekly/monthly reports without ever deleting losing trades.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

from backend.db.models import PaperTrade
from backend.db.repository import Repository
from backend.trading.paper_engine import STRATEGIES


def _compute_metrics_for_trades(
    trades: Sequence[PaperTrade],
    starting_balance: float = 100.0,
) -> Dict[str, Any]:
    closed = [t for t in trades if t.status == "closed" and t.realised_pnl_usd is not None]
    unverifiable = [t for t in trades if t.status == "unverifiable_exit"]
    open_trades = [t for t in trades if t.status == "open"]

    wins = [t for t in closed if (t.realised_pnl_usd or 0.0) > 0]
    losses = [t for t in closed if (t.realised_pnl_usd or 0.0) <= 0]

    total_closed = len(closed)
    win_rate = round((len(wins) / total_closed) * 100.0, 2) if total_closed > 0 else None
    avg_profit = (
        round(sum(t.realised_pnl_usd or 0.0 for t in wins) / len(wins), 4) if wins else None
    )
    avg_loss = (
        round(sum(t.realised_pnl_usd or 0.0 for t in losses) / len(losses), 4) if losses else None
    )
    net_pnl = round(sum(t.realised_pnl_usd or 0.0 for t in closed), 4)

    # Max drawdown along chronological equity curve
    ordered = sorted(closed, key=lambda x: x.exit_timestamp or x.entry_timestamp)
    equity = starting_balance
    peak = starting_balance
    max_dd = 0.0
    equity_curve: List[Dict[str, Any]] = []
    for t in ordered:
        equity += t.realised_pnl_usd or 0.0
        peak = max(peak, equity)
        dd = peak - equity
        max_dd = max(max_dd, dd)
        equity_curve.append(
            {
                "timestamp": (t.exit_timestamp or t.entry_timestamp).isoformat(),
                "equity_usd": round(equity, 2),
                "trade_pnl_usd": round(t.realised_pnl_usd or 0.0, 2),
                "strategy": t.strategy,
                "mint": t.mint,
            }
        )

    hold_durations: List[float] = []
    for t in closed:
        if t.exit_timestamp and t.entry_timestamp:
            hold_durations.append(max(0.0, (t.exit_timestamp - t.entry_timestamp).total_seconds()))
    avg_hold = round(sum(hold_durations) / len(hold_durations), 2) if hold_durations else None

    return {
        "total_trades": len(trades),
        "open_trades": len(open_trades),
        "closed_trades": total_closed,
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "unverifiable_trades": len(unverifiable),
        "win_rate_pct": win_rate,
        "avg_profit_usd": avg_profit,
        "avg_loss_usd": avg_loss,
        "net_pnl_usd": net_pnl,
        "max_drawdown_usd": round(max_dd, 4),
        "avg_hold_seconds": avg_hold,
        "equity_curve": equity_curve,
    }


def _age_bucket(seconds: float) -> str:
    if seconds < 60:
        return "0-1m"
    if seconds < 180:
        return "1-3m"
    if seconds <= 300:
        return "3-5m"
    return "5m+"


def _score_bucket(score: float) -> str:
    if score >= 85:
        return "85-100"
    if score >= 70:
        return "70-84"
    if score >= 50:
        return "50-69"
    return "0-49"


class PerformanceAnalytics:
    """Builds comprehensive performance reports across strategies, timeframes, and segments."""

    def __init__(self, repo: Repository, starting_balance_usd: float = 100.0) -> None:
        self.repo = repo
        self.starting_balance_usd = starting_balance_usd

    async def build_report(self, period: str = "all_time") -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        cutoff: Optional[datetime] = None
        if period == "daily":
            cutoff = now - timedelta(days=1)
        elif period == "weekly":
            cutoff = now - timedelta(days=7)
        elif period == "monthly":
            cutoff = now - timedelta(days=30)

        all_trades = await self.repo.list_paper_trades(limit=10_000)
        if cutoff is not None:
            filtered_trades = [
                t
                for t in all_trades
                if (
                    t.entry_timestamp.replace(tzinfo=timezone.utc)
                    if t.entry_timestamp.tzinfo is None
                    else t.entry_timestamp
                )
                >= cutoff
            ]
        else:
            filtered_trades = list(all_trades)

        overall = _compute_metrics_for_trades(filtered_trades, self.starting_balance_usd)

        # Strategy comparison
        by_strategy: Dict[str, Dict[str, Any]] = {}
        for strat in STRATEGIES:
            s_trades = [t for t in filtered_trades if t.strategy == strat]
            by_strategy[strat] = _compute_metrics_for_trades(s_trades, self.starting_balance_usd)

        ranked_strats = sorted(
            by_strategy.items(),
            key=lambda kv: kv[1]["net_pnl_usd"],
            reverse=True,
        )
        best_strategy = ranked_strats[0][0] if ranked_strats and ranked_strats[0][1]["closed_trades"] > 0 else None
        worst_strategy = ranked_strats[-1][0] if ranked_strats and ranked_strats[-1][1]["closed_trades"] > 0 else None

        # Performance by launch age, score range, and risk classification
        age_groups: Dict[str, List[PaperTrade]] = defaultdict(list)
        score_groups: Dict[str, List[PaperTrade]] = defaultdict(list)
        risk_groups: Dict[str, List[PaperTrade]] = defaultdict(list)
        for t in filtered_trades:
            age_groups[_age_bucket(t.entry_token_age_seconds)].append(t)
            score_groups[_score_bucket(t.entry_opportunity_score)].append(t)
            risk_groups[t.entry_risk_classification].append(t)

        by_launch_age = {k: _compute_metrics_for_trades(v, self.starting_balance_usd) for k, v in age_groups.items()}
        by_score_range = {k: _compute_metrics_for_trades(v, self.starting_balance_usd) for k, v in score_groups.items()}
        by_risk_class = {k: _compute_metrics_for_trades(v, self.starting_balance_usd) for k, v in risk_groups.items()}

        total_tokens = await self.repo.count_tokens()
        alerts = await self.repo.list_alerts(limit=5000)
        opp_alerts = sum(1 for a in alerts if a.category in ("opportunity", "high_priority"))
        shortlisted = sum(1 for a in alerts if a.category in ("watchlist", "opportunity", "high_priority"))

        return {
            "period": period,
            "generated_at": now.isoformat(),
            "total_tokens_detected": total_tokens,
            "total_shortlisted": shortlisted,
            "total_opportunity_alerts": opp_alerts,
            "starting_balance_usd": self.starting_balance_usd,
            "overall": overall,
            "best_strategy": best_strategy,
            "worst_strategy": worst_strategy,
            "by_strategy": by_strategy,
            "by_launch_age": by_launch_age,
            "by_score_range": by_score_range,
            "by_risk_classification": by_risk_class,
        }
