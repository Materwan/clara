"""What Clara's three GitHub clients (the connector, the project snapshot, the updater) share. Each keeps its own
messages for the person."""

from __future__ import annotations

import re

import httpx

from .http_retry import MAX_WAIT

API = "https://api.github.com"
# owner/name; "." and ".." are refused: the HTTP client would resolve them and reach another endpoint of the API
REPO = re.compile(r"^(?!\.\.?/)[A-Za-z0-9_.-]{1,100}/(?!\.\.?$)[A-Za-z0-9_.-]{1,100}$")


def headers(token: str | None = None, *, accept: str = "application/vnd.github+json", agent: str = "clara") -> dict:
    found = {"Accept": accept, "X-GitHub-Api-Version": "2022-11-28", "User-Agent": agent}
    if token:
        found["Authorization"] = f"Bearer {token}"
    return found


def rate_limited(response: httpx.Response) -> bool:
    """The hourly allowance is used up."""
    return response.status_code in (403, 429) and response.headers.get("x-ratelimit-remaining") == "0"


def no_retry(response: httpx.Response) -> bool:
    """A limit that a few seconds will not lift: GitHub asks not to be asked again before the time it gives."""
    wait = response.headers.get("retry-after", "")
    return rate_limited(response) or (wait.isdigit() and int(wait) > MAX_WAIT)
