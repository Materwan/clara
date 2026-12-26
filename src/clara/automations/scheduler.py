"""When runs are due: the events that come in (triggers, `ingest`), the instants of cron and date nodes, and which
queued run may start."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import datetime, timedelta

from ..timeutil import iso, now_iso, parse_iso, zone
from . import tree as trees
from .events import SourceEvent, StoredEvent
from .store import Automation, AutomationError, _automation

MAX_QUEUED = 500  # runs waiting per automation for events; more are recorded as skipped, with an alert
MAX_BACKLOG = 31  # instants looked at in one pass, and runs of instants kept waiting
MAX_PARALLEL = 2  # runs of events at once (the model has its own slots too)
# runs of instants (cron, date, run now) at once: a pool of their own, so an event backlog never delays one
MAX_PARALLEL_INSTANTS = 1
STALE_AFTER = timedelta(minutes=15)  # an event found later than this after it happened is a backlog
LATE_SKIP_SECONDS = 3600  # an instant found later than this after it was due is a backlog
SKIPPED_BUSY = "The previous run was still going or waiting: this one was skipped."


class SchedulerMixin:
    """The part of `Automations` that decides when a run is due and starts it."""

    @property
    def firing(self) -> bool:
        return bool(self._running) or bool(self._closing)

    # ------------------------------------------------------------------
    # Events in
    # ------------------------------------------------------------------
    def _arrival(self, event: SourceEvent) -> trees.Arrival:
        return trees.Arrival(
            event.kind, parse_iso(event.occurred_at) if event.occurred_at else self._clock(), event.data
        )

    def judge(
        self, automation: Automation, event: SourceEvent, at: datetime | None = None
    ) -> tuple[trees.Verdict, str]:
        """The tree's verdict for an event and, when it does not hold, why in one phrase. An event of Clara's own account is
        refused unless the automation takes those; one the filters accept and only the time refuses says so."""
        arrival = self._arrival(event)
        if at is not None:
            arrival = trees.Arrival(arrival.kind, at, arrival.data)
        tz = self.tz(automation)
        verdict = trees.evaluate(automation.tree, arrival, tz)
        if event.self_caused and not automation.include_self:
            return (
                verdict,
                "The event was caused by Clara's own account, and the automation does not take those (include_self).",
            )
        if verdict.ok:
            return verdict, ""
        if trees.evaluate(automation.tree, arrival, tz, ignore_time=True).ok:
            return verdict, "It is outside the time conditions: " + "; ".join(
                item.why for item in verdict.failed_times()
            )
        if event.kind not in automation.kinds:
            return (
                verdict,
                f"It is a {event.kind} event; the automation waits for {', '.join(automation.kinds) or 'instants'}.",
            )
        return verdict, "The trigger does not match."

    def ingest(
        self, events: list[SourceEvent], also: Callable[[], None] | None = None, stale_after: timedelta | None = None
    ) -> int:
        """Store the events that are new, plan the runs of the automations that want them, and call `also` (a source moving its
        place forward), all in one transaction. Returns the runs planned. An event found more than `stale_after` (default
        STALE_AFTER) after it happened is a backlog: a source that looks every so often gives the interval, so an event found at its first look
        after it happened is never one."""
        now = self._clock()
        planned, overflowed = 0, []
        with self.db.transaction():
            stored: list[StoredEvent] = []
            for event in events:
                cursor = self.db.execute(
                    "INSERT OR IGNORE INTO trigger_events (source, kind, key, actor, self_caused, title, data, occurred_at, received_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        event.source,
                        event.kind,
                        event.key,
                        event.actor,
                        int(event.self_caused),
                        event.title[:300],
                        json.dumps(event.data, ensure_ascii=False),
                        event.occurred_at,
                        iso(now),
                    ),
                )
                if cursor.rowcount:
                    stored.append(
                        StoredEvent(**{**event.__dict__, "id": int(cursor.lastrowid or 0), "received_at": iso(now)})
                    )
            for automation in self.listing():
                if not automation.enabled or not automation.kinds:
                    continue
                mine, refused = [], []
                for event in stored:
                    if event.kind not in automation.kinds or (event.self_caused and not automation.include_self):
                        continue
                    verdict, why = self.judge(automation, event)
                    if verdict.ok:
                        mine.append(event)
                    elif why.startswith("It is outside the time"):  # the time refused it: recorded, started nothing
                        refused.append((event, why))
                for event, why in refused:
                    self._insert(automation.id, event.occurred_at, [event.id], "skipped", why)
                if mine:
                    count, overflow = self._plan(automation, mine, now, stale_after)
                    planned += count
                    if overflow:
                        overflowed.append(automation)
            if also is not None:
                also()
        for automation in overflowed:
            if self.alert is not None:
                self.alert(
                    automation,
                    f"More than {MAX_QUEUED} runs of “{automation.name}” are waiting: the newest events were recorded but not run.",
                )
        if planned:
            self.wake()
        return planned

    def _insert(
        self, automation_id: int, due: str, event_ids: list[int], status: str, note: str = "", summary: str = ""
    ) -> int:
        now = now_iso()
        return self.db.insert(
            "INSERT INTO automation_runs (automation_id, due_at, event_ids, status, note, summary, queued_at, finished_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                automation_id,
                due,
                json.dumps(event_ids),
                status,
                note,
                summary,
                now,
                now if status != "queued" else None,
            ),
        )

    def _queued_count(self, automation_id: int) -> int:
        return int(
            self.db.value(
                "SELECT COUNT(*) FROM automation_runs WHERE automation_id = ? AND status = 'queued'",
                (automation_id,),
                0,
            )
        )

    def _admit(self, automation: Automation, due: str, event_ids: list[int], *, backlog: bool = False) -> str:
        """Plan one run that is due: queued, or skipped as `overlap` says. Returns what it became."""
        busy = self.busy(automation.id) or self._queued_count(automation.id) > 0
        if busy and automation.overlap == "skip" and not backlog:  # a backlog waits its turn, whatever `overlap` says
            self._insert(automation.id, due, event_ids, "skipped", SKIPPED_BUSY)
            return "skipped"
        limit = MAX_QUEUED if event_ids else MAX_BACKLOG
        if self._queued_count(automation.id) >= limit:
            self._insert(
                automation.id, due, event_ids, "skipped", f"More than {limit} runs were waiting: this one was not run."
            )
            return "overflow"
        self._insert(automation.id, due, event_ids, "queued")
        if busy and automation.overlap == "replace" and not backlog:
            self.close_waiting(automation.id)
        return "queued"

    def _plan(
        self, automation: Automation, events: list[StoredEvent], now: datetime, stale_after: timedelta | None = None
    ) -> tuple[int, bool]:
        """The runs these events make for this automation. Returns (runs queued, whether the queue was full)."""
        events = sorted(events, key=lambda event: (parse_iso(event.occurred_at), event.id))
        stale = [event for event in events if now - parse_iso(event.occurred_at) > (stale_after or STALE_AFTER)]
        fresh = [event for event in events if event not in stale]
        groups: list[list[StoredEvent]] = []
        skipped: list[tuple[list[StoredEvent], str]] = []
        if stale:
            if automation.catch_up == "all":
                groups += [[event] for event in stale]
            elif automation.catch_up == "digest":
                groups.append(stale)
            elif automation.catch_up == "latest":
                groups.append(stale[-1:])
                skipped += [
                    ([event], "Found late (after a stop): only the newest of the backlog runs.") for event in stale[:-1]
                ]
            else:
                skipped += [([event], "Found late (after a stop): this automation skips a backlog.") for event in stale]
        groups += [[event] for event in fresh]
        queued, overflow = 0, False
        for group in groups:
            result = self._admit(
                automation,
                group[-1].occurred_at,
                [event.id for event in group],
                backlog=len(group) > 1 or group[0] in stale,
            )
            queued += result == "queued"
            overflow = overflow or result == "overflow"
        for group, note in skipped:
            self._insert(automation.id, group[-1].occurred_at, [event.id for event in group], "skipped", note)
        return queued, overflow

    # ------------------------------------------------------------------
    # Instants
    # ------------------------------------------------------------------
    def _due_instants(self, automation: Automation, now: datetime) -> None:
        """The instants of its cron and date nodes that came since it last looked, planned as its trigger and `catch_up` say; the
        place it has reached moves in the same transaction."""
        tz = self.tz(automation)
        reached = automation.reached_at or now
        dues, more = trees.instants_between(automation.tree, reached, now, tz, MAX_BACKLOG)
        following = trees.next_instant(automation.tree, now, tz)
        with self.db.transaction():
            self.db.execute(
                "UPDATE automations SET reached_at = ?, next_at = ? WHERE id = ?",
                (iso(now), iso(following) if following else None, automation.id),
            )
            held = [due for due in dues if trees.evaluate(automation.tree, trees.Arrival(trees.TIME, due), tz).ok]
            old = [due for due in held if (now - due).total_seconds() > LATE_SKIP_SECONDS]
            fresh = [due for due in held if due not in old]
            if automation.catch_up == "all":
                skipped, caught_up = [], old
            elif automation.catch_up in ("latest", "digest") and not fresh:
                skipped, caught_up = old[:-1], old[-1:]
            else:
                skipped, caught_up = old, []
            for due in skipped:
                self._record(
                    automation, due, "missed", f"The server was not running at {iso(due)}: this run was skipped."
                )
            for due in caught_up:  # a backlog waits its turn, whatever `overlap` says
                self._admit(automation, iso(due), [], backlog=True)
            for due in fresh:
                if self._admit(automation, iso(due), []) == "skipped":
                    self._tell(
                        automation, self._last_run(automation.id), "skipped", SKIPPED_BUSY, 0, origin="schedules"
                    )
            if more:
                self._record(
                    automation, now, "missed", f"{more} more instants were not looked at (too many at once): skipped."
                )

    def _last_run(self, automation_id: int) -> int:
        return int(self.db.value("SELECT MAX(id) FROM automation_runs WHERE automation_id = ?", (automation_id,), 0))

    def _record(self, automation: Automation, due: datetime, status: str, note: str) -> None:
        """A run of an instant that did not take place, recorded and told (as a schedule's always was)."""
        run_id = self._insert(automation.id, iso(due), [], status, note)
        self._tell(automation, run_id, status, note, 0, origin="schedules")

    # ------------------------------------------------------------------
    # Working off the queue
    # ------------------------------------------------------------------
    def _started_since(self, automation_id: int, since: datetime) -> list[str]:
        return [
            row[0]
            for row in self.db.all(
                "SELECT started_at FROM automation_runs WHERE automation_id = ? AND started_at > ? ORDER BY started_at",
                (automation_id, iso(since)),
            )
        ]

    def _expire(self, now: datetime) -> None:
        for automation in self.listing():
            if not automation.max_age_hours:
                continue
            limit = now - timedelta(hours=automation.max_age_hours)
            for row in self.db.all(
                "SELECT * FROM automation_runs WHERE automation_id = ? AND status = 'queued' ORDER BY id",
                (automation.id,),
            ):
                events = self.events_of(row)
                newest = parse_iso(events[-1].occurred_at) if events else parse_iso(row["due_at"])
                if newest < limit:  # even its newest event is too old
                    self.db.execute(
                        "UPDATE automation_runs SET status = 'expired', note = ?, finished_at = ? WHERE id = ?",
                        (f"Older than {automation.max_age_hours} hours when its turn came.", iso(now), row["id"]),
                    )

    def fire_due(self) -> int:
        if self.stopping:
            return 0
        now = self._clock()
        self._expire(now)
        for row in self.db.all(
            "SELECT * FROM automations WHERE enabled = 1 AND next_at IS NOT NULL AND next_at <= ? ORDER BY next_at",
            (iso(now),),
        ):
            self._due_instants(_automation(row), now)
        started = self._start_queued(now)
        self._remind(now)
        return started

    def _start_queued(self, now: datetime) -> int:
        started = 0
        seen: set[int] = set()
        for row in self.db.all(
            "SELECT r.* FROM automation_runs r JOIN automations a ON a.id = r.automation_id"
            " WHERE r.status = 'queued' AND a.enabled = 1 ORDER BY r.id"
        ):
            automation_id = row["automation_id"]
            if automation_id in seen:
                continue
            seen.add(automation_id)
            if self.busy(automation_id):
                continue
            instant = row["event_ids"] == "[]"
            if not self._has_slot(instant):
                if self._has_slot(not instant):
                    continue  # this pool is full, the other may still take a later run
                break
            automation = self.get(automation_id)
            if len(self._started_since(automation_id, now - timedelta(hours=1))) >= automation.max_per_hour:
                continue
            self._start(automation, row)
            started += 1
        return started

    def next_due(self) -> datetime | None:
        soon: list[datetime] = []
        value = self.db.value("SELECT MIN(next_at) FROM automations WHERE enabled = 1 AND next_at IS NOT NULL")
        if value:
            soon.append(parse_iso(value))
        now = self._clock()
        if self._has_slot(True) or self._has_slot(
            False
        ):  # else nothing can start until a run ends, and its end wakes the loop
            seen: set[int] = set()
            for row in self.db.all(
                "SELECT r.automation_id, r.event_ids FROM automation_runs r JOIN automations a ON a.id = r.automation_id"
                " WHERE r.status = 'queued' AND a.enabled = 1 ORDER BY r.id"
            ):
                if row["automation_id"] in seen:
                    continue
                seen.add(row["automation_id"])
                if not self._has_slot(row["event_ids"] == "[]"):
                    continue
                if self.busy(row["automation_id"]):
                    continue  # its end wakes the loop
                automation = self.get(row["automation_id"])
                recent = self._started_since(automation.id, now - timedelta(hours=1))
                if len(recent) < automation.max_per_hour:
                    soon.append(now)
                else:
                    soon.append(parse_iso(recent[len(recent) - automation.max_per_hour]) + timedelta(hours=1))
        for run in self.db.all(
            "SELECT r.*, a.timezone FROM automation_runs r JOIN automations a ON a.id = r.automation_id"
            " WHERE r.status = 'waiting' AND r.reminded_at IS NULL AND r.waiting_since IS NOT NULL"
        ):
            soon.append(self._remind_instant(parse_iso(run["waiting_since"]), zone(run["timezone"] or self.home_zone)))
        return min(soon) if soon else None

    def _has_slot(self, instant: bool) -> bool:
        """Is a place free in the pool of runs started by an instant, or in the one of runs started by events?"""
        taken = sum(1 for is_instant in self._instant_runs.values() if is_instant == instant)
        return taken < (MAX_PARALLEL_INSTANTS if instant else MAX_PARALLEL)

    def busy(self, automation_id: int) -> bool:
        """A run of this automation is going, being closed, or waiting for an answer."""
        return (
            automation_id in self._running
            or automation_id in self._closing
            or self.waiting_run(automation_id) is not None
        )

    def run_now(self, automation_id: int) -> Automation:
        automation = self.get(automation_id)
        if automation.id in self._running:
            raise AutomationError("It is running already.")
        if self.waiting_run(automation.id) is not None or automation.id in self._closing:
            raise AutomationError("It is waiting for your answer: answer it, or close it first.")
        if self.stopping:
            raise AutomationError("The server is stopping.")
        now = now_iso()
        run_id = self.db.insert(
            "INSERT INTO automation_runs (automation_id, due_at, event_ids, status, queued_at) VALUES (?, ?, '[]', 'queued', ?)",
            (automation.id, now, now),
        )
        self._start(automation, self.db.one("SELECT * FROM automation_runs WHERE id = ?", (run_id,)))
        return automation

    def _start(self, automation: Automation, row) -> None:
        now = self._clock()
        late = 0 if json.loads(row["event_ids"]) else max(0, int((now - parse_iso(row["due_at"])).total_seconds()))
        self.db.execute(
            "UPDATE automation_runs SET status = 'running', started_at = ?, late_seconds = ? WHERE id = ?",
            (iso(now), late, row["id"]),
        )
        if self.late_after < late <= LATE_SKIP_SECONDS and self.late is not None:
            self.late(f"automation “{automation.name}”", late)
        task = asyncio.create_task(self._execute(automation, row["id"]))
        self._running[automation.id] = task
        self._instant_runs[automation.id] = not json.loads(row["event_ids"])
        task.add_done_callback(
            lambda _: (self._running.pop(automation.id, None), self._instant_runs.pop(automation.id, None), self.wake())
        )
