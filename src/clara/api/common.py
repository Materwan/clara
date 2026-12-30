"""What the routers share: the error shape, who is calling, server-sent events, and the mapping of failures to HTTP.

Every error is `{"error": {"code": "...", "message": "..."}}`. Requests carry no identity fields: the token says which
client is calling, by its kind (web, cli, console, discord, script). An `X-Clara-Client` header is ignored: it is a claim,
and any token could make it (audit API-2).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse

from ..auth import TokenInfo
from ..panel.forms import CLIENTS as FORM_CLIENTS

if TYPE_CHECKING:
    from ..gate.approvals import Approvals
    from ..services import Services

log = logging.getLogger("clara.api")

KEEPALIVE_SECONDS = 15.0
CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "too_large",
    422: "unprocessable",
    429: "rate_limited",
    500: "internal",
    502: "model_failed",
    503: "unavailable",
    504: "timeout",
}


class ApiError(HTTPException):
    def __init__(self, status: int, message: str, code: str | None = None, headers: dict | None = None):
        super().__init__(status, message, headers)
        self.code = code or CODES.get(status, "error")


def error_body(status: int, message: str, code: str | None = None) -> dict:
    return {"error": {"code": code or CODES.get(status, "error"), "message": message}}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def http_error(request: Request, error: HTTPException) -> JSONResponse:
        code = getattr(error, "code", None)
        return JSONResponse(
            error_body(error.status_code, str(error.detail), code),
            error.status_code,
            headers=getattr(error, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item.get('loc', ())[1:]) or 'body'}: {item.get('msg')}"
            for item in error.errors()
        )
        return JSONResponse(error_body(422, problems or "Invalid request."), 422)

    @app.exception_handler(Exception)
    async def crash(request: Request, error: Exception) -> JSONResponse:
        log.exception("%s %s failed", request.method, request.url.path)
        return JSONResponse(error_body(500, "Something went wrong on the server (see its log)."), 500)


@dataclass(frozen=True)
class Caller:
    """Who sent a request: the token (by its name), and whether it came through the browser."""

    token: TokenInfo
    web_session: int | None = None

    @property
    def name(self) -> str:
        return self.token.name

    @property
    def client(self) -> str:
        """The token's kind: every decision about which client is calling is made from it, never from a header."""
        return self.token.client

    @property
    def may_answer_questions(self) -> bool:
        """Is this caller shown Clara's questions (`ask`) and allowed to answer them? The web site, and a script
        token that may answer approvals (the desktop island, the phone app): one with `approvals: none` is not."""
        return self.client in FORM_CLIENTS or (self.token.client == "script" and self.token.approvals != "none")


def caller(request: Request) -> Caller:
    found = getattr(request.state, "caller", None)
    if found is None:
        raise ApiError(401, "Sign in first: send Authorization: Bearer <token>.")
    return found


WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})
# the approval scopes a token may have for each declaration; "public" is a route reached with no token
ALLOWED = {"all": ("all",), "safe": ("all", "safe"), "any": ("all", "safe", "none")}
NOT_DECLARED = "This token may not do this: it takes a token with the approval scope `all`."


class Needs:
    """What one write route asks of the token that calls it (see `needs`)."""

    def __init__(self, scope: Literal["all", "safe", "any", "public"], refusal: str = NOT_DECLARED):
        self.scope = scope
        self.refusal = refusal

    async def __call__(self, request: Request) -> None:
        if self.scope != "public" and caller(request).token.approvals not in ALLOWED[self.scope]:
            raise ApiError(403, self.refusal)


def needs(scope: Literal["all", "safe", "any", "public"], refusal: str = NOT_DECLARED):
    """For `dependencies=[...]` of a write route. Declare it on the route itself, not on a router: `declared` reads the route."""
    return Depends(Needs(scope, refusal))


def declared(route: object) -> Needs | None:
    for found in getattr(route, "dependencies", ()):
        if isinstance(found.dependency, Needs):
            return found.dependency
    return None


async def closed_by_default(request: Request) -> None:
    """A dependency of the whole application: a write route that declares nothing is open to scope `all` only."""
    if request.method in WRITES and declared(request.scope.get("route")) is None:
        await Needs("all")(request)


def services(request: Request) -> Services:
    return request.app.state.services


