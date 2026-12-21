"""Free SOL/USD price feed using DexScreener SOL/USDC Raydium pair.

Returns None when unavailable rather than fabricating a SOL price.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from backend.clients.dexscreener import DexScreenerClient
from backend.constants import RAYDIUM_SOL_USDC_PAIR

logger = logging.getLogger(__name__)


class SolPriceProvider:
    """Caches live SOL/USD spot price from DexScreener with configurable TTL."""

    def __init__(self, dex_client: DexScreenerClient, ttl_seconds: float = 30.0) -> None:
        self._dex = dex_client
        self._ttl = ttl_seconds
        self._cached_price: Optional[float] = None
        self._cached_at: float = 0.0

    async def get_sol_usd(self) -> Optional[float]:
        now = time.monotonic()
        if self._cached_price is not None and (now - self._cached_at) < self._ttl:
            return self._cached_price

        pair = await self._dex.get_pair(RAYDIUM_SOL_USDC_PAIR)
        if pair and pair.get("priceUsd"):
            try:
                price = float(pair["priceUsd"])
                if price > 0:
                    self._cached_price = price
                    self._cached_at = now
                    return price
            except (TypeError, ValueError):
                pass

        # Return stale cached price only if within 5 minutes, else None
        if self._cached_price is not None and (now - self._cached_at) < 300.0:
            return self._cached_price
        return None
