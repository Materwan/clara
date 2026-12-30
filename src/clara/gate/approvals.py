"""Approval requests: what happens when the gate says *ask*.

    asked        the action is frozen (tool and exact arguments) and stored as a pending request.
                 In a chat, the call returns at once (« Waiting for permission ») and the turn holds the request: when
                 Clara's answer ends it waits for yours (CLARA_APPROVAL_WAIT, one hour), and resumes her as soon as it comes
                 (tools/background.py); the web site's other pages (Waiting list, badge) are told at once, by an `approval`
                 event for the web site alone.
                 The tool `ask` can propose a call (Toolbox.propose): the same request, marked `ask`, with Clara's optional
                 message beside it, which is never part of what is authorised.
                 Unattended, the turn never waits: you are alerted and the run goes on without it.
    pushed       a request still waiting after a minute is pushed to your other clients (Discord's #approval, with buttons…);
                 not a local-only one: Discord is outside the machine, so it goes to the other clients only
    answered     allow once / refuse once, and allow for this conversation (a hidden or ignored file of a folder on your
                 computer); the web site's « Approve all next » (grants.py) allows once and the next calls of that tool.
                 No answer writes a rule: what runs without a card is the conversation's mode (modes.py), which only a
                 token that may answer everything changes. An allowed action runs exactly as it was frozen.
                 If no turn is holding it any more, a short follow-up turn tells Clara how it ended, with the same hidden
                 resume (not for a booked call: its answer starts no turn and Clara is not told).
    expired      after 24 hours nobody answered: it is not done, and Clara is told at her next turn there.

Only a client token can answer (the API, the web, the console, the Discord bot), and only one whose `approvals`
scope covers the action's level: the Discord bot's default scope leaves destructive actions to the web and console.
The model has no tool to answer a request.
"""

from __future__ import annotations

import asyncio
import builtins
import contextlib
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from ..auth.tokens import TokenInfo
from ..db import Database
from ..db.conversation_sql import MAX_TITLE
from ..events import TARGETS, Events
from ..timeutil import iso, now_iso, parse_iso, utcnow
from .actions import FOR_A_CONVERSATION, NOT_GRANTABLE, NOT_PUBLISHED, Action, Decision, Situation
from .discord_card import card as discord_card
from .engine import Audit, args_digest
from .outside import one_line, plain

if TYPE_CHECKING:
    from ..ops.alerts import Alerts
    from ..tools.base import Toolbox, ToolContext
    from .allowances import Allowances

log = logging.getLogger(__name__)

ANSWERS = ("allow_once", "refuse_once", "allow_conversation")
PUSH_AFTER = 60  # seconds a request from a chat waits before it is pushed to your other clients
KEEP_DAYS = 30  # finished requests are kept this long (the audit log keeps the decisions longer)
FOLLOWUP_DELAY = 3.0  # answers given within this long make one follow-up turn
MAX_PENDING = 10  # requests one conversation may have waiting
RESULT_SHOWN = 300
SUMMARY_SHOWN = 500
# classes whose request shows everything that would leave (the text of an email), be made (the prompt of an automation), be run
# later (a booked call) or be followed (a feed, with its address and its latest titles)
# (a skill: the arguments Clara chose after reading outside content, whole: skills/tools.py caps them to fit),
# and every class that runs a command or sends a text out: the whole command, file, note, comment, address or query.
# A request is never stored cut: a call whose summary is longer is refused when it would ask (Toolbox.call)
SUMMARY_FULL = {
    "mail_send": 8_000,
    "mail_draft": 8_000,
    "automation": 24_000,
    "deferred": 24_000,
    "feed_follow": 2_000,
    "skill_run": 2_000,
    "skill_pack": 2_000,
    "run": 8_000,
    "run_network": 8_000,
    "github_write": 24_000,
    "drive_write": 24_000,
    "vault_write": 24_000,
    "vault_destroy": 24_000,
    "fetch_trusted": 2_000,
    "fetch_other": 2_000,
    "web_search": 2_000,
}
FREE_TEXT = (
    "mail_send",
    "automation",
    "skill_run",
    "skill_pack",
)  # classes whose summary is a text Clara wrote, not a line ending in someone's words
# the turn of a booked call's run starts with this (app.run_deferred): nobody is in its conversation when it is answered
BOOKED_TURN = "deferred-"
# where a local-only request goes: every client but Discord, which is outside the machine
NOT_DISCORD = tuple(target for target in TARGETS if target != "discord")

