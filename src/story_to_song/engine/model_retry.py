"""Bounded HTTP retries in the credential-isolated model process; no business state."""

import asyncio
import math
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx2

MAX_RETRIES = 2
MAX_RETRY_WAIT_SECONDS = 30


class RetryBudget:
    def __init__(self, method: str, timeout: float):
        self.method = method.upper()
        self.deadline = time.monotonic() + timeout
        self.retries = 0
        self.waited = 0.0

    @property
    def remaining(self):
        return max(0.0, self.deadline - time.monotonic())

    def delay(self, status: int, headers) -> float | None:
        # A generation POST may already be billable on a gateway 5xx/408.
        retryable = status == 429 or self.method in {"GET", "HEAD"} and status in {502, 503, 504}
        if not retryable or self.retries >= MAX_RETRIES:
            return None
        delay = 2 ** self.retries + random.uniform(0, 0.25)
        hint = headers.get("Retry-After")
        if hint:
            try:
                seconds = float(hint)
            except ValueError:
                try:
                    date = parsedate_to_datetime(hint)
                    seconds = (date - datetime.now(timezone.utc)).total_seconds()
                except (TypeError, ValueError, OverflowError):
                    seconds = -1
            if math.isfinite(seconds) and seconds >= 0:
                delay = max(delay, seconds)
        # Never shorten the server's requested wait or extend the caller's deadline.
        if delay + self.waited > MAX_RETRY_WAIT_SECONDS or delay + 1 >= self.remaining:
            return None
        self.retries += 1
        self.waited += delay
        return delay


def request_with_retry(send, *, method: str, timeout: float):
    """Retry only received rejection responses, never transport exceptions."""
    budget = RetryBudget(method, timeout)
    while True:
        response = send(budget.remaining)
        delay = budget.delay(response.status_code, response.headers)
        if delay is None:
            return response
        response.close()
        time.sleep(delay)
        if budget.remaining <= 1:
            return response


class AsyncRetryTransport(httpx2.AsyncBaseTransport):
    """Retry before handing headers/body to the SDK, including streaming calls."""

    def __init__(self, timeout: float, transport=None):
        self.timeout = timeout
        self.transport = transport if transport is not None else httpx2.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request):
        budget = RetryBudget(request.method, self.timeout)
        # SDK model requests contain buffered JSON; reuse the exact bytes on rejection.
        await request.aread()
        while True:
            remaining = budget.remaining
            request.extensions["timeout"] = {
                key: min(value, remaining) if value is not None else remaining
                for key, value in request.extensions.get("timeout", {}).items()
            }
            response = await self.transport.handle_async_request(request)
            delay = budget.delay(response.status_code, response.headers)
            if delay is None:
                return response
            try:
                await asyncio.sleep(delay)
            except BaseException:
                await response.aclose()
                raise
            if budget.remaining <= 1:
                return response
            await response.aclose()

    async def aclose(self):
        await self.transport.aclose()
