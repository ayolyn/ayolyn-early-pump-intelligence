"""FastAPI application serving all AYOLYN dashboard pages and analytics."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from backend.ai.copywriter_agent import QUICK_PRESETS, AyolynCopywriterAgent
from backend.api.schemas import AiChatRequest, SettingsUpdateRequest
from backend.orchestrator import AyolynOrchestrator


def create_app(
    orchestrator: AyolynOrchestrator,
    *,
    start_scanner_on_startup: bool = False,
) -> FastAPI:
    """Create and configure the FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if start_scanner_on_startup:
            await orchestrator.start_scanner()
        yield
        if start_scanner_on_startup:
            await orchestrator.stop()

    app = FastAPI(
        title="AYOLYN EARLY PUMP INTELLIGENCE API",
        version="0.1.0",
        description="Paper-trading-only Pump.fun early discovery and analytics backend.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=orchestrator.settings.cors_origin_list,
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    copywriter = AyolynCopywriterAgent(orchestrator)

    @app.get("/api/ai/presets")
    async def get_ai_presets() -> Dict[str, Any]:
        return {
            "gemini_configured": orchestrator.settings.has_gemini_key,
            "model": orchestrator.settings.gemini_model,
            "presets": QUICK_PRESETS,
        }

    @app.post("/api/ai/chat")
    async def post_ai_chat(payload: AiChatRequest) -> Dict[str, Any]:
        return await copywriter.generate(
            prompt=payload.prompt,
            platform=payload.platform,
            tone=payload.tone,
            mint=payload.mint,
        )

    @app.get("/api/overview")
    async def get_overview() -> Dict[str, Any]:
        report = await orchestrator.analytics.build_report("all_time")
        open_trades = await orchestrator.repo.list_paper_trades(status="open")
        strategy_a_balance = await orchestrator.paper_engine.get_strategy_cash_balance("STRATEGY_A")
        return {
            "scanner_connected": orchestrator.detector.health.ws_connected,
            "helius_configured": orchestrator.settings.has_helius_key,
            "telegram_configured": orchestrator.settings.has_telegram_credentials,
            "paper_trading_only": True,
            "real_money_spent_usd": 0.0,
            "total_tokens_detected": report["total_tokens_detected"],
            "active_monitoring_sessions": orchestrator.monitor.active_count,
            "opportunities_identified": report["total_opportunity_alerts"],
            "open_paper_trades": len(open_trades),
            "virtual_starting_balance_usd": orchestrator.settings.paper_starting_balance_usd,
            "virtual_balance_usd": strategy_a_balance,
            "total_simulated_pnl_usd": report["overall"]["net_pnl_usd"],
            "win_rate_pct": report["overall"]["win_rate_pct"],
            "best_strategy": report["best_strategy"],
        }

    @app.get("/api/tokens")
    async def list_tokens(
        limit: int = Query(default=100, ge=1, le=500),
        offset: int = Query(default=0, ge=0),
    ) -> Dict[str, Any]:
        tokens = await orchestrator.repo.list_tokens(limit=limit, offset=offset)
        items: List[Dict[str, Any]] = []
        for tok in tokens:
            obs = await orchestrator.repo.get_latest_observation(tok.mint)
            score = await orchestrator.repo.get_latest_opportunity_score(tok.mint)
            risk = await orchestrator.repo.get_latest_risk_assessment(tok.mint)
            items.append(
                {
                    "mint": tok.mint,
                    "name": tok.name,
                    "symbol": tok.symbol,
                    "creator_wallet": tok.creator_wallet,
                    "created_at": tok.created_at.isoformat(),
                    "discovered_at": tok.discovered_at.isoformat(),
                    "discovery_age_seconds": tok.discovery_age_seconds,
                    "token_age_seconds": obs.token_age_seconds if obs else tok.discovery_age_seconds,
                    "graduated": tok.graduated,
                    "status": tok.status,
                    "market_cap_usd": obs.market_cap_usd if obs else None,
                    "price_usd": obs.price_usd if obs else None,
                    "price_sol": obs.price_sol if obs else None,
                    "sol_volume": round((obs.sol_spent + obs.sol_received), 4) if obs else 0.0,
                    "unique_buyers": obs.unique_buyers if obs else 0,
                    "unique_sellers": obs.unique_sellers if obs else 0,
                    "buy_sell_ratio": obs.buy_sell_ratio if obs else None,
                    "bonding_curve_progress_pct": obs.bonding_curve_progress_pct if obs else None,
                    "opportunity_score": score.total_score if score else None,
                    "score_classification": score.classification if score else None,
                    "risk_classification": risk.classification if risk else "INSUFFICIENT DATA",
                    "hard_rejected": risk.hard_rejected if risk else False,
                }
            )
        return {"tokens": items, "total": await orchestrator.repo.count_tokens()}

    @app.get("/api/tokens/{mint}")
    async def get_token_detail(mint: str) -> Dict[str, Any]:
        tok = await orchestrator.repo.get_token(mint)
        if tok is None:
            raise HTTPException(status_code=404, detail="Token not found")

        observations = await orchestrator.repo.get_token_observations(mint, limit=200)
        txs = await orchestrator.repo.get_token_transactions(mint, limit=200)
        holders = await orchestrator.repo.get_latest_holder_snapshot(mint)
        risk = await orchestrator.repo.get_latest_risk_assessment(mint)
        score = await orchestrator.repo.get_latest_opportunity_score(mint)
        creator_hist = await orchestrator.repo.get_creator_history(tok.creator_wallet)

        return {
            "token": {
                "mint": tok.mint,
                "name": tok.name,
                "symbol": tok.symbol,
                "uri": tok.uri,
                "bonding_curve": tok.bonding_curve,
                "creator_wallet": tok.creator_wallet,
                "creation_signature": tok.creation_signature,
                "creation_slot": tok.creation_slot,
                "created_at": tok.created_at.isoformat(),
                "discovered_at": tok.discovered_at.isoformat(),
                "discovery_age_seconds": tok.discovery_age_seconds,
                "graduated": tok.graduated,
                "status": tok.status,
                "solscan_url": f"https://solscan.io/token/{tok.mint}",
                "pumpfun_url": f"https://pump.fun/coin/{tok.mint}",
            },
            "creator_history": [
                {
                    "mint": h.mint,
                    "launched_at": h.launched_at.isoformat(),
                    "creator_sell_count": h.creator_sell_count,
                    "dumped_early": h.dumped_early,
                    "creator_holding_pct": h.creator_holding_pct,
                }
                for h in creator_hist
            ],
            "holders": (
                {
                    "data_status": holders.data_status,
                    "top1_holder_pct": holders.top1_holder_pct,
                    "top5_holder_pct": holders.top5_holder_pct,
                    "top10_holder_pct": holders.top10_holder_pct,
                    "creator_holding_pct": holders.creator_holding_pct,
                    "top_holders": json.loads(holders.holders_json) if holders.holders_json else [],
                }
                if holders
                else {"data_status": "unavailable", "top_holders": []}
            ),
            "risk_assessment": (
                {
                    "classification": risk.classification,
                    "hard_rejected": risk.hard_rejected,
                    "hard_rejection_reasons": json.loads(risk.hard_rejection_reasons_json or "[]"),
                    "risk_flags": json.loads(risk.risk_flags_json or "[]"),
                    "wallet_cluster_summary": risk.wallet_cluster_summary,
                    "cluster_confidence": risk.cluster_confidence,
                    "missing_fields": json.loads(risk.missing_fields_json or "[]"),
                    "summary": risk.summary,
                    "assessed_at": risk.assessed_at.isoformat(),
                }
                if risk
                else None
            ),
            "opportunity_score": (
                {
                    "total_score": score.total_score,
                    "raw_score_before_risk": score.raw_score_before_risk,
                    "classification": score.classification,
                    "overridden_by_risk": score.overridden_by_risk,
                    "breakdown": json.loads(score.breakdown_json or "[]"),
                    "explanation": score.explanation,
                    "scored_at": score.scored_at.isoformat(),
                }
                if score
                else None
            ),
            "observations": [
                {
                    "observed_at": o.observed_at.isoformat(),
                    "window_label": o.window_label,
                    "token_age_seconds": o.token_age_seconds,
                    "price_usd": o.price_usd,
                    "price_sol": o.price_sol,
                    "market_cap_usd": o.market_cap_usd,
                    "sol_spent": o.sol_spent,
                    "sol_received": o.sol_received,
                    "unique_buyers": o.unique_buyers,
                    "unique_sellers": o.unique_sellers,
                    "bonding_curve_progress_pct": o.bonding_curve_progress_pct,
                    "exit_liquidity_usd": o.exit_liquidity_usd,
                }
                for o in observations
            ],
            "transactions": [
                {
                    "signature": tx.signature,
                    "slot": tx.slot,
                    "tx_timestamp": tx.tx_timestamp.isoformat(),
                    "side": tx.side,
                    "wallet": tx.wallet,
                    "sol_amount": tx.sol_amount,
                    "token_amount": tx.token_amount,
                    "price_sol": tx.price_sol,
                    "is_creator": tx.is_creator,
                }
                for tx in txs
            ],
        }

    @app.get("/api/paper-trades")
    async def get_paper_trades(
        status: Optional[str] = Query(default=None),
        strategy: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        trades = await orchestrator.repo.list_paper_trades(status=status, strategy=strategy, limit=500)
        balances = {
            s: await orchestrator.paper_engine.get_strategy_cash_balance(s)
            for s in ("STRATEGY_A", "STRATEGY_B", "STRATEGY_C", "STRATEGY_D")
        }
        return {
            "paper_trading_only": True,
            "real_money_spent_usd": 0.0,
            "strategy_balances_usd": balances,
            "trades": [
                {
                    "id": t.id,
                    "mint": t.mint,
                    "strategy": t.strategy,
                    "status": t.status,
                    "alert_timestamp": t.alert_timestamp.isoformat(),
                    "entry_timestamp": t.entry_timestamp.isoformat(),
                    "exit_timestamp": t.exit_timestamp.isoformat() if t.exit_timestamp else None,
                    "position_size_usd": t.position_size_usd,
                    "entry_price_usd": t.entry_price_usd,
                    "current_price_usd": t.current_price_usd,
                    "exit_price_usd": t.exit_price_usd,
                    "entry_fee_usd": t.entry_fee_usd,
                    "entry_slippage_usd": t.entry_slippage_usd,
                    "exit_fee_usd": t.exit_fee_usd,
                    "exit_slippage_usd": t.exit_slippage_usd,
                    "highest_price_usd": t.highest_price_usd,
                    "lowest_price_usd": t.lowest_price_usd,
                    "max_unrealised_profit_usd": t.max_unrealised_profit_usd,
                    "max_unrealised_loss_usd": t.max_unrealised_loss_usd,
                    "unrealised_pnl_usd": t.unrealised_pnl_usd,
                    "realised_pnl_usd": t.realised_pnl_usd,
                    "realised_pnl_pct": t.realised_pnl_pct,
                    "exit_reason": t.exit_reason,
                    "entry_data_source": t.entry_data_source,
                }
                for t in trades
            ],
        }

    @app.get("/api/performance")
    async def get_performance(
        period: str = Query(default="all_time", pattern="^(all_time|daily|weekly|monthly)$"),
    ) -> Dict[str, Any]:
        return await orchestrator.analytics.build_report(period=period)

    @app.get("/api/settings")
    async def get_settings_endpoint() -> Dict[str, Any]:
        return orchestrator.settings.public_settings_dict()

    @app.put("/api/settings")
    async def update_settings_endpoint(payload: SettingsUpdateRequest) -> Dict[str, Any]:
        updates = payload.to_clean_dict()
        orchestrator.update_runtime_settings(updates)
        for k, v in updates.items():
            await orchestrator.repo.set_setting(k, v)
        await orchestrator.repo.add_system_log(
            "INFO",
            "api",
            "settings_updated",
            f"Updated runtime settings keys: {', '.join(updates.keys())}",
        )
        return orchestrator.settings.public_settings_dict()

    @app.get("/api/health")
    async def get_system_health() -> Dict[str, Any]:
        dh = orchestrator.detector.health
        logs = await orchestrator.repo.list_system_logs(limit=50)
        return {
            "websocket": {
                "connected": dh.ws_connected,
                "endpoint": dh.ws_url_masked,
                "reconnect_count": dh.reconnect_count,
                "messages_processed": dh.messages_processed,
                "last_message_at": dh.last_message_at.isoformat() if dh.last_message_at else None,
                "last_discovery_at": dh.last_discovery_at.isoformat() if dh.last_discovery_at else None,
                "last_trade_at": dh.last_trade_at.isoformat() if dh.last_trade_at else None,
                "last_error": dh.last_error,
            },
            "rpc": {
                "helius_configured": orchestrator.settings.has_helius_key,
                "last_success_at": orchestrator.rpc.last_success_at.isoformat() if orchestrator.rpc.last_success_at else None,
                "error_count": orchestrator.rpc.error_count,
                "rate_limit_warnings": orchestrator.rpc.rate_limit_warnings,
                "last_error": orchestrator.rpc.last_error,
            },
            "dexscreener": {
                "last_success_at": orchestrator.dex.last_success_at.isoformat() if orchestrator.dex.last_success_at else None,
                "error_count": orchestrator.dex.error_count,
                "rate_limit_warnings": orchestrator.dex.rate_limit_warnings,
                "last_error": orchestrator.dex.last_error,
            },
            "telegram": {
                "enabled": orchestrator.settings.telegram_enabled,
                "configured": orchestrator.settings.has_telegram_credentials,
            },
            "database": {
                "status": "connected",
                "total_tokens": await orchestrator.repo.count_tokens(),
            },
            "recent_logs": [
                {
                    "id": lg.id,
                    "created_at": lg.created_at.isoformat(),
                    "level": lg.level,
                    "component": lg.component,
                    "event_type": lg.event_type,
                    "message": lg.message,
                }
                for lg in logs
            ],
        }

    return app
