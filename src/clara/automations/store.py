"""The automations' rows: what one is, checking and writing it (CRUD), describing and reading them back."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..memory.retention import KEEP_FIELDS, Own, RetentionError, check_own, merged_own
from ..timekeeping.clock import MomentError, local_text, zone_of
from ..timeutil import iso, now_iso, parse_iso, zone
from . import tree as trees
from .events import KINDS, EventKind, StoredEvent

MAX_AUTOMATIONS = 150
MAX_NAME = 100
MAX_PROMPT = 20_000
MAX_TEMPLATE = 500
MAX_DOCUMENTS_CHARS = 150_000
EVENTS_KEPT_DAYS = 30
MAX_ATTEMPTS = 3
CATCH_UPS = ("all", "latest", "digest", "skip")
OVERLAPS = ("skip", "replace", "queue")
ACTIONS = ("run", "notify")


class AutomationError(ValueError):
    pass


@dataclass(frozen=True)
class Automation:
    id: int
    name: str
    enabled: bool
    tree: dict
    timezone: str  # '' follows the server's (CLARA_TIMEZONE)
    action: str
    prompt: str
    documents: tuple[dict, ...]
    conversation_id: str | None  # the one shared by its runs (not per_run)
    project_id: int | None
    model: str
    local_only: bool
    per_run: bool
    catch_up: str
    overlap: str
    max_per_hour: int
    max_age_hours: int
    include_self: bool
    rerun_interrupted: bool
    attempts: int
    announce: bool
    in_history: (
        bool  # its runs live in a Discord forum thread, and its conversations are listed in the web site's history
    )
    mode: str | None  # its mode (gate/modes.py); None: its project's, else the default mode
    keep_days: int | None  # its own limits on the conversations of its runs (memory/retention.py); None: follow
    keep_hours: int | None  # the global setting (days and hours are both set, or both None)
    keep_last: int | None
    reached_at: datetime | None
    next_at: datetime | None
    created_at: str
    updated_at: str

    @property
    def kinds(self) -> tuple[str, ...]:
        """The kinds of event from a source that its trigger waits for."""
        return tuple(trees.kinds_of(self.tree))


def _automation(row) -> Automation:
    return Automation(
        row["id"],
        row["name"],
        bool(row["enabled"]),
        json.loads(row["tree"]),
        row["timezone"],
        row["action"],
        row["prompt"],
        tuple(json.loads(row["documents"])),
        row["conversation_id"],
        row["project_id"],
        row["model"],
        bool(row["local_only"]),
        bool(row["per_run"]),
        row["catch_up"],
        row["overlap"],
        row["max_per_hour"],
        row["max_age_hours"],
        bool(row["include_self"]),
        bool(row["rerun_interrupted"]),
        row["attempts"],
        bool(row["announce"]),
        bool(row["in_history"]),
        row["mode"],
        row["keep_days"],
        row["keep_hours"],
        row["keep_last"],
        parse_iso(row["reached_at"]) if row["reached_at"] else None,
        parse_iso(row["next_at"]) if row["next_at"] else None,
        row["created_at"],
        row["updated_at"],
    )


def _stored(row) -> StoredEvent:
    return StoredEvent(
        source=row["source"],
        kind=row["kind"],
        key=row["key"],
        occurred_at=row["occurred_at"],
        actor=row["actor"],
        self_caused=bool(row["self_caused"]),
        title=row["title"],
        data=json.loads(row["data"]),
        id=row["id"],
        received_at=row["received_at"],
    )


DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "timezone": None,
    "action": "run",
    "prompt": "",
    "documents": None,
    "model": "",
    "local_only": False,
    "per_run": None,  # None: by its trigger (see `_defaults_for`)
    "catch_up": None,
    "overlap": None,
    "max_per_hour": 20,
    "max_age_hours": 0,
    "include_self": False,
    "rerun_interrupted": None,
    "attempts": MAX_ATTEMPTS,
    "announce": True,
    "in_history": False,
    "keep_days": None,
    "keep_hours": None,
    "keep_last": None,
}


def defaults_for(root: dict) -> dict[str, Any]:
    """What an automation does when it is not told, by its trigger. One that waits for events of a source is what a hook was (a
    conversation for each run, every run queued behind the last, every event caught up, a run a stop cut not repeated); one that
    only has instants is what a schedule was (one shared conversation, a run skipped while the last goes on, nothing caught up
    but what is asked for, a run a stop cut run again)."""
    outside = bool(trees.kinds_of(root))
    return {
        "per_run": outside,
        "catch_up": "all" if outside else "skip",
        "overlap": "queue" if outside else "skip",
        "rerun_interrupted": not outside,
    }


class StoreMixin:
    """The part of `Automations` that reads and writes the rows."""

    # ------------------------------------------------------------------
    # Reading

    def local_now(self, zone_name: str) -> datetime:
        """The clock's moment in a zone (the services' own, so tests and the loop agree)."""
        return self._clock().astimezone(zone(zone_name))

    def zone_name(self, automation: Automation) -> str:
        return automation.timezone or self.home_zone

    def tz(self, automation: Automation):
        return zone(self.zone_name(automation))

    def kind(self, name: str) -> EventKind | None:
        """A kind of event that exists: the built-in ones, and the sources of events you made (one that was revoked is none)."""
        return KINDS.get(name) or self.custom.get(name)

    def is_tainted(self, events: list[StoredEvent]) -> bool:
        """A run is tainted for what started it: an event whose kind carries what a stranger wrote (a source you trust does not;
        a kind nobody knows any more, a source that was revoked, is taken as untrusted). An instant is not."""
        return any((kind := self.kind(event.kind)) is None or kind.tainted for event in events)

    def template(self, name: str) -> str:
        kind = self.kind(name)
        return kind.template if kind else "{title}"

    def wants(self, kind: str) -> bool:
        """Is any enabled automation waiting for this kind of event? (A source need not look if none is.)"""
        return (
            self.db.one("SELECT 1 FROM automations WHERE enabled = 1 AND kinds LIKE ? ESCAPE '\\'", (_like(kind),))
            is not None
        )

    def waiting_since(self, kind: str) -> str | None:
        """Since when an automation waits for this kind of event: the earliest of the enabled ones, as last made or changed
        (turning one on is a change). None if none does."""
        row = self.db.one(
            "SELECT MIN(updated_at) AS at FROM automations WHERE enabled = 1 AND kinds LIKE ? ESCAPE '\\'",
            (_like(kind),),
        )
        return row["at"]

    def find(self, automation_id: int) -> Automation | None:
        row = self.db.one("SELECT * FROM automations WHERE id = ?", (automation_id,))
        return _automation(row) if row else None

    def get(self, automation_id: int) -> Automation:
        found = self.find(automation_id)
        if found is None:
            raise AutomationError(f"No automation {automation_id}.")
        return found

    def by_name(self, name: str) -> Automation | None:
        row = self.db.one("SELECT * FROM automations WHERE name = ?", (name,))
        return _automation(row) if row else None

    def listing(self) -> list[Automation]:
        return [_automation(row) for row in self.db.all("SELECT * FROM automations ORDER BY id")]

    # ------------------------------------------------------------------
    # Writing
    # ------------------------------------------------------------------
    @staticmethod
    def _name(name: Any) -> str:
        name = " ".join(str(name or "").split())
        if not name or len(name) > MAX_NAME:
            raise AutomationError(f"An automation needs a name of 1 to {MAX_NAME} characters.")
        return name

    @staticmethod
    def _documents(given: list[dict] | None, kept: tuple[dict, ...] = ()) -> list[dict]:
        old = {doc["name"]: doc for doc in kept}
        found = []
        for item in given or []:
            name = str(item.get("name") or "").strip()[:200]
            if not name:
                raise AutomationError("A document needs a name.")
            text = item.get("text")
            if text is None:
                if name not in old:
                    raise AutomationError(f"The document {name} has no text.")
                text = old[name]["text"]
            found.append({"name": name, "text": str(text)})
        if sum(len(doc["text"]) for doc in found) > MAX_DOCUMENTS_CHARS:
            raise AutomationError(f"The documents are too long: at most {MAX_DOCUMENTS_CHARS:,} characters in all.")
        return found

    def _project(self, project: Any) -> int | None:
        if project in (None, "none", 0):
            return None
        if not isinstance(project, int) or isinstance(project, bool) or self.projects.get(project) is None:
            raise AutomationError(f"No project {project}.")
        return project

    def _zone(self, timezone: Any) -> tuple[str, Any]:
        try:
            return zone_of(timezone or None, self.home_zone)
        except MomentError as error:
            raise AutomationError(str(error)) from None

    def _tree(self, raw: Any, tz, old: dict | None = None) -> dict:
        """The trigger checked and put in its stored form. A date already past is refused unless the old trigger had it."""
        try:
            root = trees.normalize(raw, self.kind, tz)
        except trees.TreeError as error:
            raise AutomationError(str(error)) from None
        kept = {node["at"] for node in trees.instants_of(old) if node["type"] == "once"} if old else set()
        for node in trees.instants_of(root):
            if node["type"] == "once" and node["at"] not in kept and trees.once_moment(node, tz) <= self._clock():
                raise AutomationError(f"That moment is already past: {node['at'].replace('T', ' ')}.")
        return root

    def _normal(self, name: Any, root: dict, zone_name: str, values: dict) -> dict:
        """Every field checked and put in the form it is stored in."""
        action = values["action"]
        if action not in ACTIONS:
            raise AutomationError(f"action must be one of {', '.join(ACTIONS)}.")
        prompt = str(values["prompt"] or "").strip()
        docs = values["documents"] or []
        if action == "run" and not prompt and not docs:
            raise AutomationError("An automation that runs Clara needs a prompt: what to do when it starts.")
        if len(prompt) > (MAX_PROMPT if action == "run" else MAX_TEMPLATE):
            raise AutomationError(f"The {'prompt' if action == 'run' else 'text'} is too long.")
        if action == "notify" and docs:
            raise AutomationError("A notification uses no documents.")
        if action == "notify" and values["in_history"]:
            raise AutomationError("A notification has no conversation: it cannot be shown in the history.")
        if values["catch_up"] not in CATCH_UPS:
            raise AutomationError(f"catch_up must be one of {', '.join(CATCH_UPS)}.")
        if values["catch_up"] == "digest" and not trees.kinds_of(root):
            raise AutomationError(
                "catch_up digest takes the events found late together: it needs an event in the trigger."
            )
        if values["overlap"] not in OVERLAPS:
            raise AutomationError(f"overlap must be one of: {', '.join(OVERLAPS)}.")
        for field, low, high in (("max_per_hour", 1, 600), ("max_age_hours", 0, 8760), ("attempts", 1, MAX_ATTEMPTS)):
            if (
                not isinstance(values[field], int)
                or isinstance(values[field], bool)
                or not low <= values[field] <= high
            ):
                raise AutomationError(f"{field} must be a whole number from {low} to {high}.")
        model = str(values["model"] or "").strip()
        if len(model) > 200 or (model and ":" not in model):
            raise AutomationError("A model is written provider:model.")
        try:
            keep = check_own(values["keep_days"], values["keep_hours"], values["keep_last"])
        except RetentionError as error:
            raise AutomationError(str(error)) from None
        return {
            "name": self._name(name),
            "tree": json.dumps(root),
            "kinds": "," + ",".join(trees.kinds_of(root)) + ",",
            "timezone": zone_name,
            "action": action,
            "prompt": prompt,
            "documents": json.dumps(docs, ensure_ascii=False),
            "model": model,
            "catch_up": values["catch_up"],
            "overlap": values["overlap"],
            "max_per_hour": values["max_per_hour"],
            "max_age_hours": values["max_age_hours"],
            "attempts": values["attempts"],
            "keep_days": keep.days,
            "keep_hours": keep.hours,
            "keep_last": keep.last,
            **{
                field: int(bool(values[field]))
                for field in (
                    "enabled",
                    "local_only",
                    "per_run",
                    "include_self",
                    "rerun_interrupted",
                    "announce",
                    "in_history",
                )
            },
        }

    def _instants(self, root: dict, tz, reached: datetime, enabled: bool) -> str | None:
        found = trees.next_instant(root, reached, tz) if enabled else None
        return iso(found) if found else None

    def _fresh(self, name: Any, when: Any, project: Any, fields: dict) -> dict:
        """The row `create` would insert, or AutomationError."""
        unknown = set(fields) - set(DEFAULTS)
        if unknown:
            raise AutomationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        if int(self.db.value("SELECT COUNT(*) FROM automations", (), 0)) >= MAX_AUTOMATIONS:
            raise AutomationError(f"At most {MAX_AUTOMATIONS} automations: delete some first.")
        zone_name, tz = self._zone(fields.get("timezone"))
        root = self._tree(when, tz)
        given = {key: value for key, value in fields.items() if value is not None}
        if "documents" in given:
            given["documents"] = self._documents(given["documents"])
        values = self._normal(name, root, zone_name, {**DEFAULTS, **defaults_for(root), **given})
        if self.by_name(values["name"]) is not None:
            raise AutomationError(f"An automation named {values['name']!r} exists already.")
        values["project_id"] = self._project(project)
        now = self._clock()
        values["reached_at"] = iso(now)
        values["next_at"] = self._instants(root, tz, now, bool(values["enabled"]))
        return values

    def check_new(self, name: Any, when: Any, *, project: Any = "none", **fields: Any) -> dict:
        """Raise AutomationError when `create` would refuse these; nothing is made. Returns the trigger as it would be stored."""
        return json.loads(self._fresh(name, when, project, fields)["tree"])

    def tree_of(self, when: Any, timezone: Any = None, old: dict | None = None) -> dict:
        """A trigger as it would be stored, or AutomationError (what the card for a new or changed automation is made from)."""
        return self._tree(when, self._zone(timezone or None)[1], old)

    def create(self, name: Any, when: Any, *, project: Any = "none", **fields: Any) -> Automation:
        values = self._fresh(name, when, project, fields)
        now = now_iso()
        columns = list(values)
        automation_id = self.db.insert(
            f"INSERT INTO automations ({', '.join(columns)}, created_at, updated_at)"
            f" VALUES ({', '.join('?' * len(columns))}, ?, ?)",
            (*values.values(), now, now),
        )
        self.wake()
        return self.get(automation_id)

    def update(self, automation_id: int, **fields: Any) -> Automation:
        current = self.get(automation_id)
        project = fields.pop("project", "keep")
        when = fields.pop("when", None)
        name = fields.pop("name", None)
        unknown = set(fields) - set(DEFAULTS)
        if unknown:
            raise AutomationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        stored_zone = fields.get("timezone") or current.timezone  # '' follows the server's zone, as it did
        tz = self._zone(stored_zone)[1]
        root = self._tree(when, tz, current.tree) if when is not None else current.tree
        merged: dict[str, Any] = {
            "enabled": current.enabled,
            "action": current.action,
            "prompt": current.prompt,
            "documents": list(current.documents),
            "model": current.model,
            "local_only": current.local_only,
            "per_run": current.per_run,
            "catch_up": current.catch_up,
            "overlap": current.overlap,
            "max_per_hour": current.max_per_hour,
            "max_age_hours": current.max_age_hours,
            "include_self": current.include_self,
            "rerun_interrupted": current.rerun_interrupted,
            "attempts": current.attempts,
            "announce": current.announce,
            "in_history": current.in_history,
            "keep_days": current.keep_days,
            "keep_hours": current.keep_hours,
            "keep_last": current.keep_last,
        }
        merged.update({key: value for key, value in fields.items() if value is not None and key != "timezone"})
        if "documents" in fields and fields["documents"] is not None:
            merged["documents"] = self._documents(fields["documents"], current.documents)
        if any(key in fields for key in KEEP_FIELDS):  # null: follow the global limits again
            kept = merged_own(Own(current.keep_days, current.keep_hours, current.keep_last), fields)
            merged.update(keep_days=kept.days, keep_hours=kept.hours, keep_last=kept.last)
        values = self._normal(name if name is not None else current.name, root, stored_zone, merged)
        other = self.by_name(values["name"])
        if (
            values["name"] != current.name and other is not None
        ):  # two schedules may have shared a name before they were converted
            raise AutomationError(f"An automation named {values['name']!r} exists already.")
        values["project_id"] = current.project_id if project == "keep" else self._project(project)
        now = self._clock()
        if root != current.tree or stored_zone != current.timezone or (values["enabled"] and not current.enabled):
            values["reached_at"] = iso(now)  # what is looked at starts from now: a change never replays the past
        reached = parse_iso(values["reached_at"]) if "reached_at" in values else (current.reached_at or now)
        values["next_at"] = self._instants(root, tz, reached, bool(values["enabled"]))
        assignments = ", ".join(f"{column} = ?" for column in values)
        with self.db.transaction():
            self.db.execute(
                f"UPDATE automations SET {assignments}, updated_at = ? WHERE id = ?",
                (*values.values(), now_iso(), automation_id),
            )
            if (
                current.enabled and not values["enabled"]
            ):  # turned off: what waited does not wait for its turn to come back
                self._skip_queued(automation_id, "The automation was turned off.")
        self.wake()
        return self.get(automation_id)

    def delete(self, automation_id: int) -> bool:
        task = self._running.get(automation_id)
        if task is not None:
            task.cancel()
        deleted = self.db.execute("DELETE FROM automations WHERE id = ?", (automation_id,)).rowcount > 0
        if deleted:
            self.wake()
        return deleted

    def _skip_queued(self, automation_id: int, note: str) -> None:
        self.db.execute(
            "UPDATE automation_runs SET status = 'skipped', note = ?, finished_at = ?"
            " WHERE automation_id = ? AND status = 'queued'",
            (note, now_iso(), automation_id),
        )

    # ------------------------------------------------------------------
    # Describing
    # ------------------------------------------------------------------
    def mode_name(self, automation: Automation) -> str:
        """The mode its runs have: its own, else its project's, else the default mode."""
        return self.modes.of_automation(automation.mode, automation.project_id) if self.modes else "default"

    def mode_packs(self, automation: Automation) -> tuple[str, ...]:
        """The packs of its mode: the ones its runs get, and the only ones."""
        found = self.modes.get(self.mode_name(automation)) if self.modes else None
        return found.packs if found else ()

    def asks(self, automation: Automation) -> bool:
        """Whether a run may ask you a question (its mode lists the pack `ask_person`)."""
        return "ask_person" in self.mode_packs(automation)

    def missing_packs(self, automation: Automation) -> list[str]:
        """The packs that hold the read tools of the events it waits for and that its mode does not list (`web` too: a run has it only
        when its mode lists it). A run started by a mail reads mails with the Mail pack."""
        from ..packs.registry import PACKS

        if automation.action != "run":
            return []
        wanted = {tool for name in automation.kinds if (kind := self.kind(name)) for tool in kind.read_tools}
        have = self.mode_packs(automation)
        return [pack.id for pack in PACKS if pack.tools & wanted and pack.id not in have]

    def words(self, automation: Automation) -> str:
        return trees.words(automation.tree, self.kind)

    def describe(self, automation: Automation) -> dict:
        last = self.db.one(
            "SELECT * FROM automation_runs WHERE automation_id = ? AND status NOT IN ('queued', 'skipped', 'missed', 'expired')"
            " ORDER BY id DESC LIMIT 1",
            (automation.id,),
        )
        waiting = self.waiting_run(automation.id)
        tz = self.tz(automation)

        def count(where: str) -> int:
            return int(
                self.db.value(
                    f"SELECT COUNT(*) FROM automation_runs WHERE automation_id = ? AND {where}", (automation.id,), 0
                )
            )

        return {
            "id": automation.id,
            "name": automation.name,
            "enabled": automation.enabled,
            "when": automation.tree,
            "when_words": self.words(automation),
            "kinds": list(automation.kinds),
            # the sources it waits for that were revoked
            "missing_kinds": [kind for kind in automation.kinds if self.kind(kind) is None],
            "timezone": self.zone_name(automation),
            "action": automation.action,
            "prompt": automation.prompt,
            "documents": [{"name": d["name"], "chars": len(d["text"])} for d in automation.documents],
            "conversation": automation.conversation_id,
            "project": automation.project_id,
            "model": automation.model,
            "local_only": automation.local_only,
            "per_run": automation.per_run,
            "catch_up": automation.catch_up,
            "overlap": automation.overlap,
            "max_per_hour": automation.max_per_hour,
            "max_age_hours": automation.max_age_hours,
            "include_self": automation.include_self,
            "rerun_interrupted": automation.rerun_interrupted,
            "attempts": automation.attempts,
            "announce": automation.announce,
            "in_history": automation.in_history,
            "mode": automation.mode,
            "mode_packs": list(self.mode_packs(automation)),
            "missing_packs": self.missing_packs(automation),
            "keep_days": automation.keep_days,
            "keep_hours": automation.keep_hours,
            "keep_last": automation.keep_last,
            "next_at": iso(automation.next_at) if automation.next_at else None,
            "next_local": local_text(automation.next_at, tz) if automation.next_at else None,
            "running": automation.id in self._running,
            "waiting_run": {
                "id": waiting["id"],
                "conversation": waiting["conversation_id"],
                "since": waiting["waiting_since"],
            }
            if waiting
            else None,
            "queued": count("status = 'queued'"),
            "runs": count("status NOT IN ('missed', 'queued', 'skipped', 'expired')"),
            "last": self._run_view(last) if last else None,
            "created_at": automation.created_at,
            "updated_at": automation.updated_at,
        }

    def kinds_listing(self) -> list[dict]:
        return [
            {
                "kind": kind.kind,
                "label": kind.label,
                "noun": kind.noun,
                "fields": kind.fields,
                "read_tools": list(kind.read_tools),
                "tainted": kind.tainted,
                "custom": kind.kind in self.custom,
            }
            for kind in (*KINDS.values(), *self.custom.values())
        ]

    def events_of(self, row) -> list[StoredEvent]:
        ids = json.loads(row["event_ids"])
        if not ids:
            return []
        found = self.db.all(
            f"SELECT * FROM trigger_events WHERE id IN ({', '.join('?' * len(ids))}) ORDER BY occurred_at, id", ids
        )
        return [_stored(event) for event in found]

    @staticmethod
    def origin(row) -> str:
        """Where a run came from, for the notice's category: events (`triggers`, a hook's) or an instant (`schedules`)."""
        return "triggers" if json.loads(row["event_ids"]) else "schedules"

    # ------------------------------------------------------------------
    # Looking
    # ------------------------------------------------------------------
    def event(self, event_id: int) -> StoredEvent | None:
        row = self.db.one("SELECT * FROM trigger_events WHERE id = ?", (event_id,))
        return _stored(row) if row else None

    def recent_events(self, limit: int = 20, kind: str = "", source: str = "") -> list[StoredEvent]:
        if source:
            rows = self.db.all(
                "SELECT * FROM trigger_events WHERE source = ? ORDER BY id DESC LIMIT ?", (source, limit)
            )
        elif kind:
            rows = self.db.all("SELECT * FROM trigger_events WHERE kind = ? ORDER BY id DESC LIMIT ?", (kind, limit))
        else:
            rows = self.db.all("SELECT * FROM trigger_events ORDER BY id DESC LIMIT ?", (limit,))
        return [_stored(row) for row in rows]

    def _run_view(self, row) -> dict:
        events = self.events_of(row)
        return {
            "id": row["id"],
            "automation": row["automation_id"],
            "status": row["status"],
            "note": row["note"],
            "summary": row["summary"],
            "due_at": row["due_at"],
            "queued_at": row["queued_at"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
            "late_seconds": row["late_seconds"],
            "waiting": row["waiting"],
            "waiting_since": row["waiting_since"],
            "conversation": row["conversation_id"],
            "events": [{"id": event.id, "title": event.title, "at": event.occurred_at} for event in events[:10]],
            "event_count": len(json.loads(row["event_ids"])),
        }

    def runs(self, automation_id: int, limit: int = 20) -> list[dict]:
        return [
            self._run_view(row)
            for row in self.db.all(
                "SELECT * FROM automation_runs WHERE automation_id = ? ORDER BY id DESC LIMIT ?", (automation_id, limit)
            )
        ]

    def prune(self, retention_days: int) -> None:
        """Old events (30 days) not wanted by a run still waiting, and old runs (the audit retention) that no conversation
        holds: a run is the link between a conversation and its automation, so one with a conversation stays until the
        conversation goes."""
        active: set[int] = set()
        for row in self.db.all("SELECT event_ids FROM automation_runs WHERE status IN ('queued', 'running')"):
            active.update(json.loads(row["event_ids"]))
        cutoff = iso(self._clock() - timedelta(days=EVENTS_KEPT_DAYS))
        old = [
            row[0]
            for row in self.db.all("SELECT id FROM trigger_events WHERE received_at < ?", (cutoff,))
            if row[0] not in active
        ]
        for start in range(0, len(old), 500):
            batch = old[start : start + 500]
            self.db.execute(f"DELETE FROM trigger_events WHERE id IN ({', '.join('?' * len(batch))})", batch)
        self.db.execute(
            "DELETE FROM automation_runs WHERE finished_at IS NOT NULL AND finished_at < ? AND conversation_id IS NULL",
            (iso(self._clock() - timedelta(days=retention_days)),),
        )


def _like(kind: str) -> str:
    """A LIKE pattern for `,kind,` inside the `kinds` column, with the characters LIKE reads as wildcards escaped."""
    return "%," + re.sub(r"([\\%_])", r"\\\1", kind) + ",%"
