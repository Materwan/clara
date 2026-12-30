"""The event stream (reminders, notifications, approvals, alerts, server states) and notifications sent by clients.

GET  /v1/events/stream     server-sent events: what this token missed since its cursor, then each new one.
                           `Last-Event-ID` (or `after`) resumes from an event; a token that never listened
                           starts from now. To the Discord bot each event also says its `channel`.
                           With `ack=client` the cursor moves only when the client calls `POST /v1/events/ack` after
                           showing an event; without it, as soon as the event is written to the stream.
GET  /v1/events            the recent events (a client's inbox)
POST /v1/events/ack        moves this token's cursor (a client that shows events without streaming them)
POST /v1/notifications     a client notifies you (at most 10 a minute)
GET  /v1/notifications     what the Notifications tab lists: every event with a category, newest first
GET  /v1/notifications/unread           how many of them you have not read
POST /v1/notifications/{id}/read        you saw this one (one state for all your devices)
POST /v1/notifications/read             you read them all
"""

from __future__ import annotations

import contextlib
import time
from collections import deque
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Header, Query, Request
from pydantic import BaseModel, Field

from ..auth.tokens import TokenInfo
from ..events import KINDS, Event
from ..events.routing import BY_ID, category_of, route
from .common import ApiError, caller, event_stream, needs, services, sse, with_keepalive

router = APIRouter(prefix="/v1", tags=["events"])

NOTIFICATIONS_PER_MINUTE = 10
_sent: deque[float] = deque()


def described(event: Event) -> dict:
    """An event as a client reads it, with its category (none for approvals, questions and server states)."""
    category = category_of(event.kind, event.source, event.payload)
    return event.describe() if category is None else {**event.describe(), "category": category}


def _not_for(event: Event, token: TokenInfo) -> bool:
    """An event about a request this token may not answer: it is told nothing about it."""
    if event.kind not in ("approval", "approval_resolved"):
        return False
    return not token.may_answer(event.payload.get("approval", {}).get("level", "destructive"))


@router.get("/events/stream")
async def stream(
    request: Request,
    after: int | None = Query(None, ge=0),
    last_event_id: str | None = Header(None, alias="Last-Event-ID"),
    ack: Literal["client"] | None = None,
):
    who = caller(request)
    s = services(request)
    start = after
    if start is None and last_event_id and last_event_id.isdigit():
        start = int(last_event_id)

    async def events() -> AsyncIterator[dict]:
        # `last`: what has an id up to it happened before this connection (a client may show it without announcing it)
        yield {"type": "server", "state": s.lifecycle.state, "boot": s.boot_id, "last": s.events.last_id()}
        async for event in s.events.listen(who.token.id, who.client, start, who.name):
            if _not_for(event, who.token):
                continue
            item = {**described(event), "_id": event.id or None}
            if (
                who.client == "discord"
            ):  # the channel is told at delivery, so a change of routes applies to a stream already open
                channel = route(event, s.runtime.get("discord_routes"))
                if channel is not None:
                    item["channel"] = channel
            yield item

    async def lines() -> AsyncIterator[str]:
        async with contextlib.aclosing(with_keepalive(events())) as items:
            async for item in items:
                if item is None:
                    yield ": keepalive\n\n"
                    continue
                event_id = item.pop("_id", None)
                yield sse(item, event_id)
                if event_id is not None and ack is None:  # an older client: it never acknowledges
                    s.events.acknowledge(who.token.id, event_id)

    return event_stream(lines())


@router.get("/events")
def recent(request: Request, limit: int = Query(100, ge=1, le=500), kinds: str = Query("", max_length=200)) -> dict:
    wanted = [kind for kind in kinds.split(",") if kind]
    unknown = set(wanted) - set(KINDS)
    if unknown:
        raise ApiError(422, f"Unknown kinds: {', '.join(sorted(unknown))}.")
    who = caller(request)
    s = services(request)
    found = [
        event
        for event in s.events.recent(limit, wanted)
        if event.for_client(who.client, who.name) and not _not_for(event, who.token)
    ]
    return {"events": [described(event) for event in found], "cursor": s.events.cursor(who.token.id)}


class Ack(BaseModel):
    id: int = Field(ge=0)


@router.post("/events/ack", dependencies=[needs("any")])
def ack(body: Ack, request: Request) -> dict:
    services(request).events.acknowledge(caller(request).token.id, body.id)
    return {"ok": True}


class Notification(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    title: str = Field(default="", max_length=100)
    targets: list[str] = Field(default_factory=list, max_length=5)


@router.post("/notifications", status_code=201, dependencies=[needs("any")])
def notify(body: Notification, request: Request) -> dict:
    now = time.monotonic()
    while _sent and _sent[0] < now - 60:
        _sent.popleft()
    if len(_sent) >= NOTIFICATIONS_PER_MINUTE:
        raise ApiError(429, f"At most {NOTIFICATIONS_PER_MINUTE} notifications a minute.")
    who = caller(request)
    try:
        event = services(request).events.publish(
            "notification", body.title or "Notification", body.text, targets=body.targets, source=f"client:{who.name}"
        )
    except ValueError as error:
        raise ApiError(422, str(error)) from None
    _sent.append(now)
    return event.describe()


@router.get("/notifications")
def notifications(
    request: Request, limit: int = Query(100, ge=1, le=500), before: int | None = Query(None, ge=1)
) -> dict:
    who = caller(request)
    events = services(request).events
    found = events.listed(who.client, who.name, before=before, limit=limit + 1)
    items = []
    for event, read in found[:limit]:
        item = described(event)
        items.append({**item, "category_label": BY_ID[item["category"]].label, "read": read})
    return {"notifications": items, "more": len(found) > limit, "unread": events.unread(who.client, who.name)}


@router.get("/notifications/unread")
def unread(request: Request) -> dict:
    who = caller(request)
    return {"unread": services(request).events.unread(who.client, who.name)}


class ReadAll(BaseModel):
    up_to: int | None = Field(default=None, ge=0)


@router.post("/notifications/read", dependencies=[needs("any")])
def read_all(body: ReadAll, request: Request) -> dict:
    who = caller(request)
    events = services(request).events
    events.mark_read(who.client, who.name, up_to=body.up_to)
    return {"unread": events.unread(who.client, who.name)}


@router.post("/notifications/{notification_id}/read", dependencies=[needs("any")])
def read_one(notification_id: int, request: Request) -> dict:
    who = caller(request)
    events = services(request).events
    if not events.mark_read(who.client, who.name, event_id=notification_id):
        raise ApiError(404, "No such notification.")
    return {"unread": events.unread(who.client, who.name)}
