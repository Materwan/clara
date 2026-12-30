"""Events pushed to your clients: reminders that fired, notifications, approval requests, alerts, server states.

Every event is stored, then handed to the listeners connected now. Each token that listens has a cursor: a client
that reconnects gets what it missed, oldest first, at least once. An event is kept until every token that listens
has read it (tokens unused for 30 days, or revoked, stop counting), and never longer than CLARA_EVENTS_MAX_DAYS.
What the Notifications tab lists (`LISTED_KINDS`) is kept for all of CLARA_EVENTS_MAX_DAYS, read or not, and carries when
you read it (`read_at`), one state for all your devices.

`targets` names the clients an event is for (`discord`, `cli`, `web`…); empty means every client.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from datetime import timedelta

from ..db import Database
from ..timeutil import iso, now_iso, utcnow

KINDS = (
    "reminder",
    "notification",
    "approval",
    "approval_resolved",
    "alert",
    "alert_resolved",
    "server",
    "schedule",
    "task",
    "update",
    "ask",
    "answer_started",  # live only (`announce`): never stored, never replayed
    "notifications_read",  # live only too: the unread count changed
)
# the kinds that have a category (routing.category_of): no approval requests, no run questions
LISTED_KINDS = ("reminder", "task", "alert", "update", "schedule", "notification")
_LISTED = f"kind IN ({','.join('?' * len(LISTED_KINDS))})"
LISTENER_IDLE_DAYS = 30
CATCH_UP_PAGE = 500  # events read at once for a client that was away; it reads on page by page
MAX_TEXT = 2_000
MAX_SAID = 6_000  # what an automation's answer may say in Discord's #general (an `ask` event): the bot splits it
MAX_TITLE = 100
# `phone` and `island` are not kinds of token: they name the `script` token called that
NAMED_TARGETS = ("phone", "island")
# who a run's question reaches; a local-only one stays on the web
ASK_TARGETS = ("web", "discord", *NAMED_TARGETS)
TARGETS = ("web", "cli", "console", "discord", "script", *NAMED_TARGETS)


@dataclass(frozen=True)
class Event:
    id: int
    kind: str
    title: str
    text: str
    payload: dict
    targets: tuple[str, ...]
    source: str
    conversation_id: str | None
    created_at: str

    def for_client(self, client: str, name: str = "") -> bool:
        """`client` is the token's kind, `name` its name (matched for a `script` token only)."""
        if not self.targets or client in self.targets:
            return True
        return client == "script" and name.lower() in NAMED_TARGETS and name.lower() in self.targets

    def describe(self) -> dict:
        return {
            "id": self.id,
            "type": self.kind,
            "title": self.title,
            "text": self.text,
            "payload": self.payload,
            "targets": list(self.targets),
            "source": self.source,
            "conversation": self.conversation_id,
            "created_at": self.created_at,
        }


def _event(row) -> Event:
    return Event(
        row["id"],
        row["kind"],
        row["title"],
        row["text"],
        json.loads(row["payload"] or "{}"),
        tuple(target for target in row["targets"].split("|") if target),
        row["source"],
        row["conversation_id"],
        row["created_at"],
    )


def _listed(client: str, name: str) -> tuple[str, list]:
    """The SQL of the listed events this client may see: `Event.for_client`, for a WHERE clause."""
    wanted = [client]
    if client == "script" and name.lower() in NAMED_TARGETS:
        wanted.append(name.lower())
    seen = " OR ".join("instr('|' || targets || '|', ?)" for _ in wanted)
    return f"{_LISTED} AND (targets = '' OR {seen})", [*LISTED_KINDS, *(f"|{target}|" for target in wanted)]


def clean_targets(targets: Iterable[str] | None) -> tuple[str, ...]:
    found: list[str] = []
    for target in targets or ():
        target = str(target).strip().lower()
        if not target:
            continue
        if target not in TARGETS:
            raise ValueError(f"Unknown client {target!r}: {', '.join(TARGETS)}.")
        if target not in found:
            found.append(target)
    return tuple(found)


