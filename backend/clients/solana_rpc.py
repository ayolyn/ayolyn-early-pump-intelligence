"""Async Helius / Solana JSON-RPC client with rate limiting and error telemetry."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from backend.clients.rate_limiter import AsyncRateLimiter, retry_async

logger = logging.getLogger(__name__)


class SolanaRPCError(RuntimeError):
    """Raised when a Solana JSON-RPC call fails."""


class RateLimitError(SolanaRPCError):
    """Raised on HTTP 429 or RPC rate-limit responses."""


class SolanaRPCClient:
    """Lightweight async JSON-RPC client for Helius / Solana Mainnet."""

    def __init__(
        self,
        rpc_url: str,
        *,
        max_rps: float = 8.0,
        timeout_seconds: float = 15.0,
    ) -> None:
        self.rpc_url = rpc_url
        self._limiter = AsyncRateLimiter(rate_per_second=max_rps)
        self._client = httpx.AsyncClient(timeout=timeout_seconds)
        self._req_id = 0
        self.last_success_at: Optional[datetime] = None
        self.last_error: Optional[str] = None
        self.error_count: int = 0
        self.rate_limit_warnings: int = 0

    async def close(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, params: Optional[List[Any]] = None) -> Any:
        self._req_id += 1
        payload = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": method,
            "params": params or [],
        }

        async def _do_call() -> Any:
            await self._limiter.acquire()
            resp = await self._client.post(self.rpc_url, json=payload)
            if resp.status_code == 429:
                self.rate_limit_warnings += 1
                self.error_count += 1
                self.last_error = f"HTTP 429 rate limited on {method}"
                raise RateLimitError(self.last_error)
            if resp.status_code >= 400:
                self.error_count += 1
                self.last_error = f"HTTP {resp.status_code} on {method}"
                raise SolanaRPCError(self.last_error)
            body = resp.json()
            if "error" in body and body["error"] is not None:
                err = body["error"]
                msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                self.error_count += 1
                self.last_error = f"RPC error on {method}: {msg}"
                if "429" in msg or "rate" in msg.lower():
                    self.rate_limit_warnings += 1
                    raise RateLimitError(self.last_error)
                raise SolanaRPCError(self.last_error)
            self.last_success_at = datetime.now(timezone.utc)
            return body.get("result")

        return await retry_async(
            _do_call,
            retries=3,
            base_delay=0.6,
            max_delay=10.0,
            retry_on=(httpx.HTTPError, RateLimitError),
            operation_name=f"solana_rpc:{method}",
        )

    async def get_transaction(self, signature: str) -> Optional[Dict[str, Any]]:
        return await self.call(
            "getTransaction",
            [
                signature,
                {
                    "encoding": "jsonParsed",
                    "commitment": "confirmed",
                    "maxSupportedTransactionVersion": 1,
                },
            ],
        )

    async def get_account_info_base64(self, pubkey: str) -> Optional[Dict[str, Any]]:
        return await self.call(
            "getAccountInfo",
            [pubkey, {"encoding": "base64", "commitment": "confirmed"}],
        )

    async def get_multiple_accounts_json_parsed(self, pubkeys: List[str]) -> List[Optional[Dict[str, Any]]]:
        if not pubkeys:
            return []
        res = await self.call(
            "getMultipleAccounts",
            [pubkeys[:100], {"encoding": "jsonParsed", "commitment": "confirmed"}],
        )
        if isinstance(res, dict) and isinstance(res.get("value"), list):
            return res["value"]
        return []

    async def get_token_largest_accounts(self, mint: str) -> Optional[List[Dict[str, Any]]]:
        res = await self.call("getTokenLargestAccounts", [mint, {"commitment": "confirmed"}])
        if isinstance(res, dict):
            return res.get("value")
        return None

    async def get_token_supply(self, mint: str) -> Optional[Dict[str, Any]]:
        res = await self.call("getTokenSupply", [mint, {"commitment": "confirmed"}])
        if isinstance(res, dict):
            return res.get("value")
        return None

    async def get_signatures_for_address(
        self,
        address: str,
        *,
        limit: int = 25,
        before: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        opts: Dict[str, Any] = {"limit": limit, "commitment": "confirmed"}
        if before:
            opts["before"] = before
        res = await self.call("getSignaturesForAddress", [address, opts])
        return res if isinstance(res, list) else []

    async def get_health(self) -> bool:
        try:
            res = await self.call("getHealth")
            return res == "ok"
        except Exception:
            return False
