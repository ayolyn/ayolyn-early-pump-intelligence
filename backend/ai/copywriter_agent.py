"""AYOLYN AI Copywriter & On-Chain Intelligence Agent.

Generates publication-ready X/Twitter posts & threads, Telegram alpha updates,
short-form hooks, and daily research recaps grounded strictly in live SQLite
on-chain metrics and simulated paper-trading data.

- Uses free Gemini API (gemini-2.5-flash) when GEMINI_API_KEY is configured in .env.
- Falls back cleanly to a smart, data-driven copywriting engine when no LLM key is set,
  never fabricating prices, volumes, or real-money trades.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from backend.orchestrator import AyolynOrchestrator

logger = logging.getLogger(__name__)

QUICK_PRESETS = [
    {
        "id": "twitter_thread",
        "label": "X / Twitter Thread",
        "platform": "twitter_thread",
        "tone": "sharp_terminal",
        "prompt": "Write a crisp 4-part X thread breaking down the top early Pump.fun mover right now with on-chain proof and risk notes.",
    },
    {
        "id": "twitter_post",
        "label": "Single X Post",
        "platform": "twitter_post",
        "tone": "sharp_terminal",
        "prompt": "Write a punchy single X post (<280 chars) highlighting the most interesting early Pump.fun signal right now.",
    },
    {
        "id": "telegram_call",
        "label": "Telegram Channel Update",
        "platform": "telegram_call",
        "tone": "analytical",
        "prompt": "Draft a clean Telegram community research update with key metrics, holder risk, and Solscan/Pump.fun links.",
    },
    {
        "id": "daily_recap",
        "label": "Daily Scanner Recap",
        "platform": "daily_recap",
        "tone": "educational",
        "prompt": "Write a transparent daily recap of tokens scanned, risks filtered out, and simulated paper-trading stats.",
    },
    {
        "id": "short_hook",
        "label": "TikTok / Reels Hook",
        "platform": "short_hook",
        "tone": "hype_clean",
        "prompt": "Write a 30-second short-form video script & hook explaining what our live Pump.fun radar just caught.",
    },
]


def _fmt_usd(val: Optional[float]) -> str:
    if val is None:
        return "N/A"
    if val >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"${val / 1_000:.1f}K"
    return f"${val:,.2f}"


class AyolynCopywriterAgent:
    """Live-data-grounded AI copywriter and research assistant."""

    def __init__(self, orchestrator: AyolynOrchestrator) -> None:
        self.orchestrator = orchestrator

    async def _build_live_context(self, mint: Optional[str] = None) -> Dict[str, Any]:
        repo = self.orchestrator.repo
        tokens = await repo.list_tokens(limit=50)
        enriched: List[Dict[str, Any]] = []

        for tok in tokens:
            obs = await repo.get_latest_observation(tok.mint)
            score = await repo.get_latest_opportunity_score(tok.mint)
            risk = await repo.get_latest_risk_assessment(tok.mint)
            holders = await repo.get_latest_holder_snapshot(tok.mint)
            enriched.append(
                {
                    "mint": tok.mint,
                    "name": tok.name or "Unnamed",
                    "symbol": tok.symbol or "N/A",
                    "creator_wallet": tok.creator_wallet,
                    "age_seconds": round(obs.token_age_seconds, 1) if obs else round(tok.discovery_age_seconds, 1),
                    "total_buys": obs.total_buys if obs else 0,
                    "unique_buyers": obs.unique_buyers if obs else 0,
                    "sol_volume": round((obs.sol_spent + obs.sol_received), 2) if obs else 0.0,
                    "buy_sell_ratio": obs.buy_sell_ratio if obs else None,
                    "market_cap_usd": obs.market_cap_usd if obs else None,
                    "exit_liquidity_usd": obs.exit_liquidity_usd if obs else None,
                    "bonding_curve_pct": obs.bonding_curve_progress_pct if obs else None,
                    "top10_holder_pct": holders.top10_holder_pct if holders and holders.data_status == "available" else None,
                    "creator_holding_pct": holders.creator_holding_pct if holders and holders.data_status == "available" else None,
                    "score": score.total_score if score else None,
                    "score_class": score.classification if score else "UNSCORED",
                    "risk_class": risk.classification if risk else "INSUFFICIENT DATA",
                    "risk_flags": json.loads(risk.risk_flags_json or "[]") if risk else [],
                    "solscan_url": f"https://solscan.io/token/{tok.mint}",
                    "pumpfun_url": f"https://pump.fun/coin/{tok.mint}",
                }
            )

        # Rank by score first, then unique buyers
        enriched.sort(
            key=lambda x: ((x["score"] or -1), x["unique_buyers"], x["sol_volume"]),
            reverse=True,
        )

        selected_token = next((t for t in enriched if mint and t["mint"] == mint), None)
        if selected_token is None and enriched:
            selected_token = enriched[0]

        perf = await self.orchestrator.analytics.build_report("all_time")
        return {
            "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "total_tokens_detected": perf["total_tokens_detected"],
            "active_sessions": self.orchestrator.monitor.active_count,
            "opportunities_identified": perf["total_opportunity_alerts"],
            "paper_trading_summary": {
                "real_money_spent_usd": 0.0,
                "closed_trades": perf["overall"]["closed_trades"],
                "open_trades": perf["overall"]["open_trades"],
                "win_rate_pct": perf["overall"]["win_rate_pct"],
                "net_pnl_usd": perf["overall"]["net_pnl_usd"],
                "best_strategy": perf["best_strategy"],
            },
            "selected_token": selected_token,
            "top_tokens": enriched[:5],
        }

    async def _call_gemini(
        self,
        *,
        user_prompt: str,
        platform: str,
        tone: str,
        context: Dict[str, Any],
    ) -> Optional[str]:
        api_key = self.orchestrator.settings.gemini_api_key
        model = self.orchestrator.settings.gemini_model
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )

        system_instruction = (
            "You are AYOLYN AI, a sharp, credible Solana on-chain research & copywriting assistant "
            "for AYOLYN EARLY PUMP INTELLIGENCE.\n"
            "STRICT RULES:\n"
            "1. Use ONLY the verified live on-chain numbers provided in LIVE_CONTEXT. NEVER invent prices, "
            "market caps, holder percentages, or profits.\n"
            "2. Always be transparent that paper-trading stats are SIMULATED ($0 real funds) and include a short "
            "DYOR / not financial advice note.\n"
            "3. Write clean, high-retention, modern crypto-native copy (no cringe spam, no fake rocket promises). "
            "Format cleanly with line breaks so the user can copy-paste directly."
        )

        full_prompt = (
            f"PLATFORM/FORMAT: {platform}\n"
            f"TONE: {tone}\n"
            f"USER REQUEST: {user_prompt}\n\n"
            f"LIVE_CONTEXT (JSON):\n{json.dumps(context, indent=2)}"
        )

        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": full_prompt}]}],
            "generationConfig": {"temperature": 0.7, "maxOutputTokens": 900},
        }

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, json=payload)
                resp.raise_for_status()
                body = resp.json()
                candidates = body.get("candidates") or []
                if candidates:
                    parts = (candidates[0].get("content") or {}).get("parts") or []
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if text:
                        return text
        except Exception as exc:
            logger.warning("Gemini API call failed, falling back to built-in copywriter: %s", exc)
        return None

    def _generate_builtin_copy(
        self,
        *,
        user_prompt: str,
        platform: str,
        tone: str,
        context: Dict[str, Any],
    ) -> str:
        tok = context.get("selected_token")
        pt = context["paper_trading_summary"]
        ts = context["timestamp_utc"]

        if not tok:
            return (
                f"📡 AYOLYN EARLY PUMP RADAR ({ts})\n\n"
                f"Live Solana WebSocket is armed and scanning Pump.fun launches in real time.\n"
                f"Waiting for the next verified token launch to populate live metrics.\n\n"
                f"Tip: Add a free GEMINI_API_KEY in .env to unlock full free-form AI copywriting."
            )

        name = tok["name"]
        sym = tok["symbol"]
        mint = tok["mint"]
        buys = tok["unique_buyers"]
        vol = tok["sol_volume"]
        mcap = _fmt_usd(tok["market_cap_usd"])
        liq = _fmt_usd(tok["exit_liquidity_usd"])
        score = f"{tok['score']:.1f}/100" if tok["score"] is not None else "Pending"
        top10 = f"{tok['top10_holder_pct']:.1f}%" if tok["top10_holder_pct"] is not None else "Unavailable"
        creator_pct = f"{tok['creator_holding_pct']:.1f}%" if tok["creator_holding_pct"] is not None else "Unavailable"
        risk_cls = tok["risk_class"]
        flags = ", ".join(tok["risk_flags"][:3]) if tok["risk_flags"] else "No critical flags"

        if platform == "twitter_post":
            return (
                f"⚡ Live on AYOLYN Pump Radar: ${sym} ({name})\n\n"
                f"• Unique buyers: {buys} | Vol: {vol:.2f} SOL\n"
                f"• MCap: {mcap} | Exit Liq: {liq}\n"
                f"• Top-10 Holders: {top10} | Risk: {risk_cls}\n"
                f"• Score: {score}\n\n"
                f"CA: {mint}\n"
                f"Automated on-chain research — DYOR, NFA."
            )

        if platform == "telegram_call":
            return (
                f"📡 AYOLYN RESEARCH BRIEF — ${sym} ({name})\n"
                f"🕒 {ts}\n\n"
                f"Mint: `{mint}`\n"
                f"Score: {score} ({tok['score_class']})\n"
                f"Risk Screening: {risk_cls}\n\n"
                f"📊 Live On-Chain Snapshot:\n"
                f"• Unique Buyers: {buys}\n"
                f"• SOL Volume: {vol:.2f} SOL\n"
                f"• Est. Market Cap: {mcap}\n"
                f"• Exit Liquidity: {liq}\n"
                f"• Top-10 Holders: {top10} | Creator: {creator_pct}\n"
                f"• Signals: {flags}\n\n"
                f"🔎 Solscan: {tok['solscan_url']}\n"
                f"🟣 Pump.fun: {tok['pumpfun_url']}\n\n"
                f"DYOR — automated on-chain intelligence, not financial advice."
            )

        if platform == "daily_recap":
            top_lines = "\n".join(
                f"{idx + 1}. ${t['symbol']} — {t['unique_buyers']} buyers | {t['sol_volume']:.1f} SOL | Risk: {t['risk_class']}"
                for idx, t in enumerate(context.get("top_tokens", [])[:3])
            )
            wr = f"{pt['win_rate_pct']:.1f}%" if pt["win_rate_pct"] is not None else "N/A"
            return (
                f"📊 AYOLYN DAILY ON-CHAIN RADAR RECAP ({ts})\n\n"
                f"Most traders chase Pump.fun coins after they already ran.\n"
                f"Here is what our real-time Solana scanner filtered today:\n\n"
                f"• Launches scanned: {context['total_tokens_detected']}\n"
                f"• Active live monitors: {context['active_sessions']}\n"
                f"• Qualifying alerts: {context['opportunities_identified']}\n"
                f"• Simulated Paper PnL ($0 real funds): ${pt['net_pnl_usd']:+.2f} (Win rate: {wr})\n\n"
                f"Top live activity observed:\n{top_lines}\n\n"
                f"Filtering out creator dumps & bundled launches > blindly aping.\n"
                f"Automated research only. DYOR."
            )

        if platform == "short_hook":
            return (
                f"🎬 30-SEC REELS / TIKTOK SCRIPT (${sym})\n\n"
                f"[0-3s HOOK]\n"
                f"\"Stop buying Pump.fun coins blind. Look what our live Solana radar just caught in real time.\"\n\n"
                f"[3-15s ON-CHAIN PROOF]\n"
                f"\"${sym} hit {buys} unique buyers and {vol:.2f} SOL volume within minutes of launch—and our bot immediately checked top-10 wallet concentration ({top10}) and creator holdings ({creator_pct}).\"\n\n"
                f"[15-25s RISK VERDICT]\n"
                f"\"Risk engine verdict: {risk_cls} ({flags}). Opportunity score: {score}. That's why you screen on-chain before you click buy.\"\n\n"
                f"[25-30s CTA]\n"
                f"\"Comment 'RADAR' if you want the full breakdown of how we score launches automatically. DYOR, NFA.\""
            )

        # Default: twitter_thread or custom
        return (
            f"🧵 1/4 — Real-Time Solana On-Chain Breakdown: ${sym} ({name})\n\n"
            f"Our Pump.fun scanner flagged live activity on ${sym} ({ts}).\n"
            f"Here is the unfiltered data—no hype, just on-chain receipts:\n\n"
            f"2/4 — Early Traction:\n"
            f"• Unique buyers: {buys}\n"
            f"• SOL volume: {vol:.2f} SOL\n"
            f"• Est. Market Cap: {mcap}\n"
            f"• Exit Liquidity: {liq}\n\n"
            f"3/4 — Wallet & Risk Screening:\n"
            f"• Top-10 Holder Concentration: {top10}\n"
            f"• Creator Holding: {creator_pct}\n"
            f"• Risk Classification: {risk_cls}\n"
            f"• Flags: {flags}\n"
            f"• AYOLYN Score: {score}\n\n"
            f"4/4 — Verify Yourself:\n"
            f"• Solscan: {tok['solscan_url']}\n"
            f"• Pump.fun: {tok['pumpfun_url']}\n\n"
            f"Prompt focus: \"{user_prompt[:100]}\"\n"
            f"Automated on-chain research (paper-trading only). DYOR, NFA."
        )

    async def generate(
        self,
        *,
        prompt: str,
        platform: str = "twitter_thread",
        tone: str = "sharp_terminal",
        mint: Optional[str] = None,
    ) -> Dict[str, Any]:
        context = await self._build_live_context(mint=mint)
        mode = "builtin_live_data"
        reply: Optional[str] = None

        if self.orchestrator.settings.has_gemini_key:
            reply = await self._call_gemini(
                user_prompt=prompt,
                platform=platform,
                tone=tone,
                context=context,
            )
            if reply:
                mode = f"gemini:{self.orchestrator.settings.gemini_model}"

        if not reply:
            reply = self._generate_builtin_copy(
                user_prompt=prompt,
                platform=platform,
                tone=tone,
                context=context,
            )

        return {
            "reply": reply,
            "mode": mode,
            "gemini_configured": self.orchestrator.settings.has_gemini_key,
            "used_token": context.get("selected_token"),
            "timestamp_utc": context["timestamp_utc"],
        }
