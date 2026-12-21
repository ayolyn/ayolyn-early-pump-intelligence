"""Async Telegram Bot API client (backend-only credentials)."""

from __future__ import annotations

import logging
from typing import Optional, Tuple

import httpx

from backend.clients.rate_limiter import AsyncRateLimiter, retry_async

logger = logging.getLogger(__name__)


class TelegramClient:
    """Sends alerts via Telegram Bot API sendMessage with rate limiting."""

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        *,
        enabled: bool = False,
        timeout_seconds: float = 10.0,
    ) -> None:
        self._bot_token = bot_token
        self._chat_id = chat_id
        self.enabled = enabled
        self._limiter = AsyncRateLimiter(rate_per_second=1.0, capacity=2.0)
        self._client = httpx.AsyncClient(timeout=timeout_seconds)

    @property
    def is_configured(self) -> bool:
        return (
            self.enabled
            and bool(self._bot_token)
            and self._bot_token != "your_telegram_bot_token_here"
            and bool(self._chat_id)
            and self._chat_id != "your_telegram_chat_id_here"
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def send_message(self, text: str) -> Tuple[str, Optional[str], Optional[str]]:
        """Send a Telegram message.

        Returns (status, telegram_message_id, error_detail) where status is one of:
        'sent', 'skipped_unconfigured', or 'failed'.
        """
        if not self.is_configured:
            return "skipped_unconfigured", None, "Telegram disabled or credentials not configured"

        url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
        payload = {
            "chat_id": self._chat_id,
            "text": text,
            "disable_web_page_preview": True,
        }

        async def _do_post():
            await self._limiter.acquire()
            resp = await self._client.post(url, json=payload)
            resp.raise_for_status()
            return resp.json()

        try:
            body = await retry_async(
                _do_post,
                retries=2,
                base_delay=1.0,
                max_delay=5.0,
                retry_on=(httpx.HTTPError,),
                operation_name="telegram:sendMessage",
            )
            msg_id = str((body.get("result") or {}).get("message_id", ""))
            return "sent", msg_id or None, None
        except Exception as exc:
            logger.error("Telegram sendMessage failed: %s", exc)
            return "failed", None, str(exc)