def refuse_when_stopping(request: Request) -> None:
    if services(request).lifecycle.stopping:
        raise ApiError(503, "Clara is stopping and takes no new question.", "stopping")


def failure(error: Exception, what: str) -> ApiError:
    """The HTTP answer to a failure of the agent or a model."""
    from ..agent.model import ModelTimeout
    from ..agent.runs import Stopped
    from ..agent.turn import (
        ClientToolTimeout,
        NoSuchConversation,
        NothingToCompact,
        NothingToTitle,
        PromptTooLarge,
        ServerStopping,
    )
    from ..llm import NoModel
    from ..timeutil import ZoneError

    if isinstance(error, (NothingToCompact, NothingToTitle)):
        return ApiError(409, str(error))
    if isinstance(error, NoSuchConversation):
        return ApiError(404, str(error))
    if isinstance(error, Stopped):
        return ApiError(409, f"The answer was stopped: {error}.")
    if isinstance(error, PromptTooLarge):
        return ApiError(413, str(error))
    if isinstance(error, (ValueError, ZoneError)):
        return ApiError(422, str(error))
    if isinstance(error, ServerStopping):
        return ApiError(503, str(error), "stopping")
    if isinstance(error, NoModel):
        return ApiError(503, str(error), "no_model")
    if isinstance(error, (ModelTimeout, ClientToolTimeout)):
        return ApiError(504, str(error))
    log.exception("%s failed", what)
    return ApiError(502, f"The language model failed ({type(error).__name__}).")


def error_event(error: Exception, what: str) -> dict:
    problem = failure(error, what)
    return {"type": "error", "status": problem.status_code, "code": problem.code, "message": str(problem.detail)}


# ----------------------------------------------------------------------
# Server-sent events
# ----------------------------------------------------------------------
def sse(event: dict, event_id: int | None = None) -> str:
    head = f"id: {event_id}\n" if event_id is not None else ""
    return f"{head}event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


async def with_keepalive(
    events: AsyncIterator[dict], interval: float = KEEPALIVE_SECONDS
) -> AsyncIterator[dict | None]:
    """The events, and a None every `interval` seconds of silence (proxies drop idle connections)."""
    iterator = events.__aiter__()
    pending = asyncio.ensure_future(iterator.__anext__())
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield None
                continue
            try:
                event = pending.result()
            except StopAsyncIteration:
                return
            yield event
            pending = asyncio.ensure_future(iterator.__anext__())
    finally:
        pending.cancel()
        with contextlib.suppress(BaseException):
            await pending
        with contextlib.suppress(Exception):
            await iterator.aclose()  # type: ignore[attr-defined]


async def for_token(
    events: AsyncIterator[dict | None], token: TokenInfo, approvals: Approvals, queued_behind: Callable[[], str]
) -> AsyncIterator[dict | None]:
    """A turn's stream as this token gets it: nothing about a request it may not answer. While the turn waits on such a
    request it is told only that (`waiting_elsewhere`, once per wait, `on: false` when the wait is over), so its person is
    not left without a word. `queued_behind`: the turn that waits so in front of this one, "" for none; asked until this
    one says something."""

    def hidden(approval_id: str | int) -> bool:
        found = approvals.get(int(approval_id))
        return found is not None and not token.may_answer(found.level)

    held = told = started = False
    async for event in _from_start(events):
        if event is None:  # the start, then each silence: a queued turn says nothing until its turn comes
            if not started and not told and queued_behind():
                told = True
                yield {"type": "waiting_elsewhere", "on": True}
            yield None
            continue
        if not started:
            started = True
            if told:
                told = False
                yield {"type": "waiting_elsewhere", "on": False}
        if event["type"] == "approval" and not token.may_answer(event["approval"]["level"]):
            continue
        if event["type"] == "waiting":
            items = [item for item in event["items"] if item["kind"] != "approval" or not hidden(item["id"])]
            held = len(items) < len(event["items"])
            yield {**event, "items": items}
            if told and not held:
                told = False
                yield {"type": "waiting_elsewhere", "on": False}
            continue
        yield event
        if event["type"] == "wait" and event["on"] and held and not told:
            told = True
            yield {"type": "waiting_elsewhere", "on": True}


async def _from_start(events: AsyncIterator[dict | None]) -> AsyncIterator[dict | None]:
    yield None
    async for event in events:
        yield event


def event_stream(lines: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(
        lines, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