class Events:
    def __init__(self, db: Database, max_days: int = 90):
        self.db = db
        self.max_days = max_days
        self._listeners: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}  # a stream's queue -> the loop it runs in
        self.closed = False

    def publish(
        self,
        kind: str,
        title: str = "",
        text: str = "",
        *,
        payload: dict | None = None,
        targets: Iterable[str] | None = None,
        source: str = "server",
        conversation_id: str | None = None,
    ) -> Event:
        if kind not in KINDS:
            raise ValueError(f"unknown event kind {kind}")
        with self.db.transaction():  # also the caller's, when it saves what this event reports: both or neither
            event_id = self.db.insert(
                "INSERT INTO events (kind, title, text, payload, targets, source, conversation_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    kind,
                    title[:MAX_TITLE],
                    text[: MAX_SAID if kind == "ask" else MAX_TEXT],
                    json.dumps(payload or {}, ensure_ascii=False),
                    "|".join(clean_targets(targets)),
                    source,
                    conversation_id,
                    now_iso(),
                ),
            )
            event = self.get(event_id)
            assert event is not None
            self.db.after_commit(lambda: self._broadcast(event))  # no stream sees an event that is rolled back
        return event

    def announce(self, kind: str, *, conversation_id: str | None = None, targets: Iterable[str] = ("web",)) -> None:
        """Tell the streams open now, and nobody later: not stored, no id (0), nothing to acknowledge."""
        self._broadcast(Event(0, kind, "", "", {}, clean_targets(targets), "server", conversation_id, now_iso()))

    def _broadcast(self, event: Event) -> None:
        for queue, loop in list(self._listeners.items()):
            self._hand(queue, loop, event)

    @staticmethod
    def _hand(queue: asyncio.Queue, loop: asyncio.AbstractEventLoop, event: Event | None) -> None:
        """Put an event in a stream's queue. `publish` is also called from worker threads (alerts, the vault, ...): a
        queue is not thread-safe, and the stream would only wake at the loop's next unrelated turn."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            queue.put_nowait(event)
            return
        with contextlib.suppress(RuntimeError):  # the loop is closed: nobody is reading that stream any more
            loop.call_soon_threadsafe(queue.put_nowait, event)

    def get(self, event_id: int) -> Event | None:
        row = self.db.one("SELECT * FROM events WHERE id = ?", (event_id,))
        return _event(row) if row else None

    def after(self, last_id: int, limit: int = 500, kinds: Iterable[str] | None = None) -> list[Event]:
        kinds = tuple(kinds or ())
        where = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else ""
        rows = self.db.all(f"SELECT * FROM events WHERE id > ?{where} ORDER BY id LIMIT ?", (last_id, *kinds, limit))
        return [_event(row) for row in rows]

    def recent(self, limit: int = 100, kinds: Iterable[str] | None = None) -> list[Event]:
        kinds = tuple(kinds or ())
        where = f" WHERE kind IN ({','.join('?' * len(kinds))})" if kinds else ""
        rows = self.db.all(f"SELECT * FROM events{where} ORDER BY id DESC LIMIT ?", (*kinds, limit))
        return [_event(row) for row in rows]

    def last_id(self) -> int:
        return int(self.db.value("SELECT MAX(id) FROM events", (), 0))

    # ------------------------------------------------------------------
    # Notifications: what the tab lists, and what you read
    # ------------------------------------------------------------------
    def listed(
        self, client: str, name: str = "", *, before: int | None = None, limit: int = 100
    ) -> list[tuple[Event, bool]]:
        """Newest first, each with whether it was read. A conversation that no longer exists is not named."""
        where, params = _listed(client, name)
        if before is not None:
            where += " AND id < ?"
            params.append(before)
        rows = self.db.all(
            "SELECT id, kind, title, text, payload, targets, source, created_at, read_at,"
            " (SELECT c.id FROM conversations c WHERE c.id = events.conversation_id) AS conversation_id"
            f" FROM events WHERE {where} ORDER BY id DESC LIMIT ?",
            (*params, limit),
        )
        return [(_event(row), row["read_at"] is not None) for row in rows]

    def unread(self, client: str, name: str = "") -> int:
        where, params = _listed(client, name)
        return int(self.db.value(f"SELECT COUNT(*) FROM events WHERE {where} AND read_at IS NULL", params, 0))

    def mark_read(self, client: str, name: str = "", *, event_id: int | None = None, up_to: int | None = None) -> bool:
        """One notification, or every one (up to `up_to`, so one that came in unseen stays unread). False: no such one."""
        where, params = _listed(client, name)
        if event_id is not None:
            where += " AND id = ?"
            params.append(event_id)
            if self.db.value(f"SELECT id FROM events WHERE {where}", params) is None:
                return False
        elif up_to is not None:
            where += " AND id <= ?"
            params.append(up_to)
        changed = self.db.execute(
            f"UPDATE events SET read_at = ? WHERE {where} AND read_at IS NULL", (now_iso(), *params)
        ).rowcount
        if changed:
            self.announce("notifications_read")
        return True

    # ------------------------------------------------------------------
    # Cursors
    # ------------------------------------------------------------------
    def cursor(self, token_id: int) -> int | None:
        value = self.db.value("SELECT last_event_id FROM event_cursors WHERE token_id = ?", (token_id,))
        return None if value is None else int(value)

    def acknowledge(self, token_id: int, event_id: int) -> None:
        self.db.execute(
            "INSERT INTO event_cursors (token_id, last_event_id, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (token_id) DO UPDATE SET last_event_id = MAX(last_event_id, excluded.last_event_id),"
            " updated_at = excluded.updated_at",
            (token_id, event_id, now_iso()),
        )

    async def listen(
        self, token_id: int, client: str, after: int | None = None, name: str = ""
    ) -> AsyncIterator[Event]:
        """The events for this client: what it missed since its cursor (or `after`), then each new one as it comes.
        A token that never listened starts from now. The caller acknowledges what it delivered."""
        queue: asyncio.Queue = asyncio.Queue()
        self._listeners[queue] = asyncio.get_running_loop()
        try:
            start = after if after is not None else self.cursor(token_id)
            if start is None:
                start = self.last_id()
                self.acknowledge(token_id, start)
            seen = start
            while True:  # a long absence is more than one page: read on until nothing older than now is left
                page = self.after(seen, CATCH_UP_PAGE)
                for event in page:
                    seen = event.id
                    if event.for_client(client, name):
                        yield event
                if len(page) < CATCH_UP_PAGE:
                    break
            while not self.closed:
                event = await queue.get()
                if event is None:  # the server is going away: the stream ends
                    return
                if event.id:  # 0: announced, not stored
                    if event.id <= seen:
                        continue
                    seen = event.id
                if event.for_client(client, name):
                    yield event
        finally:
            self._listeners.pop(queue, None)

    def close(self) -> None:
        """End every live stream (the server stops): clients reconnect when it is back."""
        self.closed = True
        for queue, loop in list(self._listeners.items()):
            self._hand(queue, loop, None)

    @property
    def listeners(self) -> int:
        return len(self._listeners)

    def prune(self) -> int:
        """Delete anything older than max_days, and what every active listener has read (and is a day old) unless the
        Notifications tab lists it."""
        now = utcnow()
        active_since = iso(now - timedelta(days=LISTENER_IDLE_DAYS))
        floor = self.db.value(
            "SELECT MIN(c.last_event_id) FROM event_cursors c JOIN tokens t ON t.id = c.token_id"
            " WHERE t.revoked_at IS NULL AND c.updated_at >= ?",
            (active_since,),
        )
        deleted = self.db.execute(
            "DELETE FROM events WHERE created_at < ?", (iso(now - timedelta(days=self.max_days)),)
        ).rowcount
        if floor is not None:
            deleted += self.db.execute(
                f"DELETE FROM events WHERE id <= ? AND created_at < ? AND NOT {_LISTED}",
                (floor, iso(now - timedelta(days=1)), *LISTED_KINDS),
            ).rowcount
        return deleted
