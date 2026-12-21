"""Async token-bucket rate limiter and exponential backoff retry helpers."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from typing import Awaitable, Callable, TypeVar

logger = logging.getLogger(__name__)
T = TypeVar("T")


class AsyncRateLimiter:
    """Simple, thread/task-safe token-bucket rate limiter."""

    def __init__(self, rate_per_second: float, capacity: float | None = None) -> None:
        self._rate = max(rate_per_second, 0.1)
        self._capacity = capacity if capacity is not None else max(1.0, self._rate)
        self._tokens = self._capacity
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            elapsed = now - self._last_refill
            self._tokens = min(self._capacity, self._tokens + elapsed * self._rate)
            self._last_refill = now
            if self._tokens < 1.0:
                wait_time = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait_time)
                self._tokens = 0.0
                self._last_refill = time.monotonic()
            else:
                self._tokens -= 1.0


async def retry_async(
    func: Callable[[], Awaitable[T]],
    *,
    retries: int = 3,
    base_delay: float = 0.5,
    max_delay: float = 15.0,
    retry_on: tuple[type[Exception], ...] = (Exception,),
    operation_name: str = "operation",
) -> T:
    """Execute an async callable with exponential backoff + jitter."""
    attempt = 0
    while True:
        try:
            return await func()
        except retry_on as exc:
            attempt += 1
            if attempt > retries:
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            jitter = random.uniform(0, delay * 0.25)
            sleep_for = delay + jitter
            logger.warning(
                "%s failed (attempt %d/%d): %s — retrying in %.2fs",
                operation_name,
                attempt,
                retries,
                exc,
                sleep_for,
            )
            await asyncio.sleep(sleep_for)
