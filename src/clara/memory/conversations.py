"""Conversations and their messages.

Every client shares one list of conversations; each conversation remembers which client started it (a label only).

Messages form a tree: each message's `parent_id` is the one before it, and `active` marks the path the conversation
follows. Asking a question again (or editing it) starts a sibling of the old question; the old one and what followed
it leave the path but stay, as another *version* you can switch back to.

A conversation's older messages can be replaced by a summary: `summary_upto` is the last message it stands for, and
the prompt replays only what comes after.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass
from datetime import timedelta

from ..db import Database
from ..db.conversation_sql import AUTOMATION_OF, MAX_TITLE
from ..db.mirror_clock import bump
from ..timeutil import iso, now_iso, utcnow
from .facts import AUTOMATION, PROJECT, fts_query, scope_name

PREVIEW = 300
# The `shown` of a user row that is not a question: the instructions of a skill Clara ran, stored after her tool call (skills/store.py).
# It is not a turn: it is left out of the turn counts, it is not a question to ask again, and the Discord mirror does not post it.
RAN = "Clara ran /"
# a user row that is no question: the instructions of a skill Clara ran, or what she was told when a wait ended (hidden)
NOT_RAN = f"shown NOT LIKE '{RAN}%' AND hidden = 0"
ANY = "any"
NONE = "none"


def interrupted(reason: str) -> str:
    """The note that ends an answer that was cut short: the web recognises it by its start."""
    return f"[This answer was interrupted: {reason.rstrip('.')}.]"


@dataclass(frozen=True)
class MemoryScope:
    """A memory a conversation shares with others besides the global one (memory/facts.py)."""

    kind: str  # "project", or "automation" (the automation whose run the conversation is)
    scope: str  # as facts store it: project:3, automation:2
    name: str


@dataclass(frozen=True)
class Conversation:
    id: str
    title: str
    titled_by: str
    client: str
    kind: str
    pinned: bool
    project_id: int | None
    model: str
    incognito: bool
    local_only: bool
    vault_open: bool
    summary: str
    summary_upto: int
    context_tokens: int
    created_at: str
    updated_at: str
    packs: tuple[str, ...] = ("web",)
    archived_at: str | None = None  # archived: it can be read, and takes no new message
    archived_by: str = ""  # who archived it: 'you', 'discord' (its idle week there), 'group' (its history switched off)
    mode: str | None = None  # its own mode (gate/modes.py); None: it follows its automation, project or the default
    parent_id: str | None = None  # a sub agent's parent conversation (agent/subagents.py); None: an ordinary one

    def active_packs(self) -> list[str]:
        """The packs switched on, the vault's switch included (it is stored as `vault_open`)."""
        return [*self.packs, *(["second_brain"] if self.vault_open and "second_brain" not in self.packs else [])]

    def describe(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "titled_by": self.titled_by,
            "client": self.client,
            "kind": self.kind,
            "pinned": self.pinned,
            "project": self.project_id,
            "model": self.model,
            "incognito": self.incognito,
            "local_only": self.local_only,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "summarised": bool(self.summary),
            "packs": self.active_packs(),
            "archived": self.archived_at is not None,
            "archived_by": self.archived_by,
            "mode": self.mode,
            "parent": self.parent_id,  # the conversation that started it, when it is a sub agent's (the web site links back to it)
        }


@dataclass(frozen=True)
class StoredMessage:
    id: int
    parent_id: int | None
    role: str
    content: str
    prefix: str
    tool_calls: list | None
    tool_name: str | None
    thinking: str | None
    client: str
    turn_id: str | None
    created_at: str
    shown: str = ""  # what a client shows in place of a question (a skill command as typed, an automation run's origin)
    hidden: bool = False  # what Clara was told when a wait ended: in her prompt, shown by no client


@dataclass(frozen=True)
class TurnRow:
    """A message of a turn about to be stored: what followed the question."""

    role: str
    content: str
    tool_calls: list | None = None
    tool_name: str | None = None
    thinking: str | None = None
    shown: str = ""  # a user row after a tool call: the skill Clara ran (RAN)
    turn_id: str | None = None  # its own turn, when it is not the turn that stores it (a message sent in a wait)
    hidden: bool = False  # a user row Clara reads and no client shows (tools/background.py)


