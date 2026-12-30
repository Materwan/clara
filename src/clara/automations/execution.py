"""Running a run, telling how it ended, and waiting for the person's answer."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta

from ..events import delivery
from ..events.store import ASK_TARGETS
from ..textutil import cut
from ..timeutil import iso, now_iso, parse_iso, resolve_local, zone
from .events import StoredEvent
from .message import fill
from .store import Automation, AutomationError

# the name the log lines had before the split into several files
log = logging.getLogger("clara.automations.service")

RETRY_WAITS = (60, 300)  # seconds before the 2nd and the 3rd attempt
MAX_SUMMARY = 700
REMIND_AFTER = timedelta(hours=3)


class Stopping(Exception):
    """The server is stopping: the run did not take place and will at the next start."""


def summary_of(reply: str) -> str:
    text = " ".join((reply.strip().split("\n\n", 1)[0]).split())
    if not text:
        return "Clara finished, without writing anything."
    return cut(text, MAX_SUMMARY)


class ExecutionMixin:
    """The part of `Automations` that runs what has started and follows it to its end."""

    async def pause_before_retry(self, attempt: int) -> None:
        """Wait before the attempt after `attempt`. A server that stops meanwhile ends the run: it runs again at the next start."""
        if self.stopping:
            raise Stopping()
        await asyncio.sleep(RETRY_WAITS[attempt - 1])
        if self.stopping:
            raise Stopping()

    def did_something(self, conversation_id: str | None) -> bool:
        """Has the run's conversation anything Clara wrote or did? (Only the question: a run that stopped before that is
        started afresh.)"""
        if not conversation_id:
            return False
        return (
            self.db.one(
                "SELECT 1 FROM messages WHERE conversation_id = ? AND role != 'user' LIMIT 1", (conversation_id,)
            )
            is not None
        )

    async def _execute(self, automation: Automation, run_id: int) -> None:
        row = self.db.one("SELECT * FROM automation_runs WHERE id = ?", (run_id,))
        events = self.events_of(row) if row else []
        origin = self.origin(row) if row else "schedules"
        status, summary, reply = "ok", "", ""
        try:
            if row is None or (json.loads(row["event_ids"]) and not events):
                raise AutomationError("The events of this run are gone.")
            if automation.action == "notify":
                summary = self._notify(automation, events)
            else:
                if self.runner is None:
                    raise AutomationError("Clara cannot run it now.")
                reply = await self.runner(automation, run_id, parse_iso(row["due_at"]), events)
                summary = summary_of(reply)
        except Stopping:
            self._cut(automation, run_id)
            return
        except Exception as error:
            log.warning("automation %s: the run failed (%s: %s)", automation.id, type(error).__name__, error)
            status, summary = "failed", f"Clara could not run it: {error or type(error).__name__}"
        current = self.db.one("SELECT status, conversation_id FROM automation_runs WHERE id = ?", (run_id,))
        if current is None or current["status"] in ("waiting", "ok", "closed"):
            self.wake()  # it asked and waits, or finish_run ended it: nothing more to record
            return
        automation = self.find(automation.id) or automation
        waiting = self.waiting(current["conversation_id"]) if current["conversation_id"] else 0
        with self.db.transaction():  # a run that was not told stays `running`, and `recover` puts it right
            self.db.execute(
                "UPDATE automation_runs SET status = ?, finished_at = ?, summary = ?, waiting = ? WHERE id = ?",
                (status, now_iso(), summary, waiting, run_id),
            )
            self._tell(automation, run_id, status, summary, waiting, reply, current["conversation_id"], origin=origin)
        self.wake()

    def _cut(self, automation: Automation, run_id: int) -> None:
        """A run the stop cut: started afresh if it had done nothing, else interrupted (or started afresh if you said so)."""
        row = self.db.one("SELECT conversation_id FROM automation_runs WHERE id = ?", (run_id,))
        began = self.did_something(row["conversation_id"] if row else None)
        if not began or automation.rerun_interrupted:
            self.db.execute(
                "UPDATE automation_runs SET status = 'queued', started_at = NULL, conversation_id = NULL WHERE id = ?",
                (run_id,),
            )
        else:
            self.db.execute(
                "UPDATE automation_runs SET status = 'interrupted', finished_at = ?, note = ? WHERE id = ?",
                (
                    now_iso(),
                    "The server stopped while it ran; it may have done part of its work, so it is not run again.",
                    run_id,
                ),
            )

    def recover(self) -> int:
        """At start: runs left `running` by a crash are put right as a stop would have."""
        rows = self.db.all("SELECT id, automation_id FROM automation_runs WHERE status = 'running'")
        for row in rows:
            automation = self.find(row["automation_id"])
            if automation is not None:
                self._cut(automation, row["id"])
        return len(rows)

    def _notify(self, automation: Automation, events: list[StoredEvent]) -> str:
        if not events:
            title, text = automation.name, automation.prompt or automation.name
        elif len(events) == 1:
            template = automation.prompt or self.template(events[0].kind)
            title, text = automation.name, fill(template, {"title": events[0].title, **events[0].data})
        else:
            template = automation.prompt or self.template(events[0].kind)
            title = f"{automation.name}: {len(events)} events"
            text = "\n".join(fill(template, {"title": event.title, **event.data}) for event in events[:10])
            text += f"\n…and {len(events) - 10} more." if len(events) > 10 else ""
        self.events.publish(
            "notification", title, text, source="triggers", targets=("web",) if automation.local_only else None
        )
        return summary_of(text)

    def _tell(
        self,
        automation: Automation,
        run_id: int,
        status: str,
        summary: str,
        waiting: int,
        reply: str = "",
        conversation: str | None = None,
        *,
        origin: str,
    ) -> None:
        """How a run ended: the short notification to every client, and when it lives in a forum thread the whole answer too."""
        if automation.action == "notify" or (status == "ok" and not automation.announce):
            return
        conversation = conversation or automation.conversation_id
        note = f"\n{waiting} request{'s' if waiting > 1 else ''} wait for your permission." if waiting else ""
        if status == "ok" and automation.in_history:
            delivery.say(
                self.events,
                f"Automation: {automation.name}",
                (reply.strip() or summary) + (f"\n{note}" if note else ""),
                conversation=conversation,
                source=origin,
                payload={"automation": automation.id, "run": run_id, "forum": True},
            )
        self.events.publish(
            "schedule",
            f"Automation: {automation.name}",
            summary + note,
            payload={"automation": automation.id, "run": run_id, "status": status, "waiting": waiting},
            source=origin,
            conversation_id=conversation,
            targets=("web",) if automation.local_only else None,
        )

    async def wait_running(self) -> None:
        await asyncio.gather(*self._running.values(), *self._closing.values(), return_exceptions=True)

    # ------------------------------------------------------------------
    # Waiting for an answer
    # ------------------------------------------------------------------
    def waiting_run(self, automation_id: int):
        return self.db.one(
            "SELECT * FROM automation_runs WHERE automation_id = ? AND status = 'waiting' ORDER BY id DESC LIMIT 1",
            (automation_id,),
        )

    def mark_waiting(self, run_id: int, question: str) -> None:
        """The run asked the person something: it waits (its turn goes on to its end, then the run stays `waiting`)."""
        self.db.execute(
            "UPDATE automation_runs SET status = 'waiting', waiting_since = COALESCE(waiting_since, ?), summary = ?"
            " WHERE id = ? AND status IN ('running', 'waiting')",
            (iso(self._clock()), summary_of(question), run_id),
        )

    def finish_run(self, run_id: int, summary: str, closed: bool = False) -> None:
        """The run is over (its tool `finish_run`, or the closing turn). One that waited ends with an `ask` event, which
        also takes the Discord thread away; the others end like any run, with a `schedule` event."""
        row = self.db.one("SELECT * FROM automation_runs WHERE id = ?", (run_id,))
        if row is None or row["status"] not in ("running", "waiting"):
            return
        status = "closed" if closed else "ok"
        text = summary_of(summary) if summary.strip() else "Finished."
        with self.db.transaction():
            self.db.execute(
                "UPDATE automation_runs SET status = ?, finished_at = ?, summary = ? WHERE id = ?",
                (status, now_iso(), text, run_id),
            )
            automation = self.find(row["automation_id"])
            if automation is not None:
                if row["waiting_since"]:
                    self.events.publish(
                        "ask",
                        automation.name,
                        text,
                        payload={
                            "conversation": row["conversation_id"],
                            "stage": "closed" if closed else "finished",
                            "run": run_id,
                            **({"forum": True} if automation.in_history else {}),
                        },
                        targets=("web",) if automation.local_only else ASK_TARGETS,
                        source=self.origin(row),
                        conversation_id=row["conversation_id"],
                    )
                else:
                    self._tell(
                        automation,
                        run_id,
                        status,
                        text,
                        0,
                        conversation=row["conversation_id"],
                        origin=self.origin(row),
                    )
        self.wake()

    def close_waiting(self, automation_id: int) -> bool:
        """Close the waiting run of an automation from what it has (a turn of Clara's), in the background. False when there
        is none, or it is being closed."""
        run = self.waiting_run(automation_id)
        automation = self.find(automation_id)
        if run is None or automation is None or automation_id in self._closing or self.closer is None:
            return False
        task = asyncio.create_task(self._close(automation, run))
        self._closing[automation_id] = task
        task.add_done_callback(lambda _: (self._closing.pop(automation_id, None), self.wake()))
        return True

    async def _close(self, automation: Automation, run) -> None:
        try:
            assert self.closer is not None
            self.withdraw_asks(run["conversation_id"])  # finished from what it has: a late yes must not run anything
            await self.closer(automation, run)
        except Stopping:
            return
        except Exception as error:
            log.warning(
                "automation %s: closing run %s failed (%s: %s)", automation.id, run["id"], type(error).__name__, error
            )
        current = self.db.one("SELECT * FROM automation_runs WHERE id = ?", (run["id"],))
        if current is not None and current["status"] == "waiting":  # Clara did not finish it: it is closed all the same
            self.finish_run(run["id"], "Closed without an answer.", closed=True)
        self.wake()

    def _remind_instant(self, since: datetime, tz) -> datetime:
        """The next CLARA_WAITING_REMIND_AT after three hours of waiting."""
        after = (since + REMIND_AFTER).astimezone(tz)
        candidate = datetime.combine(after.date(), self.remind_at)
        if resolve_local(candidate, tz) <= since + REMIND_AFTER:
            candidate += timedelta(days=1)
        return resolve_local(candidate, tz)

    def _remind(self, now: datetime) -> None:
        for run in self.db.all(
            "SELECT r.*, a.timezone, a.name, a.local_only, a.in_history FROM automation_runs r"
            " JOIN automations a ON a.id = r.automation_id"
            " WHERE r.status = 'waiting' AND r.reminded_at IS NULL AND r.waiting_since IS NOT NULL"
        ):
            if self._remind_instant(parse_iso(run["waiting_since"]), zone(run["timezone"] or self.home_zone)) > now:
                continue
            with self.db.transaction():
                self.db.execute("UPDATE automation_runs SET reminded_at = ? WHERE id = ?", (iso(now), run["id"]))
                self.events.publish(
                    "ask",
                    run["name"],
                    "Still waiting for your answer: answer in the conversation to finish.",
                    payload={
                        "conversation": run["conversation_id"],
                        "stage": "reminder",
                        "run": run["id"],
                        **({"forum": True} if run["in_history"] else {}),
                    },
                    targets=("web",) if run["local_only"] else ASK_TARGETS,
                    source=self.origin(run),
                    conversation_id=run["conversation_id"],
                )