WAITING = (
    "Waiting for permission (request #{id}): this was NOT done, and the person was asked. Go on with anything that does "
    "not depend on it, do not ask again, and do not say it is done: you will be told how it ended."
)
DENIED = "The person refused this (request #{id}): it was NOT done. Do not try another way round it."
WITHDRAWN = "This request (#{id}) was withdrawn because {why}: it was NOT done."
# the context of a resume (tools/background.py): what ended, whatever its source, in a turn and in a follow-up turn
HEADER = (
    "[Background update] What you were waiting for has ended (this is not the person's message: they do not see it):"
)
FOOTER = "Go on with the task using this, and tell the person briefly how it ended."


def resume_message(lines: list[str]) -> str:
    """The context of a resume: what ended, whatever its source. The same words in a turn and in a follow-up turn."""
    return "\n".join([HEADER, *lines, FOOTER])


class ApprovalError(ValueError):
    pass


class AlreadyAnswered(ApprovalError):
    pass


@dataclass(frozen=True)
class Approval:
    id: int
    conversation_id: str | None
    turn_id: str
    tool: str
    arguments: dict
    target: str
    level: str
    action_class: str
    situation: str
    summary: str
    reason: str
    status: str
    result: str
    created_at: str
    expires_at: str
    decided_at: str | None
    decided_by: str
    answer: str
    told: bool
    timezone: str = ""  # the turn's: what a date in the request meant when you read it
    ask: bool = False  # a question of `ask` carrying this call: accepting it runs the call
    message: str = ""  # what Clara wrote with that question

    def describe(self) -> dict:
        return {
            "id": self.id,
            "conversation": self.conversation_id,
            "tool": self.tool,
            "target": self.target,
            "level": self.level,
            "class": self.action_class,
            "situation": self.situation,
            "summary": self.summary,
            "reason": self.reason,
            "status": self.status,
            "result": self.result[:2000],
            "created_at": self.created_at,
            "expires_at": self.expires_at,
            "decided_at": self.decided_at,
            "decided_by": self.decided_by,
            "answer": self.answer,
            "grantable": self.grantable,
            **({"ask": True, "message": self.message, "arguments": self.arguments} if self.ask else {}),
        }

    @property
    def grantable(self) -> bool:
        """Can « Approve all next » be pressed on this request? (any request of a chat, but a feed to follow: each is read)"""
        return (
            bool(self.conversation_id)
            and not self.ask  # « Refuse » or « Yes, run it », nothing for later calls
            and self.situation.startswith("interactive")
            and self.action_class not in NOT_GRANTABLE
        )

    @property
    def local_only(self) -> bool:
        """Asked in a local-only conversation: its text stays off Discord, which is outside the machine."""
        return "local only" in self.situation

    @property
    def booked(self) -> bool:
        """The request of a booked call's run: its answer starts no turn and Clara is not told of it (DECISIONS: booked
        calls)."""
        return self.turn_id.startswith(BOOKED_TURN)

    def outcome_line(self, result_chars: int = RESULT_SHOWN) -> str:
        """How it ended, as Clara is told. A turn that resumes on it gives the whole result (`result_chars`), as a call's result."""
        if self.status == "done":
            return f"- #{self.id} approved and done: {self.brief}. Result: {self.result[:result_chars]}"
        if self.status == "failed":
            return f"- #{self.id} approved, but it failed: {self.brief}. {self.result[:result_chars]}"
        if self.status == "denied":
            return f"- #{self.id} refused: {self.brief}. Do not do it, nor find another way round."
        return f"- #{self.id} nobody answered in time, so it was not done: {self.brief}."

    @property
    def for_model(self) -> str:
        """The summary as Clara reads it. The subject, the sender or the file name that the request shows you are left out
        (`outside.py`): a mail's subject reaches the conversation only through the quarantined reader."""
        if self.action_class in (
            "fetch_trusted",
            "fetch_other",
        ):  # the whole address is yours to read; hers is cut (CON-3)
            return plain(self.summary.split("\n", 1)[0])
        return self.summary if self.action_class in FREE_TEXT else plain(self.summary)

    @property
    def brief(self) -> str:
        """The summary as Clara is told it: the whole text of an email is for you to read, not for her prompt again."""
        text = self.for_model
        return text if len(text) <= SUMMARY_SHOWN else text[:SUMMARY_SHOWN] + "…"