def _packs(text: str) -> tuple[str, ...]:
    try:
        found = json.loads(text or "[]")
    except ValueError:
        return ("web",)
    return tuple(str(item) for item in found) if isinstance(found, list) else ("web",)


def _conversation(row) -> Conversation:
    return Conversation(
        row["id"],
        row["title"],
        row["titled_by"],
        row["client"],
        row["kind"],
        bool(row["pinned"]),
        row["project_id"],
        row["model"],
        bool(row["incognito"]),
        bool(row["local_only"]),
        bool(row["vault_open"]),
        row["summary"],
        row["summary_upto"],
        row["context_tokens"],
        row["created_at"],
        row["updated_at"],
        _packs(row["packs"]),
        row["archived_at"],
        row["archived_by"],
        row["mode"],
        row["parent_id"],
    )


def _message(row) -> StoredMessage:
    return StoredMessage(
        row["id"],
        row["parent_id"],
        row["role"],
        row["content"],
        row["prefix"],
        json.loads(row["tool_calls"]) if row["tool_calls"] else None,
        row["tool_name"],
        row["thinking"],
        row["client"],
        row["turn_id"],
        row["created_at"],
        row["shown"],
        bool(row["hidden"]),
    )


def new_id() -> str:
    return "c" + secrets.token_hex(8)


class ConversationError(ValueError):
    pass


