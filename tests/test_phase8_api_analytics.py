"""Phase 8 & 9 tests: FastAPI endpoints, settings persistence, and orchestrator error isolation."""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from backend.api.app import create_app
from backend.config import Settings
from backend.orchestrator import AyolynOrchestrator
from tests.fixtures.pump_events import make_pubkey


@pytest.mark.asyncio
async def test_fastapi_endpoints_and_settings_update(db_repo):
    settings = Settings()
    orchestrator = AyolynOrchestrator(settings, db_repo)
    app = create_app(orchestrator, start_scanner_on_startup=False)

    mint = make_pubkey(120)
    now = datetime.now(timezone.utc)
    await db_repo.create_token_if_not_exists(
        mint=mint, name="ApiCoin", symbol="API", uri=None,
        bonding_curve=make_pubkey(121), creator_wallet=make_pubkey(122),
        creation_signature="SigApiCreate", creation_slot=700_000_000,
        created_at=now, discovered_at=now, discovery_age_seconds=1.5,
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        r_ov = await client.get("/api/overview")
        assert r_ov.status_code == 200
        ov = r_ov.json()
        assert ov["paper_trading_only"] is True
        assert ov["real_money_spent_usd"] == 0.0
        assert ov["total_tokens_detected"] == 1

        r_toks = await client.get("/api/tokens")
        assert r_toks.status_code == 200
        assert len(r_toks.json()["tokens"]) == 1

        r_det = await client.get(f"/api/tokens/{mint}")
        assert r_det.status_code == 200
        assert r_det.json()["token"]["mint"] == mint

        r_pt = await client.get("/api/paper-trades")
        assert r_pt.status_code == 200
        assert r_pt.json()["real_money_spent_usd"] == 0.0

        r_perf = await client.get("/api/performance?period=daily")
        assert r_perf.status_code == 200
        assert r_perf.json()["period"] == "daily"

        r_set = await client.put(
            "/api/settings",
            json={"score_opportunity_threshold": 74.0, "paper_position_size_usd": 6.0},
        )
        assert r_set.status_code == 200
        assert r_set.json()["score_opportunity_threshold"] == 74.0
        assert r_set.json()["paper_position_size_usd"] == 6.0

        r_health = await client.get("/api/health")
        assert r_health.status_code == 200
        assert r_health.json()["database"]["status"] == "connected"

        r_presets = await client.get("/api/ai/presets")
        assert r_presets.status_code == 200
        assert len(r_presets.json()["presets"]) >= 4

        r_ai = await client.post(
            "/api/ai/chat",
            json={
                "prompt": "Write a crisp X post about this coin",
                "platform": "twitter_post",
                "tone": "sharp_terminal",
                "mint": mint,
            },
        )
        assert r_ai.status_code == 200
        ai_body = r_ai.json()
        assert "API" in ai_body["reply"]
        assert mint in ai_body["reply"]

    await orchestrator.stop()