def _approval(row) -> Approval:
    return Approval(
        row["id"],
        row["conversation_id"],
        row["turn_id"],
        row["tool"],
        json.loads(row["arguments"]),
        row["target"],
        row["level"],
        row["action_class"],
        row["situation"],
        row["summary"],
        row["reason"],
        row["status"],
        row["result"],
        row["created_at"],
        row["expires_at"],
        row["decided_at"],
        row["decided_by"],
        row["answer"],
        bool(row["told"]),
        row["timezone"],
        bool(row["ask"]),
        row["message"],
    )


ContextFactory = Callable[[Approval], "ToolContext"]
FollowUp = Callable[[str, str], Awaitable[None]]  # (conversation, message)


class Approvals:
    def __init__(
        self,
        db: Database,
        events: Events,
        audit: Audit,
        alerts: Alerts | None = None,
        *,
        expire_after: int = 86_400,
        push_after: int = PUSH_AFTER,
    ):
        self.db = db
        self.events = events
        self.audit = audit
        self.alerts = alerts
        self.expire_after = expire_after
        self.push_after = push_after
        self.toolbox: Toolbox | None = None
        self.allowances: Allowances | None = None  # « Allow for this conversation » writes here (FOR_A_CONVERSATION)
        self.context_factory: ContextFactory | None = None  # builds the context an approved call runs in
        self.followup: FollowUp | None = None  # runs the turn that tells Clara how her held requests ended
        self.followup_delay = FOLLOWUP_DELAY
        self.muted: Callable[[str], bool] = lambda conversation_id: False  # a conversation that must not be woken by an answer
        self._waiters: dict[int, asyncio.Future] = {}
        self._held: dict[str, set[int]] = {}  # turn id -> the requests that turn waits for
        self._scheduled: set[str] = set()
        self._tasks: set[asyncio.Task] = set()

    # ------------------------------------------------------------------
    # Asking
    # ------------------------------------------------------------------
    def create(
        self,
        action: Action,
        situation: Situation,
        context: ToolContext,
        arguments: dict,
        decision: Decision,
        *,
        ask: bool = False,
        message: str = "",
    ) -> Approval:
        conversation_id = context.turn.conversation_id or None
        reasons = [decision.reason, *decision.raised]
        if situation.sub_agent:  # the ordinary card, plus a line that names the sub agent that asks
            title = self.db.value("SELECT title FROM conversations WHERE id = ?", (conversation_id,), "")
            reasons.append(f'From sub agent "{one_line(title, MAX_TITLE)}" of this conversation')
        now = utcnow()
        approval_id = self.db.insert(
            "INSERT INTO approvals (conversation_id, turn_id, tool, arguments, args_digest, target, level, action_class,"
            " situation, summary, reason, status, created_at, expires_at, timezone, ask, message) VALUES (?, ?, ?, ?, ?, ?,"
            " ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)",
            (
                conversation_id,
                context.turn.turn_id,
                action.tool,
                json.dumps(arguments, ensure_ascii=False),
                args_digest(arguments),
                action.target,
                action.level,
                action.klass,
                situation.describe(),
                action.summary[: SUMMARY_FULL.get(action.klass, SUMMARY_SHOWN)],
                "; ".join(reason for reason in reasons if reason),
                iso(now),
                iso(now + timedelta(seconds=self.expire_after)),
                context.turn.timezone,
                int(ask),
                message,
            ),
        )
        approval = self.get(approval_id)
        assert approval is not None
        if context.turn.waits_for_approvals:
            self.hold(approval_id, context.turn.turn_id)
            # the chat draws the card itself; the site's other pages (the Waiting list, the badge) hear of it now
            if action.klass not in NOT_PUBLISHED:
                self._publish("approval", "Clara needs your permission", approval.summary, approval, only=("web",))
        if situation.mode == "unattended":
            self.push(approval)
        return approval

    def ask_outside(
        self, tool: str, arguments: dict, target: str, summary: str, conversation_id: str | None = None
    ) -> Approval:
        """A request no turn asked for: something Clara holds was deleted on Discord, so you are asked whether to delete
        it here too. Always destructive, so only the web site and the terminals can answer it."""
        approval_id = self.db.insert(
            "INSERT INTO approvals (conversation_id, turn_id, tool, arguments, args_digest, target, level, action_class,"
            " situation, summary, reason, status, created_at, expires_at) VALUES (?, '', ?, ?, ?, ?, 'destructive',"
            " 'discord_forget', 'discord', ?, 'Deleted on Discord', 'pending', ?, ?)",
            (
                conversation_id,
                tool,
                json.dumps(arguments, ensure_ascii=False),
                args_digest(arguments),
                target,
                summary[: SUMMARY_FULL.get("discord_forget", SUMMARY_SHOWN)],
                iso(utcnow()),
                iso(utcnow() + timedelta(seconds=self.expire_after)),
            ),
        )
        approval = self.get(approval_id)
        assert approval is not None
        self.push(approval)
        return approval

    def waiting_text(self, approval: Approval) -> str:
        return WAITING.format(id=approval.id)

    def pending_count(self, conversation_id: str) -> int:
        return int(
            self.db.value(
                "SELECT COUNT(*) FROM approvals WHERE conversation_id = ? AND status = 'pending'", (conversation_id,), 0
            )
        )

    def push(self, approval: Approval) -> None:
        """Send the request to your clients (they show it; the Discord bot adds buttons)."""
        with self.db.transaction():  # not marked as sent unless it is: `sweep` tries again
            self.db.execute("UPDATE approvals SET notified = 1 WHERE id = ?", (approval.id,))
            if approval.action_class not in NOT_PUBLISHED:
                self._publish("approval", "Clara needs your permission", approval.summary, approval)

    def _publish(
        self, kind: str, title: str, text: str, approval: Approval, only: tuple[str, ...] | None = None
    ) -> None:
        """An event about a request, for `only` those clients, else every client. A local-only request's goes to every
        client but Discord: its summary names the private text of the call, and Discord's #approval would post it."""
        self.events.publish(
            kind,
            title,
            text,
            payload={"approval": approval.describe()},
            targets=only or (NOT_DISCORD if approval.local_only else None),
            conversation_id=approval.conversation_id,
        )

    def hold(self, approval_id: int, turn_id: str) -> None:
        """The turn that asked will wait for the answer. It is registered with the request, not when the wait begins:
        an answer that comes before then (the turn is still showing the request, or running the other calls of its
        round) is handed to the turn. Otherwise `decide` would run the action itself and the turn would run it again."""
        self._waiters[approval_id] = asyncio.get_running_loop().create_future()
        self._held.setdefault(turn_id, set()).add(approval_id)

    def held(self, turn_id: str) -> builtins.list[int]:
        """The requests that turn still waits for."""
        return sorted(self._held.get(turn_id, ()))

    def release(self, turn_id: str) -> None:
        """The turn ended (or was cancelled) and lets go of its requests. An answer it did not take is carried out
        here, so a request that was allowed is never left approved and unrun."""
        for approval_id in self._held.pop(turn_id, ()):
            waiter = self._waiters.pop(approval_id, None)
            if waiter is None or not waiter.done() or waiter.cancelled() or not waiter.result():
                continue
            task = asyncio.ensure_future(self._carry_out(approval_id, waiter.result().startswith("allow")))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    def answer_of(self, approval_id: int) -> asyncio.Future:
        """The answer a turn holds (`hold`): done with the answer given (None: it expired). It stays held, an answer given while
        the model is busy included, until the turn takes it (`taken`) or ends (`release`)."""
        return self._waiters[approval_id]

    def taken(self, approval_id: int) -> None:
        """The turn took the answer and carries it out itself: `release` must not run it again."""
        self._waiters.pop(approval_id, None)
        for held in self._held.values():
            held.discard(approval_id)

    # ------------------------------------------------------------------
    # Answering
    # ------------------------------------------------------------------
    def get(self, approval_id: int) -> Approval | None:
        row = self.db.one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        return _approval(row) if row else None

    def list(self, status: str | None = None, limit: int = 100) -> builtins.list[Approval]:
        if status:
            rows = self.db.all("SELECT * FROM approvals WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit))
        else:
            rows = self.db.all("SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,))
        return [_approval(row) for row in rows]

    async def decide(self, approval_id: int, answer: str, token: TokenInfo) -> Approval:
        if answer not in ANSWERS:
            raise ApprovalError(f"answer must be one of {', '.join(ANSWERS)}.")
        approval = self.get(approval_id)
        if approval is None:
            raise ApprovalError(f"No request {approval_id}.")
        if approval.status != "pending":
            raise AlreadyAnswered(f"Request #{approval_id} is already {approval.status}.")
        if approval.expires_at <= now_iso():  # the sweep has not settled it yet: an answer after expiry does nothing
            raise AlreadyAnswered(f"Request #{approval_id} expired.")
        if not token.may_answer(approval.level):
            raise ApprovalError(
                f"The token {token.name} may not answer {approval.level} requests: answer it from the web or the console."
            )
        allow = answer.startswith("allow")
        if allow and token.client == "discord" and not discord_card(approval.describe())[1]:
            raise ApprovalError(
                f"The token {token.name} may not answer this request with allow: Discord cannot show it whole. Read it "
                "and answer it on the web site."
            )
        if answer == "allow_conversation" and (
            approval.action_class not in FOR_A_CONVERSATION or self.allowances is None or not approval.conversation_id
        ):
            raise ApprovalError("This request cannot be allowed for the conversation: allow it once instead.")
        changed = self.db.execute(
            "UPDATE approvals SET status = ?, decided_at = ?, decided_by = ?, answer = ? WHERE id = ? AND status = 'pending'",
            ("approved" if allow else "denied", now_iso(), token.name, answer, approval_id),
        ).rowcount
        if not changed:
            raise AlreadyAnswered(f"Request #{approval_id} was answered a moment ago.")
        if answer == "allow_conversation" and self.allowances is not None and approval.conversation_id:
            self.allowances.add(approval.conversation_id, approval.tool, approval.target, approval_id)
        waiter = self._waiters.get(approval_id)
        if waiter is not None and not waiter.done():
            waiter.set_result(answer)  # the chat that asked runs it (or not) and tells the model itself
        else:
            await self._conclude(approval_id, allow)
        return await self._announce(approval_id, handed_over=waiter is not None)

    async def _conclude(self, approval_id: int, allow: bool) -> None:
        """Nobody is waiting for the answer: run the allowed request, or settle the refused one."""
        if allow:
            await self._execute(approval_id)
        else:
            self.finish(approval_id, "denied", DENIED.format(id=approval_id), told=False)

    def announce(self, approval_id: int) -> Approval:
        """Tell the clients how a request stands (`approval_resolved`): an open card follows it, and the page's tag on the call
        that asked shows the real outcome once the turn that held it has run it."""
        settled = self.get(approval_id)
        assert settled is not None
        if settled.action_class not in NOT_PUBLISHED:
            self._publish("approval_resolved", "Request settled", f"{settled.summary}: {settled.status}", settled)
        return settled

    async def _announce(self, approval_id: int, *, handed_over: bool) -> Approval:
        settled = self.announce(approval_id)
        # a booked call's answer starts no turn: nobody is in its conversation, and the owner reads the row (DECISIONS)
        if not handed_over and settled.conversation_id and not settled.booked:
            self.followup_soon(settled.conversation_id)
        return settled

    async def _carry_out(self, approval_id: int, allow: bool) -> None:
        """An answer the chat that held the request never took: do what `decide` does when nobody is waiting."""
        try:
            await self._conclude(approval_id, allow)
            await self._announce(approval_id, handed_over=False)
        except Exception:
            log.exception("could not carry out request #%s after its chat ended", approval_id)

    async def _execute(self, approval_id: int) -> None:
        """Run an approved request nobody is waiting for, as it was frozen."""
        approval = self.get(approval_id)
        assert approval is not None
        if self.toolbox is None or self.context_factory is None:
            self.finish(approval_id, "failed", "Error: the server cannot run approved requests right now.", told=False)
            return
        context = self.context_factory(approval)
        text, ok = await self.toolbox.execute(approval.tool, context, approval.arguments)
        self.finish(approval_id, "done" if ok else "failed", text, told=False)

    def finish(self, approval_id: int, status: str, result: str, *, told: bool) -> None:
        current = self.get(approval_id)
        # a booked call's request is never told to Clara: no turn is made for it, and it is not kept for her next one
        told = told or (current is not None and current.booked)
        self.db.execute(
            "UPDATE approvals SET status = ?, result = ?, told = ? WHERE id = ?",
            (status, result[:20_000], int(told), approval_id),
        )
        approval = self.get(approval_id)
        if approval is not None:
            row = self.db.one("SELECT args_digest FROM approvals WHERE id = ?", (approval_id,))
            assert row is not None  # read just above
            action = Action(
                approval.tool,
                approval.level,
                approval.action_class,
                tuple(approval.target.split(" ")) if approval.target else (),
                approval.summary,
            )
            situation = Situation(
                "interactive" if approval.situation.startswith("interactive") else "unattended",
                "tainted" in approval.situation,
                "local only" in approval.situation,
            )
            self.audit.record(
                action,
                situation,
                row["args_digest"],
                Decision("ask", approval.answer or status),
                status,
                conversation_id=approval.conversation_id,
                turn_id=approval.turn_id,
                approval_id=approval_id,
            )

    # ------------------------------------------------------------------
    # Telling Clara
    # ------------------------------------------------------------------
    def news(self, conversation_id: str) -> builtins.list[Approval]:
        """Requests of this conversation that ended and that Clara was not told about."""
        rows = self.db.all(
            "SELECT * FROM approvals WHERE conversation_id = ? AND told = 0 AND status IN ('done', 'failed', 'denied',"
            " 'expired') ORDER BY id",
            (conversation_id,),
        )
        return [_approval(row) for row in rows]

    def waiting(self, conversation_id: str) -> builtins.list[Approval]:
        rows = self.db.all(
            "SELECT * FROM approvals WHERE conversation_id = ? AND status = 'pending' ORDER BY id", (conversation_id,)
        )
        return [_approval(row) for row in rows]

    def settled_in(self, conversation_id: str) -> dict[str, dict]:
        """How the requests ended whose waiting words a stored tool result of this conversation still shows: the page tags
        those calls with the outcome, and the stored words, which Clara reads, stay as they were (DECISIONS)."""
        rows = self.db.all(
            "SELECT id, status, result FROM approvals a WHERE conversation_id = ? AND status IN ('done', 'failed', 'denied',"
            " 'expired') AND EXISTS (SELECT 1 FROM messages m WHERE m.conversation_id = a.conversation_id AND m.role = 'tool'"
            " AND ltrim(m.content) LIKE 'Waiting for permission (request #' || a.id || ')%')",
            (conversation_id,),
        )
        return {str(row["id"]): {"status": row["status"], "result": row["result"][:2000]} for row in rows}

    def asking(self, conversation_id: str) -> bool:
        """Is a question of `ask` with an action still unanswered in this conversation?"""
        return any(item.ask for item in self.waiting(conversation_id))

    def answered_ask(self, conversation_id: str, since: str) -> bool:
        """Has the person answered such a question of this conversation since `since`?"""
        return (
            self.db.one(
                "SELECT 1 FROM approvals WHERE conversation_id = ? AND ask = 1 AND answer NOT IN ('', 'withdrawn')"
                " AND decided_at >= ? LIMIT 1",
                (conversation_id, since),
            )
            is not None
        )

    def withdraw(self, conversation_id: str, why: str, *, asks_only: bool = False) -> int:
        """Settle the requests this conversation still has waiting, as refused by the server and told: nobody is left to read
        them (a stopped sub agent). They are not run, and no follow-up turn is made for them."""
        count = 0
        for approval in self.waiting(conversation_id):
            if asks_only and not approval.ask:
                continue
            changed = self.db.execute(
                "UPDATE approvals SET status = 'denied', decided_at = ?, decided_by = 'server', answer = 'withdrawn'"
                " WHERE id = ? AND status = 'pending'",
                (now_iso(), approval.id),
            ).rowcount
            if not changed:
                continue
            waiter = self._waiters.get(approval.id)
            if waiter is not None and not waiter.done():
                waiter.set_result("refuse_once")
            self.finish(approval.id, "denied", WITHDRAWN.format(id=approval.id, why=why), told=True)
            self.announce(approval.id)
            count += 1
        return count

    def mark_told(self, ids: builtins.list[int], told: bool = True) -> None:
        self.db.executemany("UPDATE approvals SET told = ? WHERE id = ?", [(int(told), i) for i in ids])

    def followup_soon(self, conversation_id: str) -> None:
        if self.followup is None or conversation_id in self._scheduled:
            return
        self._scheduled.add(conversation_id)
        task = asyncio.ensure_future(self._followup(conversation_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _followup(self, conversation_id: str) -> None:
        await asyncio.sleep(self.followup_delay)
        self._scheduled.discard(conversation_id)
        ended = self.news(conversation_id)
        if not ended or self.followup is None or self.muted(conversation_id):  # a stopped sub agent is not woken by an answer
            return
        self.mark_told([item.id for item in ended])
        try:  # the same resume as in a turn: Clara reads it, no client shows it (Agent.followup)
            await self.followup(conversation_id, resume_message([item.outcome_line() for item in ended]))
        except Exception as error:  # the model is down: Clara is told at the next turn instead
            log.warning("follow-up of %s failed: %s", conversation_id, error)
            self.mark_told([item.id for item in ended], told=False)

    # ------------------------------------------------------------------
    # The clock
    # ------------------------------------------------------------------
    def sweep(self) -> None:
        """Push requests from a chat nobody answered within a minute; expire old ones; drop finished ones."""
        now = utcnow()
        self.db.execute(
            # a question's row stays with its conversation: the line that says it was refused or expired is read from it
            "DELETE FROM approvals WHERE status != 'pending' AND created_at < ? AND (ask = 0 OR conversation_id IS NULL)",
            (iso(now - timedelta(days=KEEP_DAYS)),),
        )
        for row in self.db.all("SELECT * FROM approvals WHERE status = 'pending' AND notified = 0"):
            if parse_iso(row["created_at"]) + timedelta(seconds=self.push_after) <= now:
                self.push(_approval(row))
        for row in self.db.all("SELECT * FROM approvals WHERE status = 'pending' AND expires_at <= ?", (iso(now),)):
            if self.db.execute(
                "UPDATE approvals SET status = 'expired', decided_at = ? WHERE id = ? AND status = 'pending'",
                (iso(now), row["id"]),
            ).rowcount:
                expired = self.get(row["id"])
                assert expired is not None
                waiter = self._waiters.get(expired.id)
                if waiter is not None and not waiter.done():
                    waiter.set_result(None)
                self.finish(expired.id, "expired", "", told=False)
                if expired.action_class not in NOT_PUBLISHED:
                    self._publish("approval_resolved", "Request expired", expired.summary, expired)
                if expired.ask and waiter is None and expired.conversation_id:  # Clara is told now: a run may wait for it
                    self.followup_soon(expired.conversation_id)

    def recover(self) -> int:
        """At start: requests approved but not finished when the server stopped are not run again (they may have been
        done): they are marked failed, with a note saying to check."""
        rows = self.db.all("SELECT id FROM approvals WHERE status = 'approved'")
        for row in rows:
            self.finish(
                row["id"],
                "failed",
                "The server stopped before this finished: it may or may not have been done. "
                "Check before doing it again.",
                told=False,
            )
        return len(rows)

    async def close(self) -> None:
        for future in self._waiters.values():
            if not future.done():
                future.cancel()
        for task in list(self._tasks):
            task.cancel()
        for task in list(self._tasks):
            with contextlib.suppress(BaseException):
                await task
