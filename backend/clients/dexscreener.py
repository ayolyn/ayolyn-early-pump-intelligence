"""DexScreener Public REST API client (free, no key required, 300 req/min)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from backend.clients.rate_limiter import AsyncRateLimiter, retry_async

logger = logging.getLogger(__name__)


class DexScreenerClient:
    """Async client for DexScreener public Solana endpoints."""

    def __init__(
        self,
        base_url: str = "https://api.dexscreener.com",
        *,
        max_rpm: int = 240,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._limiter = AsyncRateLimiter(rate_per_second=max(0.5, max_rpm / 60.0), capacity=5.0)
        self._client = httpx.AsyncClient(timeout=timeout_seconds)
        self.last_success_at: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.error_count: int = 0
        self.rate_limit_warnings: int = 0

    async def close(self) -> None:
        await self._client.aclose()

    async def _get_json(self, path: str) -> Any:
        url = f"{self.base_url}{path}"

        async def _do_get() -> Any:
            await self._limiter.acquire()
            resp = await self._client.get(url)
            if resp.status_code == 429:
                self.rate_limit_warnings += 1
                self.error_count += 1
                self.last_error = f"DexScreener HTTP 429 on {path}"
                raise httpx.HTTPStatusError(self.last_error, request=resp.request, response=resp)
            resp.raise_for_status()
            self.last_success_at = datetime.now(timezone.utc)
            return resp.json()

        return await retry_async(
            _do_get,
            retries=2,
            base_delay=0.5,
            max_delay=5.0,
            retry_on=(httpx.HTTPError,),
            operation_name=f"dexscreener:{path}",
        )

    async def get_token_pairs(self, mint: str) -> List[Dict[str, Any]]:
        """Fetch all Solana pairs for a token mint via /tokens/v1/solana/{mint}."""
        try:
            data = await self._get_json(f"/tokens/v1/solana/{mint}")
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and isinstance(data.get("pairs"), list):
                return data["pairs"]
            return []
        except Exception as exc:
            self.error_count += 1
            self.last_error = str(exc)
            logger.debug("DexScreener token lookup failed for %s: %s", mint, exc)
            return []

    async def get_tokens_pairs_batch(self, mints: List[str]) -> Dict[str, List[Dict[str, Any]]]:
        """Batch fetch Solana pairs for up to 30 mints per request via /tokens/v1/solana/{mints}."""
        grouped: Dict[str, List[Dict[str, Any]]] = {m: [] for m in mints}
        for i in range(0, len(mints), 30):
            chunk = mints[i : i + 30]
            if not chunk:
                continue
            try:
                joined = ",".join(chunk)
                data = await self._get_json(f"/tokens/v1/solana/{joined}")
                pairs = data if isinstance(data, list) else (data.get("pairs") if isinstance(data, dict) else [])
                for pair in pairs or []:
                    base_addr = (pair.get("baseToken") or {}).get("address")
                    if base_addr in grouped:
                        grouped[base_addr].append(pair)
            except Exception as exc:
                self.error_count += 1
                self.last_error = str(exc)
                logger.debug("DexScreener batch lookup failed: %s", exc)
        return grouped

    async def get_pair(self, pair_address: str) -> Optional[Dict[str, Any]]:
        """Fetch a single Solana pair via /latest/dex/pairs/solana/{pairAddress}."""
        try:
            data = await self._get_json(f"/latest/dex/pairs/solana/{pair_address}")
            if isinstance(data, dict):
                if isinstance(data.get("pair"), dict):
                    return data["pair"]
                pairs = data.get("pairs")
                if isinstance(pairs, list) and pairs:
                    return pairs[0]
            return None
        except Exception as exc:
            self.error_count += 1
            self.last_error = str(exc)
            logger.debug("DexScreener pair lookup failed for %s: %s", pair_address, exc)
            return None

    @staticmethod
    def select_best_pair(pairs: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Pick the highest-liquidity Solana pair from DexScreener results."""
        if not pairs:
            return None

        def _liq(p: Dict[str, Any]) -> float:
            liq = p.get("liquidity") or {}
            try:
                return float(liq.get("usd") or 0.0)
            except (TypeError, ValueError):
                return 0.0

        return max(pairs, key=_liq)