class Conversations:
    def __init__(self, db: Database):
        self.db = db

    # ------------------------------------------------------------------
    # Conversations
    # ------------------------------------------------------------------
    def create(
        self,
        client: str,
        *,
        kind: str = "chat",
        title: str = "",
        project_id: int | None = None,
        model: str = "",
        incognito: bool = False,
        local_only: bool = False,
        conversation_id: str | None = None,
        packs: list[str] | None = None,
        mode: str | None = None,
        parent_id: str | None = None,
    ) -> Conversation:
        now = now_iso()
        conversation_id = conversation_id or new_id()
        self.db.execute(
            "INSERT INTO conversations (id, title, titled_by, client, kind, project_id, model, incognito, local_only,"
            " created_at, updated_at, parent_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                conversation_id,
                title[:MAX_TITLE],
                "you" if title else "",
                client,
                kind,
                project_id,
                model,
                int(incognito),
                int(local_only),
                now,
                now,
                parent_id,
            ),
        )
        if packs is None and project_id is not None:  # the special tools the project starts its conversations with
            row = self.db.one("SELECT packs FROM projects WHERE id = ?", (project_id,))
            packs = list(_packs(row["packs"])) if row is not None else None
        if packs is not None:
            self.update(conversation_id, packs=packs)
        if mode is not None:
            self.update(conversation_id, mode=mode)
        created = self.get(conversation_id)
        assert created is not None
        return created

    def get(self, conversation_id: str) -> Conversation | None:
        row = self.db.one("SELECT * FROM conversations WHERE id = ?", (conversation_id,))
        return _conversation(row) if row else None

    def memory_scopes(self, conversation_id: str) -> dict[str, MemoryScope]:
        """The project and the automation whose memory this conversation shares, by kind (none of them: an empty dict)."""
        row = self.db.one(
            "SELECT c.project_id, (SELECT p.name FROM projects p WHERE p.id = c.project_id) AS project_name,"
            f" {self._AUTOMATION} AS automation_id,"
            f" (SELECT a.name FROM automations a WHERE a.id = {self._AUTOMATION}) AS automation_name"
            " FROM conversations c WHERE c.id = ?",
            (conversation_id,),
        )
        found: dict[str, MemoryScope] = {}
        if row is None:
            return found
        if row["project_id"] is not None:
            found["project"] = MemoryScope("project", scope_name(PROJECT, row["project_id"]), row["project_name"])
        if row["automation_id"] is not None:
            found["automation"] = MemoryScope(
                "automation", scope_name(AUTOMATION, row["automation_id"]), row["automation_name"]
            )
        return found

    def require(self, conversation_id: str) -> Conversation:
        conversation = self.get(conversation_id)
        if conversation is None:
            raise ConversationError(f"No conversation {conversation_id}.")
        return conversation

    _AUTOMATION = AUTOMATION_OF  # the automation a conversation belongs to
    # Whether the group of a conversation shows it in the history: its automation's say, else its project's, else yes. The shared
    # conversation of an automation that is gone has no group to switch on, so it stays out (its kind is still 'schedule').
    _SHOWN = (
        f"COALESCE((SELECT a.in_history FROM automations a WHERE a.id = {_AUTOMATION}),"
        " CASE WHEN c.kind = 'schedule' THEN 0 END, (SELECT p.in_history FROM projects p WHERE p.id = c.project_id), 1)"
    )

    def listing(
        self,
        q: str = "",
        project: str = ANY,
        kind: str = "chat",
        limit: int = 50,
        offset: int = 0,
        history: bool = False,
        hide_clients: tuple[str, ...] = (),
        archived: bool | None = False,
    ) -> list[dict]:
        """Pinned first, then the most recently active. `q` searches titles, summaries and messages. Each one names its
        `group` (its automation, else its project, else null). `kind` ANY lists chats and scheduled ones together; `history`
        leaves out those whose group is not shown in the history, the pinned ones apart, and so does `hide_clients` for
        the conversations the listed clients started."""
        where = ["c.parent_id IS NULL"]  # a sub agent's conversation is shown in its parent's, never in the history
        params: list = []
        if archived is not None:  # False: the ones not archived (the default); True: only the archived ones
            where.append("c.archived_at IS NOT NULL" if archived else "c.archived_at IS NULL")
        if kind != ANY:
            where.append("c.kind = ?")
            params.append(kind)
        if history:
            where.append(f"(c.pinned = 1 OR {self._SHOWN} = 1)")
        if hide_clients:
            where.append(f"(c.pinned = 1 OR c.client NOT IN ({', '.join('?' * len(hide_clients))}))")
            params += hide_clients
        if project == NONE:
            where.append("c.project_id IS NULL")
        elif project != ANY:
            where.append("c.project_id = ?")
            params.append(int(project))
        if q.strip():
            match = fts_query(q)
            like = f"%{q.strip()}%"
            where.append(
                "(c.title LIKE ? OR c.summary LIKE ?"
                + (
                    " OR c.id IN (SELECT m.conversation_id FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid"
                    " WHERE messages_fts MATCH ?))"
                    if match
                    else ")"
                )
            )
            params += [like, like] + ([match] if match else [])
        rows = self.db.all(
            "SELECT c.*, (SELECT substr(CASE WHEN m.shown LIKE '/%' THEN m.shown ELSE m.content END, 1, ?) FROM messages m WHERE m.conversation_id = c.id"
            " AND m.role = 'user' AND m.active = 1 AND m.hidden = 0 ORDER BY m.id LIMIT 1) AS preview,"
            f" {self._AUTOMATION} AS automation_id,"
            f" (SELECT a.name FROM automations a WHERE a.id = {self._AUTOMATION}) AS automation_name,"
            " (SELECT p.name FROM projects p WHERE p.id = c.project_id) AS project_name,"
            " EXISTS (SELECT 1 FROM conversation_taint t WHERE t.conversation_id = c.id AND t.source = 'dictation') AS dictation"
            f" FROM conversations c WHERE {' AND '.join(where) or '1'} ORDER BY c.pinned DESC, c.updated_at DESC LIMIT ? OFFSET ?",
            (PREVIEW, *params, limit, offset),
        )
        return [
            {
                **_conversation(row).describe(),
                "preview": row["preview"] or "",
                "group": self._group(row),
                "dictation": bool(row["dictation"]),
            }
            for row in rows
        ]

    @staticmethod
    def _group(row) -> dict | None:
        if row["automation_id"] is not None:
            return {"kind": "automation", "id": row["automation_id"], "name": row["automation_name"]}
        if row["project_id"] is not None:
            return {"kind": "project", "id": row["project_id"], "name": row["project_name"]}
        return None

    def update(self, conversation_id: str, **fields) -> Conversation:
        allowed = {
            "title",
            "pinned",
            "project_id",
            "model",
            "local_only",
            "incognito",
            "vault_open",
            "packs",
            "mode",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ConversationError(f"Unknown fields: {', '.join(sorted(unknown))}")
        current = self.require(conversation_id)
        values: dict = {}
        for name, value in fields.items():
            if name == "title":
                title = " ".join(str(value or "").split())[:MAX_TITLE]
                values["title"] = title
                values["titled_by"] = "you" if title else ""
            elif name in ("pinned", "local_only", "vault_open"):
                values[name] = int(bool(value))
            elif name == "packs":  # the vault's switch lives in vault_open
                values["packs"] = json.dumps([str(item) for item in value if item != "second_brain"])
                values["vault_open"] = int("second_brain" in value)
            elif name == "incognito":
                if bool(value) != current.incognito and self.message_count(conversation_id):
                    raise ConversationError("Incognito is chosen when a conversation starts, not afterwards.")
                values[name] = int(bool(value))
            else:
                values[name] = value
        if values:
            assignments = ", ".join(f"{name} = ?" for name in values)
            with self.db.transaction() as tx:
                tx.execute(f"UPDATE conversations SET {assignments} WHERE id = ?", (*values.values(), conversation_id))
                bump(tx, conversation_id)
        return self.require(conversation_id)

    def title_if_untitled(self, conversation_id: str, title: str) -> str:
        """Clara's title, unless the conversation got one meanwhile (yours is never replaced)."""
        title = " ".join(title.split())[:MAX_TITLE]
        with self.db.transaction() as tx:
            changed = tx.execute(
                "UPDATE conversations SET title = ?, titled_by = 'clara' WHERE id = ? AND title = ''",
                (title, conversation_id),
            ).rowcount
            if changed:
                bump(tx, conversation_id)
        return self.require(conversation_id).title

    def touch(self, conversation_id: str) -> None:
        self.db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now_iso(), conversation_id))

    def delete(self, conversation_id: str) -> bool:
        with self.db.transaction() as tx:
            self._trash(tx, "id = ?", (conversation_id,))
            return tx.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,)).rowcount > 0

    @staticmethod
    def _trash(tx, where: str, params: tuple = ()) -> None:
        """The Discord threads of the conversations that `where` picks (on the conversations table) are to be removed."""
        tx.execute(
            "INSERT OR IGNORE INTO discord_trash (thread_id) SELECT thread_id FROM discord_threads"
            f" WHERE thread_id <> '' AND conversation_id IN (SELECT id FROM conversations WHERE {where})",
            params,
        )

    def delete_where(self, where: str, params: tuple = ()) -> int:
        """Delete the conversations `where` picks (on the conversations table): what a Discord forum's deletion asks for."""
        with self.db.transaction() as tx:
            self._trash(tx, where, params)
            return tx.execute(f"DELETE FROM conversations WHERE {where}", params).rowcount

    def sweep_incognito(self, hours: int) -> int:
        """Delete incognito conversations idle for longer than `hours`."""
        limit = iso(utcnow() - timedelta(hours=hours))
        with self.db.transaction() as tx:
            self._trash(tx, "incognito = 1 AND updated_at <= ?", (limit,))
            return tx.execute("DELETE FROM conversations WHERE incognito = 1 AND updated_at <= ?", (limit,)).rowcount

    # ------------------------------------------------------------------
    # Summary state
    # ------------------------------------------------------------------
    def set_summary(self, conversation_id: str, summary: str, upto_id: int, context_tokens: int) -> None:
        self.db.execute(
            "UPDATE conversations SET summary = ?, summary_upto = ?, context_tokens = ? WHERE id = ?",
            (summary, upto_id, context_tokens, conversation_id),
        )

    def set_context(self, conversation_id: str, tokens: int, breakdown: dict) -> None:
        """The size of the last reply's prompt and what filled it (agent/turn_prompt.py `_breakdown`)."""
        self.db.execute(
            "UPDATE conversations SET context_tokens = ?, context_breakdown = ? WHERE id = ?",
            (tokens, json.dumps(breakdown) if breakdown else "", conversation_id),
        )

    def context_breakdown(self, conversation_id: str) -> dict | None:
        text = self.db.value("SELECT context_breakdown FROM conversations WHERE id = ?", (conversation_id,), "")
        return json.loads(text) if text else None

    def purge_summarised(self, conversation_id: str, upto_id: int) -> int:
        """Delete the messages a summary stands for (CLARA_PURGE_SUMMARISED)."""
        return self.db.execute(
            "DELETE FROM messages WHERE conversation_id = ? AND id <= ?", (conversation_id, upto_id)
        ).rowcount

    # ------------------------------------------------------------------
    # Messages on the path
    # ------------------------------------------------------------------
    _COLUMNS = "SELECT * FROM messages"

    def history(
        self, conversation_id: str, turns: int, after_id: int = 0, without_turn: str = ""
    ) -> list[StoredMessage]:
        """The last `turns` turns of the path after `after_id`, oldest first. `without_turn`: a turn left out and not counted
        (the one in flight, whose question is stored at once and is sent from the request)."""
        start = self.db.one(
            f"SELECT id FROM messages WHERE conversation_id = ? AND role = 'user' AND id > ? AND active = 1 AND {NOT_RAN}"
            " AND (turn_id IS NULL OR turn_id <> ?) ORDER BY id DESC LIMIT 1 OFFSET ?",
            (conversation_id, after_id, without_turn, max(turns, 1) - 1),
        )
        rows = self.db.all(
            f"{self._COLUMNS} WHERE conversation_id = ? AND id >= ? AND id > ? AND active = 1"
            " AND (turn_id IS NULL OR turn_id <> ?) ORDER BY id",
            (conversation_id, start["id"] if start else after_id + 1, after_id, without_turn),
        )
        return [_message(row) for row in rows]

    def taint(self, conversation_id: str, source: str) -> None:
        """The conversation read untrusted content that the name of a tool does not tell (a marked file, a script that used
        the network): it stays tainted in all its later turns."""
        self.db.execute(
            "INSERT OR IGNORE INTO conversation_taint (conversation_id, source, at)"
            " SELECT id, ?, ? FROM conversations WHERE id = ?",
            (source[:200], now_iso(), conversation_id),
        )

    def is_dictation(self, conversation_id: str) -> bool:
        """A dictation conversation: tainted because a dictation went into it (it shows a microphone in the list)."""
        return (
            self.db.one(
                "SELECT 1 FROM conversation_taint WHERE conversation_id = ? AND source = 'dictation'",
                (conversation_id,),
            )
            is not None
        )

    def is_tainted(self, conversation_id: str) -> bool:
        return self.db.one("SELECT 1 FROM conversation_taint WHERE conversation_id = ?", (conversation_id,)) is not None

    def tool_names(self, conversation_id: str, *, every_branch: bool = False) -> set[str]:
        """The tools whose results are on the path of a conversation, in any of its turns (summarised ones too); on every
        branch with `every_branch`, for a search that reads the abandoned ones too."""
        rows = self.db.all(
            "SELECT DISTINCT tool_name FROM messages WHERE conversation_id = ? AND role = 'tool'"
            " AND (active = 1 OR ?)",
            (conversation_id, int(every_branch)),
        )
        return {row[0] for row in rows if row[0]}

    def messages_after(self, conversation_id: str, after_id: int = 0, without_turn: str = "") -> list[StoredMessage]:
        rows = self.db.all(
            f"{self._COLUMNS} WHERE conversation_id = ? AND id > ? AND active = 1 AND (turn_id IS NULL OR turn_id <> ?)"
            " ORDER BY id",
            (conversation_id, after_id, without_turn),
        )
        return [_message(row) for row in rows]

    def turns_after(self, conversation_id: str, after_id: int = 0, without_turn: str = "") -> int:
        return int(
            self.db.value(
                f"SELECT COUNT(*) FROM messages WHERE conversation_id = ? AND role = 'user' AND id > ? AND active = 1 AND {NOT_RAN}"
                " AND (turn_id IS NULL OR turn_id <> ?)",
                (conversation_id, after_id, without_turn),
                0,
            )
        )

    def message_count(self, conversation_id: str, after_id: int = 0) -> int:
        return int(
            self.db.value(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = ? AND id > ? AND active = 1",
                (conversation_id, after_id),
                0,
            )
        )

    def first_exchange(self, conversation_id: str) -> tuple[str, str]:
        first = (
            "SELECT content FROM messages WHERE conversation_id = ? AND role = ? AND content != '' AND active = 1"
            " ORDER BY id LIMIT 1"
        )
        question = self.db.one(first, (conversation_id, "user"))
        answer = self.db.one(first, (conversation_id, "assistant"))
        return (question[0] if question else "", answer[0] if answer else "")

    def add_turn(
        self,
        conversation_id: str,
        question: str,
        rows: list[TurnRow],
        *,
        prefix: str = "",
        client: str = "",
        turn_id: str | None = None,
        ref: str = "",
        shown: str = "",
        hidden: bool = False,
    ) -> int:
        """Store a question and what followed it after the end of the path, in one step. Returns the question's id. `ref`: the id
        of the question's message on Discord, when it came from there. `shown`: what the Discord mirror writes in place of the
        question (an automation run's origin); the question itself is stored whole. `hidden`: a resume's context (a follow-up turn),
        which no client shows: what follows it reads as the end of the answer before."""
        now = now_iso()
        with self.db.transaction() as tx:
            question_id = self._insert_question(
                tx, conversation_id, question, prefix, client, turn_id, ref, shown, now, hidden
            )
            self._insert_answer(tx, conversation_id, rows, turn_id, now)
            tx.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
            bump(tx, conversation_id)
        return question_id

    def add_question(
        self,
        conversation_id: str,
        question: str,
        *,
        prefix: str = "",
        client: str = "",
        turn_id: str | None = None,
        ref: str = "",
        shown: str = "",
    ) -> int:
        """Store a question alone, at the moment it is sent, so that it stays whatever happens to its answer (`add_answer`
        follows it). Returns its id. The Discord mirror is not told yet: its live feed shows the question of a turn that runs,
        and the sync that a change would start could write it a second time; the answer's `bump` tells it."""
        now = now_iso()
        with self.db.transaction() as tx:
            question_id = self._insert_question(tx, conversation_id, question, prefix, client, turn_id, ref, shown, now)
            tx.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        return question_id

    def add_answer(
        self, conversation_id: str, question_id: int, rows: list[TurnRow], *, turn_id: str | None = None
    ) -> None:
        """Store what answered a question already stored by `add_question`, after the end of the path (the turns of one
        conversation run one at a time, so the end of the path is that question). Raises ConversationError when the question
        is no longer there (the conversation was deleted meanwhile)."""
        now = now_iso()
        with self.db.transaction() as tx:
            found = tx.execute(
                "SELECT 1 FROM messages WHERE id = ? AND conversation_id = ?", (question_id, conversation_id)
            ).fetchone()
            if found is None:
                raise ConversationError(f"The question {question_id} of this answer is no longer in {conversation_id}.")
            self._insert_answer(tx, conversation_id, rows, turn_id, now)
            tx.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
            bump(tx, conversation_id)

    @staticmethod
    def _insert_question(tx, conversation_id, question, prefix, client, turn_id, ref, shown, now, hidden=False) -> int:
        parent = tx.execute(
            "SELECT MAX(id) FROM messages WHERE conversation_id = ? AND active = 1", (conversation_id,)
        ).fetchone()[0]
        return int(
            tx.execute(
                "INSERT INTO messages (conversation_id, parent_id, role, content, prefix, client, turn_id, ref, shown, created_at,"
                " hidden) VALUES (?, ?, 'user', ?, ?, ?, ?, ?, ?, ?, ?)",
                (conversation_id, parent, question, prefix, client, turn_id, ref, shown, now, int(hidden)),
            ).lastrowid
            or 0
        )

    @staticmethod
    def _insert_answer(tx, conversation_id: str, rows: list[TurnRow], turn_id: str | None, now: str) -> None:
        parent = tx.execute(
            "SELECT MAX(id) FROM messages WHERE conversation_id = ? AND active = 1", (conversation_id,)
        ).fetchone()[0]
        for row in rows:
            parent = tx.execute(
                "INSERT INTO messages (conversation_id, parent_id, role, content, tool_calls, tool_name, thinking,"
                " turn_id, created_at, shown, hidden) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    conversation_id,
                    parent,
                    row.role,
                    row.content,
                    json.dumps(row.tool_calls, ensure_ascii=False) if row.tool_calls else None,
                    row.tool_name,
                    row.thinking or None,
                    row.turn_id or turn_id,
                    now,
                    row.shown,
                    int(row.hidden),
                ),
            ).lastrowid

    # ------------------------------------------------------------------
    # Versions: a question asked again, or edited
    # ------------------------------------------------------------------
    def question(self, conversation_id: str, message_id: int) -> StoredMessage | None:
        row = self.db.one(
            f"{self._COLUMNS} WHERE conversation_id = ? AND id = ? AND active = 1 AND role = 'user' AND {NOT_RAN}",
            (conversation_id, message_id),
        )
        return _message(row) if row else None

    def tools_after(self, conversation_id: str, message_id: int) -> list[str]:
        rows = self.db.all(
            "SELECT tool_name FROM messages WHERE conversation_id = ? AND active = 1 AND id >= ? AND role = 'tool' ORDER BY id",
            (conversation_id, message_id),
        )
        return [row[0] for row in rows if row[0]]

    def detach_from(self, conversation_id: str, message_id: int) -> list[int]:
        """Take this message and everything after it off the path; returns their ids, for `reattach`."""
        with self.db.transaction() as tx:
            ids = [
                row[0]
                for row in tx.execute(
                    "SELECT id FROM messages WHERE conversation_id = ? AND active = 1 AND id >= ? ORDER BY id",
                    (conversation_id, message_id),
                ).fetchall()
            ]
            tx.executemany("UPDATE messages SET active = 0 WHERE id = ?", [(i,) for i in ids])
        return ids

    def reattach(self, ids: list[int]) -> None:
        with self.db.transaction() as tx:
            tx.executemany("UPDATE messages SET active = 1 WHERE id = ?", [(i,) for i in ids])

    def versions_of(self, conversation_id: str, message_ids: list[int]) -> dict[int, list[int]]:
        """For each question, the ids of all its versions (oldest first), for questions with more than one."""
        found: dict[int, list[int]] = {}
        for message_id in message_ids:
            siblings = [
                row[0]
                for row in self.db.all(
                    "SELECT s.id FROM messages m JOIN messages s ON s.conversation_id = m.conversation_id"
                    " AND s.parent_id IS m.parent_id AND s.role = 'user' WHERE m.id = ? AND m.conversation_id = ? ORDER BY s.id",
                    (message_id, conversation_id),
                )
            ]
            if len(siblings) > 1:
                found[message_id] = siblings
        return found

    def switch_version(self, conversation_id: str, message_id: int) -> None:
        """Make another version of a question the one the conversation follows, with what followed it then."""
        conversation = self.require(conversation_id)
        with self.db.transaction() as tx:
            target = tx.execute(
                f"SELECT id, parent_id FROM messages WHERE id = ? AND conversation_id = ? AND role = 'user' AND {NOT_RAN}",
                (message_id, conversation_id),
            ).fetchone()
            if target is None:
                raise ConversationError("No such question in this conversation.")
            current = tx.execute(
                "SELECT id FROM messages WHERE conversation_id = ? AND parent_id IS ? AND role = 'user' AND active = 1",
                (conversation_id, target["parent_id"]),
            ).fetchone()
            if current is not None and current["id"] == message_id:
                return
            if min(message_id, current["id"] if current else message_id) <= conversation.summary_upto:
                raise ConversationError("This part of the conversation was summarised: it cannot go another way.")
            if current is not None:
                tx.execute(
                    "UPDATE messages SET active = 0 WHERE conversation_id = ? AND active = 1 AND id >= ?",
                    (conversation_id, current["id"]),
                )
            node: int | None = message_id
            while node is not None:
                tx.execute("UPDATE messages SET active = 1 WHERE id = ?", (node,))
                node = tx.execute(
                    "SELECT MAX(id) FROM messages WHERE conversation_id = ? AND parent_id = ?", (conversation_id, node)
                ).fetchone()[0]
            bump(tx, conversation_id)

    def heal_versions(self) -> int:
        """A server that stopped while a question was asked again left the old version off the path and the new one
        not stored: put the newest version of that question back (called at start, before anything runs)."""
        rows = self.db.all(
            "SELECT m.conversation_id, m.parent_id, MAX(m.id) AS newest FROM messages m WHERE m.active = 0 AND m.role = 'user'"
            " AND NOT EXISTS (SELECT 1 FROM messages a WHERE a.conversation_id = m.conversation_id AND a.active = 1"
            " AND a.parent_id IS m.parent_id)"
            " AND (m.parent_id IS NULL OR EXISTS (SELECT 1 FROM messages p WHERE p.id = m.parent_id AND p.active = 1))"
            " GROUP BY m.conversation_id, m.parent_id"
        )
        for row in rows:
            node: int | None = row["newest"]
            while node is not None:
                self.db.execute("UPDATE messages SET active = 1 WHERE id = ?", (node,))
                node = self.db.value(
                    "SELECT MAX(id) FROM messages WHERE conversation_id = ? AND parent_id = ?",
                    (row["conversation_id"], node),
                )
        return len(rows)

    def close_unanswered(self) -> int:
        """A server that stopped hard (kill -9, a power cut) left questions with no answer, which are stored at the send:
        write the note of an interrupted answer after each one (called at start, before anything runs; done once). Only
        a conversation whose last message on the path is a question a client sent: an unattended run (client `server`) has
        its own recovery, which reads whether Clara had written anything (`Automations.did_something`)."""
        rows = self.db.all(
            "SELECT m.id, m.conversation_id, m.turn_id FROM messages m WHERE m.active = 1 AND m.role = 'user'"
            f" AND m.client <> 'server' AND m.shown NOT LIKE '{RAN}%' AND m.hidden = 0"
            " AND m.id = (SELECT MAX(id) FROM messages WHERE conversation_id = m.conversation_id AND active = 1)"
        )
        for row in rows:
            note = TurnRow("assistant", interrupted("the server stopped"))
            self.add_answer(row["conversation_id"], row["id"], [note], turn_id=row["turn_id"])
        return len(rows)

    # ------------------------------------------------------------------
    # Reading back, and searching
    # ------------------------------------------------------------------
    def read_back(self, conversation_id: str, calls: bool = False) -> list[dict]:
        """The path as a client shows it: questions and answers (with `calls`, the tools called too), and the
        versions of each question that has several."""
        rows = self.db.all(f"{self._COLUMNS} WHERE conversation_id = ? AND active = 1 ORDER BY id", (conversation_id,))
        messages = [_message(row) for row in rows]
        versions = self.versions_of(conversation_id, [m.id for m in messages if m.role == "user"])
        shown: list[dict] = []
        for message in messages:
            if message.hidden or (message.role == "tool" and not calls):
                continue
            entry: dict = {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "created_at": message.created_at,
            }
            if message.role == "user":
                entry["client"] = message.client
                if message.shown:
                    entry["shown"] = message.shown
                if message.id in versions:
                    entry["versions"] = versions[message.id]
                    entry["version"] = versions[message.id].index(message.id) + 1
            if message.role == "assistant" and message.tool_calls:
                if not calls and not message.content:
                    continue
                if calls:
                    entry["tool_calls"] = [call.get("function", {}) for call in message.tool_calls]
            if message.role == "tool":
                entry["tool_name"] = message.tool_name
            shown.append(entry)
        return shown

    def search(
        self, query: str, limit: int = 10, exclude: str | None = None, *, local_only: bool = False
    ) -> list[dict]:
        """Messages of earlier conversations that match, newest first (incognito conversations are never searched, and
        local-only ones only from a local-only conversation: `local_only`)."""
        match = fts_query(query)
        if not match:
            return []
        rows = self.db.all(
            "SELECT m.id, m.conversation_id, m.role, m.created_at, c.title,"
            " snippet(messages_fts, 0, '«', '»', '…', 24) AS excerpt"
            " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid JOIN conversations c ON c.id = m.conversation_id"
            " WHERE messages_fts MATCH ? AND c.incognito = 0 AND (c.local_only = 0 OR ?) AND c.id IS NOT ?"
            " ORDER BY bm25(messages_fts), m.id DESC LIMIT ?",
            (match, int(local_only), exclude, limit),
        )
        return [dict(row) for row in rows]
