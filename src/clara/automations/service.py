"""Automations: Clara does something when a trigger holds. One kind, made of:

* a **trigger**: a tree of AND and OR over events (a mail, a push, a pull request…), instants (a cron time, a date) and
  conditions of time (a window, a cron condition) (tree.py);
* an **action**: `run` (a turn of Clara's with a prompt, its documents, and the packs and verdicts of its mode) or `notify` (a text, no model);
* **limits**: the pace (`max_per_hour`), what becomes of what was missed (`catch_up`), what happens when a run comes due while the
  last is not over (`overlap`), when a waiting run expires (`max_age_hours`), the tries when the model is busy (`attempts`), one
  conversation for each run or one shared (`per_run`), how long the conversations are kept (memory/retention.py).

The pieces, and what keeps each safe through a stop:

* An **event** (events.py) is stored once. `ingest` writes the events, the runs they plan and the place the source had reached
  (`also`) in ONE transaction: a crash before it loses nothing (the source looks again from its old place), a crash after it
  repeats nothing. An **instant** is looked at by the due loop: the instants since the automation's `reached_at` are worked out
  from its cron expressions and dates, and the new `reached_at` is written in the same transaction as the runs they plan.
* A **run** waits in `automation_runs` until its automation may start it: one run of an automation at a time, at most
  `max_per_hour` an hour, at most MAX_PARALLEL runs of events at once, and MAX_PARALLEL_INSTANTS of instants beside them. So a long outage that brought a thousand mails costs a thousand
  runs only as fast as you allowed, oldest first; `max_age_hours` lets the old ones expire instead.
* An event that the tree refuses only because of the time (it came outside the window of an AND) is recorded as `skipped`, with the
  reason, and starts nothing. An event the filters refuse is not recorded (it is not this automation's).
* **Catch-up.** An event found more than STALE_AFTER after it happened, an instant more than LATE_SKIP_SECONDS after it was due, came
  from a stop or an outage. `catch_up` says what the backlog becomes: `all` (a run each), `latest` (a run for the newest; for
  instants only when none is fresh), `digest` (one run for the whole backlog of events) or `skip` (all recorded, none run).
* A run can **ask you something and wait** (`ask`, pack `ask_person`): its status is `waiting`, your answer arrives in the run's conversation,
  and `finish_run` ends it. A waiting run is reminded once and closed from what it has when `overlap` says so.
* A run cut by a stop that had done nothing yet starts again; one that had begun is `interrupted` and is not repeated (Clara cannot
  know what it already did) unless the automation has `rerun_interrupted`.

`Automations` (here) is made of three parts: the rows (store.py), when runs are due (scheduler.py) and running them
(execution.py).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, time
from typing import TYPE_CHECKING, Any

from ..db import Database
from ..events import Events
from ..timekeeping.dueloop import DueLoop
from ..timeutil import iso, utcnow
from . import tree as trees
from .events import EventKind, SourceEvent, StoredEvent
from .execution import MAX_SUMMARY, REMIND_AFTER, RETRY_WAITS, ExecutionMixin, Stopping, summary_of
from .message import fill
from .scheduler import (
    LATE_SKIP_SECONDS,
    MAX_BACKLOG,
    MAX_PARALLEL,
    MAX_PARALLEL_INSTANTS,
    MAX_QUEUED,
    SKIPPED_BUSY,
    STALE_AFTER,
    SchedulerMixin,
)
from .store import (
    ACTIONS,
    CATCH_UPS,
    DEFAULTS,
    EVENTS_KEPT_DAYS,
    MAX_ATTEMPTS,
    MAX_AUTOMATIONS,
    MAX_DOCUMENTS_CHARS,
    MAX_NAME,
    MAX_PROMPT,
    MAX_TEMPLATE,
    OVERLAPS,
    Automation,
    AutomationError,
    StoreMixin,
    defaults_for,
)

__all__ = [
    "ACTIONS",
    "CATCH_UPS",
    "DEFAULTS",
    "EVENTS_KEPT_DAYS",
    "LATE_SKIP_SECONDS",
    "MAX_ATTEMPTS",
    "MAX_AUTOMATIONS",
    "MAX_BACKLOG",
    "MAX_DOCUMENTS_CHARS",
    "MAX_NAME",
    "MAX_PARALLEL",
    "MAX_PARALLEL_INSTANTS",
    "MAX_PROMPT",
    "MAX_QUEUED",
    "MAX_SUMMARY",
    "MAX_TEMPLATE",
    "OVERLAPS",
    "REMIND_AFTER",
    "RETRY_WAITS",
    "SKIPPED_BUSY",
    "STALE_AFTER",
    "Automation",
    "AutomationError",
    "Automations",
    "Closer",
    "Runner",
    "StoredEvent",
    "SourceEvent",
    "Stopping",
    "Waiting",
    "defaults_for",
    "summary_of",
]

if TYPE_CHECKING:
    from ..gate.modes import Modes


Runner = Callable[
    [Automation, int, datetime, list[StoredEvent]], Awaitable[str]
]  # (automation, run id, due, events) -> answer
Closer = Callable[
    [Automation, Any], Awaitable[None]
]  # (the automation, the waiting run's row): a turn that finishes it
Waiting = Callable[[str], int]  # requests waiting in a conversation


class Automations(StoreMixin, SchedulerMixin, ExecutionMixin, DueLoop):
    name = "automations"

    def __init__(
        self,
        db: Database,
        events: Events,
        home_zone: str,
        clock: Callable[[], datetime] = utcnow,
        projects: Any = None,
    ):
        super().__init__(clock)
        self.db = db
        self.events = events
        self.home_zone = home_zone
        self.projects = projects
        self.modes: Modes | None = None  # set when the services are wired (app.py)
        # the kinds of the event sources that exist (automations/sources.py keeps it)
        self.custom: dict[str, EventKind] = {}
        self.runner: Runner | None = None
        self.closer: Closer | None = None
        self.waiting: Waiting = lambda conversation_id: 0
        self.withdraw_asks: Callable[[str], None] = lambda conversation_id: None  # its unanswered `ask` cards
        self.late: Callable[[str, float], None] | None = None
        self.late_after = 300.0
        self.alert: Callable[[Automation, str], None] | None = None
        self.remind_at = time(9, 0)
        self._running: dict[int, asyncio.Task] = {}
        self._instant_runs: dict[int, bool] = {}  # running automation -> started by an instant (its own pool of places)
        self._closing: dict[int, asyncio.Task] = {}

    # ------------------------------------------------------------------
    # Trying one out
    # ------------------------------------------------------------------
    def test(self, automation: Automation, event: StoredEvent | SourceEvent | None, at: datetime | None = None) -> dict:
        """What would happen for this event (or, with none, at this moment), without doing it: whether the trigger holds, branch
        by branch and why, what the run would be told, its mode and the packs it gives, whether it would be tainted."""
        from .message import message_of

        tz = self.tz(automation)
        if event is None:
            moment = at or self._clock()
            verdict = trees.evaluate(automation.tree, trees.Arrival(trees.TIME, moment), tz)
            reason = "" if verdict.ok else "The trigger does not hold at this moment."
            shown, events = None, []
        else:
            verdict, reason = self.judge(automation, event, at)
            shown = event if isinstance(event, StoredEvent) else StoredEvent(**{**event.__dict__, "id": 0})
            events = [shown]
            moment = at or self._arrival(event).at
        wanted = verdict.ok and not (event is not None and event.self_caused and not automation.include_self)
        if automation.action == "notify":
            message = self._notify_text(automation, shown)
        else:
            message = message_of(automation, events)
        return {
            "matches": wanted,
            "why_not": "" if wanted else reason,
            "at": iso(moment),
            "tree": verdict.describe(),
            "action": automation.action,
            "message": message,
            "mode": self.mode_name(automation),
            "packs": list(self.mode_packs(automation)),
            "tainted": self.is_tainted(events) and automation.action == "run",
        }

    def _notify_text(self, automation: Automation, event: StoredEvent | None) -> str:
        if event is None:
            return automation.prompt or automation.name
        return fill(automation.prompt or self.template(event.kind), {"title": event.title, **event.data})
