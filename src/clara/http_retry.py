"""Trying an HTTP request again when the service says "not now"."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx

ATTEMPTS = 3
MAX_WAIT = 5.0  # seconds, whatever Retry-After says


async def retrying(
    method: str,
    send: Callable[[], Awaitable[httpx.Response]],
    *,
    give_up: Callable[[httpx.Response], bool] | None = None,
) -> httpx.Response:
    """`send()`, again after a 429 or a 503, three times in all. 429 means the request was refused before it was
    handled; a 503 may come after a POST was handled (a message sent), so a POST is not repeated after one. The last
    answer comes back whatever its status; `give_up` stops earlier."""
    for attempt in range(1, ATTEMPTS + 1):
        response = await send()
        busy = response.status_code == 429 or (response.status_code == 503 and method.upper() != "POST")
        if not busy or attempt == ATTEMPTS or (give_up and give_up(response)):
            break
        try:
            wait = float(response.headers.get("retry-after", "1"))
        except ValueError:
            wait = 1.0
        await asyncio.sleep(max(0.0, min(wait, MAX_WAIT)))
    return response
