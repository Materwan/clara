"""Tools the model can call, and the one door they all go through.

A tool is a function `(context, **arguments) -> str` (or `async def`) plus a `describe(context, arguments) -> Action`
that says, before anything runs, what the call would touch. `Toolbox.call` asks the gate about that action:

    allow   it runs, and the audit log says how it ended
    refuse  it does not run; the model is told, and told not to work around it
    ask     an approval request is made; the turn either waits for your answer (a chat) or goes on without it
            (unattended), and the model is told it was NOT done

A tool that was not offered in this turn is not run, whatever the model asks. Whatever goes wrong inside a tool comes
back as text for the model to read, never as a crash of the turn. A tool whose request must show what it found by asking the
network (`feed_follow`) has a `prepare`, awaited before `describe` (which is not async), and the gate does not decide before it
runs: so it must look only where the gate would allow the same look.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from ..egress import PrivateText
from ..gate.actions import FOR_A_CONVERSATION, Action, Decision, Situation
from ..gate.approvals import SUMMARY_FULL
from ..gate.engine import Audit, Gate, args_digest
from ..gate.outside import plain
from .background import Background

if TYPE_CHECKING:
    from ..folders.tools import FolderGrant
    from ..gate.allowances import Allowances
    from ..gate.approvals import Approval, Approvals
    from ..gate.grants import Grants
    from ..knowledge.attachments import Image
    from ..services import Services
    from ..skills.store import Expansion

log = logging.getLogger(__name__)


class ToolError(ValueError):
    """A problem the model should read and can fix (a bad argument, a missing file)."""


# Tools that work only with a person or a conversation open: nothing is there when a booked call is run (packs/deferred.py),
# and `ask` cannot propose one either (Toolbox.propose)
BOOKED_NEVER = {
    "deferred_book": "a booked call cannot book calls",
    "deferred_list": "it reads the booked calls now",
    "deferred_cancel": "it works on the booked calls now",
    "ask": "it needs the person to answer",
    "qcm": "it needs the person in front of the page",
    "finish_run": "it ends a scheduled run",
    "open_second_brain": "it opens the vault in a conversation",
    "load_pack": "it changes the tools of a chat's turn",
    "unload_pack": "it changes the tools of a chat's turn",
    "present": "it hands a card to the person in the conversation, and nobody is there to see it",
    "discord_say": "it speaks in the thread of a conversation",
    "discord_thread": "it works on the thread of a conversation",
    "discord_forget": "only an approved request runs it",
    "feed_follow": "its request shows the feed as it is when you read it, and a booked call asks nothing more",
    "plan_set": "it works on a conversation's plan, and no conversation is open when a booked call runs",
    "plan_update": "it works on a conversation's plan, and no conversation is open when a booked call runs",
    "skill_run": "its instructions are a message of the conversation it runs in, and nobody is there when a booked call runs",
    "delegate": "its report goes to a conversation that waits for it, and nobody is there when a booked call runs",
    "stop": "it stops a sub agent that works for a conversation waiting on it, and a booked call has none",
}
ASK_SHOWN = 24_000  # characters of the arguments a proposed call may have: the card shows them whole


@dataclass
class TurnState:
    """What every tool call of one turn shares."""

    turn_id: str
    conversation_id: str
    client: str
    mode: str = "interactive"  # or unattended
    waits_for_approvals: bool = False  # the turn holds the requests it asks for until they are answered
    can_ask: bool = False  # the turn can stop to ask the person questions (ask) and wait for the answers
    timezone: str = "UTC"
    project_id: int | None = None
    incognito: bool = False
    local_only: bool = False
    tainted: bool = False
    mode_name: str | None = None  # the name of the conversation's mode, read again at each call (Toolbox.call)
    sub_agent: bool = False  # a sub agent's conversation: its requests say so (the card, the audit log); its mode decides
    read_chars: int = 20_000
    trusted_urls: set[str] = field(default_factory=set)
    # what the turn read from private sources and what the person wrote: a search query that repeats the first asks (egress.py)
    private: PrivateText = field(default_factory=PrivateText)
    counts: dict[str, int] = field(default_factory=dict)
    pictures: list[Image] = field(default_factory=list)
    # skills Clara ran this turn (`skill_run`): the turn puts their instructions in the conversation as messages after the round's
    # tool results, and offers the tools of the packs a skill switched on from its next round
    skills_run: list[Expansion] = field(default_factory=list)
    packs_on: list[str] = field(default_factory=list)
    files_written: list[dict] = field(default_factory=list)  # workspace notes changed this turn (chat cards)
    stop_reason: str = ""  # who cut the turn short, for the note stored with what it had said ("" : the client left)
    folder: FolderGrant | None = None  # the folder open on the person's computer in this web chat (folder tools)
    # Messages the person sends while the turn waits (a sub agent's report, an approval, the answers to `ask`): the turn reads
    # them at its wait point (`Agent._wait`). `hears` is set by `Runs.start` for a kept answer, the only turn a page can write to;
    # `waits` counts the waits in progress, and a message is taken only while it is above 0; `wake` is what the wait sleeps on.
    hears: bool = False
    waits: int = 0
    inbox: list[tuple[str, str]] = field(default_factory=list)  # (the page's ref for the message, its text)
    wake: asyncio.Future | None = None
    background: Background = field(default_factory=Background)  # what the turn waits for: it resumes when one ends

    @property
    def situation(self) -> Situation:
        return Situation(self.mode, self.tainted, self.local_only, self.mode_name, self.sub_agent)


@dataclass
class ToolContext:
    services: Services
    turn: TurnState
    events: list[dict] = field(default_factory=list)  # for the client, sent after the call's result (a form, a card)
    asks: list = field(default_factory=list)  # questions the call put to the person: the turn waits for their answers
    proposed: CallResult | None = None  # `ask` with an action: the request made, which is what the call comes back as
    offered: frozenset[str] | None = (
        None  # the tools this turn offers (Toolbox.call sets it; None: no turn is behind this)
    )
    looked: dict[str, Any] = field(
        default_factory=dict
    )  # what a tool's `prepare` found, for its `describe` to put in the request

    def taint(self, source: str) -> None:
        """This call brought in untrusted content that the name of its tool does not say (a marked file of the workspace, a
        script that used the network): the turn is tainted, and so are all the later turns of the conversation."""
        self.turn.tainted = True
        if self.turn.conversation_id:
            self.services.conversations.taint(self.turn.conversation_id, source)


Describe = Callable[[ToolContext, dict], Action]


@dataclass(frozen=True)
class Remote:
    """A tool the person's browser runs. The gate decides as for any tool; then the call goes to the page, and its answer
    comes back to `after`. `before` gives the text to answer with instead (why the call must not be sent), or None.
    `after` returns what the model reads; it raises ToolError when the answer is an error."""

    before: Callable[[ToolContext, dict], str | None]
    after: Callable[[ToolContext, dict, str], str]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    function: Callable[..., str | Awaitable[str]]
    describe: Describe
    parameters: dict[str, dict] = field(default_factory=dict)
    required: tuple[str, ...] = ()
    parallel: bool = False  # only reads: several calls of such tools in one round run at the same time
    taints: bool = False  # it brings untrusted content into the turn (a web page, an issue, a fetched file)
    public: bool = False  # what it returns is public (the web): a search query may repeat it; the rest is private text
    remote: Remote | None = None  # run by the person's browser, not here (`function` is then never called)
    # Looks something up before the gate is asked, because `describe` is not async: Toolbox.call awaits it first, so the request can
    # show what the call would act on (a feed and its latest titles). Whatever it needs the gate to approve first, it asks itself.
    prepare: Callable[[ToolContext, dict], Awaitable[None]] | None = None
    # The words of a call in a tool line, declared with the tool: Discord's (the mirror), and the web's
    # (icon, what she did, the argument that says what about), served by GET /v1/tools.
    label: str = ""
    note: tuple[str, ...] = ()

    @property
    def classes(self) -> tuple[str, ...]:
        """The action classes the tool's calls can have (what its describe function declared; () if it declared none)."""
        return tuple(getattr(self.describe, "classes", ()))

    @property
    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": {"type": "object", "properties": self.parameters, "required": list(self.required)},
            },
        }


def acts_as(*classes: str) -> Callable[[Callable], Callable]:
    """Name the action classes a describe function can answer with, for the Modes page (a verdict is given per class). The
    gate itself only ever looks at the class of the call."""

    def mark(function: Callable) -> Callable:
        function.classes = classes  # type: ignore[attr-defined]
        return function

    return mark


def fixed(
    klass: str, level: str, target: str | Callable[[ToolContext, dict], str], summary: str | Callable[[dict], str]
) -> Describe:
    """A describe function for tools whose class and level do not depend on their arguments."""

    def describe(context: ToolContext, arguments: dict) -> Action:
        where = target(context, arguments) if callable(target) else target
        said = summary(arguments) if callable(summary) else summary
        return Action("", level, klass, (where,) if where else (), said)

    describe.classes = (klass,)  # type: ignore[attr-defined]
    return describe


@dataclass(frozen=True)
class Dispatch:
    """A call the page runs: what it was (for the audit), and the call to settle when the page's answer is in."""

    tool: Tool
    context: ToolContext
    arguments: dict
    action: Action
    decision: Decision
    digest: str
    situation: Situation
    detail: str = ""


@dataclass(frozen=True)
class CallResult:
    text: str
    approval: Approval | None = None  # an approval request was made: the action did NOT run
    ran: bool = False
    grant: int = 0  # an Approve all next grant allowed it (its number)
    dispatch: Dispatch | None = None  # allowed, and run by the person's browser: the turn sends it and settles it


TOO_LONG = (
    "Not done: this call needs the person's permission, and its request would be {size:,} characters, more than the "
    "{limit:,} a request shows whole. Make it shorter (a shorter text, or several smaller calls)."
)
REFUSED = (
    "Refused: {reason}. Do not try to do this another way; if you need it, tell the person what and why, and they "
    "can change the mode of this conversation."
)


class Toolbox:
    def __init__(self, tools: list[Tool], gate: Gate, audit: Audit):
        self._tools = {tool.name: tool for tool in tools}
        self.gate = gate
        self.audit = audit
        self.approvals: Approvals | None = None  # set once built (it runs approved calls through this toolbox)
        self.grants: Grants | None = None  # the Approve all next buttons that are on
        self.allowances: Allowances | None = None  # « Allow for this conversation » on a card (FOR_A_CONVERSATION)

    @property
    def names(self) -> frozenset[str]:
        return frozenset(self._tools)

    def add(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"A tool named {tool.name} exists already.")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def parallel(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool is not None and tool.parallel

    def is_remote(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool is not None and tool.remote is not None

    def schemas(self, names: set[str] | frozenset[str]) -> list[dict]:
        return [tool.schema for name, tool in self._tools.items() if name in names]

    def action(self, name: str, context: ToolContext, arguments: dict) -> Action:
        """What a call would do, named after its tool whatever the describe function said."""
        return replace(self._tools[name].describe(context, arguments), tool=name)

    async def call(
        self, name: str, context: ToolContext, arguments: dict, offered: frozenset[str] | set[str]
    ) -> CallResult:
        """One call of the model: described, decided by the gate, then run, refused, or held for your answer."""
        tool = self._tools.get(name)
        if tool is None or name not in offered:
            return CallResult(f"Unknown tool: {name}.")
        if not isinstance(arguments, dict):
            return CallResult("Error: the arguments must be an object.")
        context.offered = frozenset(offered)
        try:
            if tool.prepare is not None:
                await tool.prepare(context, arguments)
            action = self.action(name, context, arguments)
        except (ToolError, ValueError, TypeError) as error:
            return CallResult(f"Error: {error}")
        # the mode is read at each call: changing it in the middle of a turn takes effect at the next tool
        context.turn.mode_name = self.gate.modes.resolve(context.turn.conversation_id)
        situation = context.turn.situation
        decision = self.gate.decide(action, situation)
        digest = args_digest(arguments)
        common = {"conversation_id": context.turn.conversation_id, "turn_id": context.turn.turn_id}
        if decision.effect == "refuse":
            self.audit.record(action, situation, digest, decision, "floor" if decision.floor else "refused", **common)
            return CallResult(REFUSED.format(reason=decision.reason))
        granted = None
        detail = ""
        if (
            decision.effect == "ask"
            and self.allowances is not None
            and action.klass in FOR_A_CONVERSATION
            and self.allowances.covers(context.turn.conversation_id, name, action.target)
        ):
            decision, detail = Decision("allow", "allowed for this conversation"), "allowed for this conversation"
        if decision.effect == "ask" and self.grants is not None and not self.gate.secret_raise(action):
            granted = self.grants.cover(action, situation, context.turn.conversation_id, context.turn.client)
            if granted is not None:
                decision, detail = self.grants.decision(granted), self.grants.detail(granted)
        if decision.effect == "ask" and granted is None:
            if self.approvals is None:
                self.audit.record(
                    action, situation, digest, decision, "refused", detail="no approval service", **common
                )
                return CallResult(REFUSED.format(reason="it needs your approval and approvals are not available"))
            limit = SUMMARY_FULL.get(action.klass)
            if limit is not None and len(action.summary) > limit:  # a request shows the whole call, or it is not made
                self.audit.record(action, situation, digest, decision, "refused", detail="too long to show", **common)
                return CallResult(TOO_LONG.format(size=len(action.summary), limit=limit))
            approval = self.approvals.create(action, situation, context, arguments, decision)
            self.audit.record(action, situation, digest, decision, "asked", approval_id=approval.id, **common)
            return CallResult(self.approvals.waiting_text(approval), approval=approval)
        if tool.remote is not None:
            return self._dispatch(tool, context, arguments, action, decision, digest, situation, detail)
        text, ok = await self.run(tool, context, arguments)
        self.audit.record(action, situation, digest, decision, "ran" if ok else "failed", detail=detail, **common)
        if tool.taints:  # a failure too: its text can come from outside (a redirect, a server's error)
            context.turn.tainted = True
        return context.proposed or CallResult(text, ran=True, grant=granted.id if granted else 0)

    async def propose(self, name: str, context: ToolContext, arguments: dict, message: str) -> CallResult:
        """A call `ask` puts to the person as a question: frozen and held as a request whatever the mode would let it do
        alone (no grant and no allowance answers it), and refused if the floor or the mode refuses it. Accepted, it runs
        like any approved request, once (Approvals)."""
        tool = self._tools.get(name)
        if tool is None or context.offered is None or name not in context.offered:
            raise ToolError(f"Unknown tool: {name}. An ask can only propose a tool you are offered now.")
        if name in BOOKED_NEVER or tool.remote is not None:
            raise ToolError(f"{name} cannot be proposed in an ask: call it yourself.")
        if self.approvals is None:
            raise ToolError("Approvals are not available.")
        size = len(json.dumps(arguments, ensure_ascii=False))
        if size > ASK_SHOWN:
            raise ToolError(TOO_LONG.format(size=size, limit=ASK_SHOWN))
        if tool.prepare is not None:
            await tool.prepare(context, arguments)
        action = self.action(name, context, arguments)
        situation = context.turn.situation
        decision = self.gate.decide(action, situation)
        digest = args_digest(arguments)
        common = {"conversation_id": context.turn.conversation_id, "turn_id": context.turn.turn_id}
        if decision.effect == "refuse":
            self.audit.record(action, situation, digest, decision, "floor" if decision.floor else "refused", **common)
            return CallResult(REFUSED.format(reason=decision.reason))
        limit = SUMMARY_FULL.get(action.klass)
        if limit is not None and len(action.summary) > limit:
            raise ToolError(TOO_LONG.format(size=len(action.summary), limit=limit))
        if decision.effect == "allow":  # the reason on the card is the gate's: say why one that would run alone is asked
            decision = replace(decision, reason=f"Clara asks before doing it ({decision.reason})")
        approval = self.approvals.create(
            action, situation, context, arguments, decision, ask=True, message=message
        )
        self.audit.record(action, situation, digest, decision, "asked", approval_id=approval.id, **common)
        return CallResult(self.approvals.waiting_text(approval), approval=approval)

    def dispatch_approved(self, name: str, context: ToolContext, arguments: dict, approval_id: int) -> CallResult:
        """A remote call you allowed on its card: the floor is checked again, then it goes to the page like any other."""
        tool = self._tools[name]
        try:
            action = self.action(name, context, arguments)
        except (ToolError, ValueError, TypeError) as error:
            return CallResult(f"Error: {error}")
        context.turn.mode_name = self.gate.modes.resolve(context.turn.conversation_id)
        situation = context.turn.situation
        decision = self.gate.decide(action, situation, approved=True)
        if decision.floor or decision.effect == "refuse":
            return CallResult(REFUSED.format(reason=decision.reason))
        detail = f"allowed on request #{approval_id}"
        return self._dispatch(tool, context, arguments, action, decision, args_digest(arguments), situation, detail)

    def _dispatch(
        self,
        tool: Tool,
        context: ToolContext,
        arguments: dict,
        action: Action,
        decision: Decision,
        digest: str,
        situation: Situation,
        detail: str,
    ) -> CallResult:
        """Allowed and run by the page: the server first says why the call must not be sent, if it must not."""
        common = {"conversation_id": context.turn.conversation_id, "turn_id": context.turn.turn_id}
        try:
            problem = tool.remote.before(context, arguments)
        except (ToolError, ValueError, TypeError) as error:
            problem = f"Error: {error}"
        if problem is not None:
            self.audit.record(action, situation, digest, decision, "failed", detail=problem, **common)
            return CallResult(problem)
        dispatch = Dispatch(tool, context, arguments, action, decision, digest, situation, detail)
        return CallResult("", dispatch=dispatch)

    def settle(self, dispatch: Dispatch, answer: str) -> tuple[str, bool]:
        """The page answered a call the server sent: what the model reads, and whether it worked (audited, and tainting)."""
        tool, context = dispatch.tool, dispatch.context
        common = {"conversation_id": context.turn.conversation_id, "turn_id": context.turn.turn_id}
        try:
            text, ok = tool.remote.after(context, dispatch.arguments, answer), True
            context.turn.private.add(text)
        except (ToolError, ValueError, TypeError) as error:
            text, ok = f"Error: {error}", False
        except Exception as error:  # the page's answer is untrusted: a crash is text for the model, and a log line
            log.exception("the answer of tool %s could not be settled", tool.name)
            text, ok = f"Error: the tool failed ({type(error).__name__}).", False
        status = "ran" if ok else "failed"
        self.audit.record(
            dispatch.action,
            dispatch.situation,
            dispatch.digest,
            dispatch.decision,
            status,
            detail=dispatch.detail,
            **common,
        )
        if tool.taints:
            context.turn.tainted = True
        return text, ok

    async def execute(self, name: str, context: ToolContext, arguments: dict) -> tuple[str, bool]:
        """Run a call you approved, exactly as it was asked. The floor is checked again (it never bends)."""
        tool = self._tools.get(name)
        if tool is None:
            return f"Error: the tool {name} no longer exists.", False
        if tool.remote is not None:  # it runs in the person's browser, while the chat is open: nothing to run here
            return "Error: this runs on your computer while the conversation is open: ask again then.", False
        try:
            action = self.action(name, context, arguments)
        except (ToolError, ValueError, TypeError) as error:
            return f"Error: {error}", False
        context.turn.mode_name = self.gate.modes.resolve(context.turn.conversation_id)
        decision = self.gate.decide(action, context.turn.situation, approved=True)
        if decision.effect == "refuse":  # the floor, or a mode that refuses it now: an answer does not undo either
            return REFUSED.format(reason=decision.reason), False
        text, ok = await self.run(tool, context, arguments)
        if tool.taints:  # kept on the conversation: no stored message names a call run after its turn
            context.taint(f"approved {name}")
        return text, ok

    async def call_booked(
        self, name: str, context: ToolContext, arguments: dict, summary: str
    ) -> tuple[str, str, Approval | None]:
        """A call booked for later, now due, with nobody in the conversation: (how it ended, what it says, the request made).

        You allowed this exact call and its date when it was booked, so the mode's approve and ask and the secret check have
        nothing more to say. What still can stop it: the floor, the local-only rule, a mode that now refuses it, and a call
        that now says something else than what you read (`summary`). The endings are done, failed and refused."""
        tool = self._tools.get(name)
        if tool is None:
            return "failed", f"Error: the tool {name} no longer exists.", None
        if tool.remote is not None:
            return (
                "failed",
                "Error: this runs on your computer while a conversation is open: it cannot run alone.",
                None,
            )
        try:
            action = self.action(name, context, arguments)
        except (ToolError, ValueError, TypeError) as error:
            return "failed", f"Error: {error}", None
        context.turn.mode_name = self.gate.modes.resolve(context.turn.conversation_id)
        situation = context.turn.situation
        digest = args_digest(arguments)
        common = {"conversation_id": context.turn.conversation_id, "turn_id": context.turn.turn_id}
        # not the subject or the file name a request shows: the memory of them is lost with a restart, the call is the same
        if plain(action.summary) != plain(summary):
            decision = Decision("refuse", "what the call would do changed since you read it")
            self.audit.record(action, situation, digest, decision, "refused", **common)
            return (
                "refused",
                "Not run: what this call would do is not what you allowed. "
                f"You read: {summary[:400]} Now it would: {action.summary[:400]} Book it again if you still want it.",
                None,
            )
        decision = self.gate.decide(action, situation, approved=True)
        if decision.effect == "refuse":
            self.audit.record(action, situation, digest, decision, "refused", **common)
            return "refused", f"Not run: {decision.reason}.", None
        text, ok = await self.run(tool, context, arguments)
        self.audit.record(
            action, situation, digest, decision, "ran" if ok else "failed", detail="booked call", **common
        )
        return ("done" if ok else "failed"), text, None

    @staticmethod
    async def run(tool: Tool, context: ToolContext, arguments: dict) -> tuple[str, bool]:
        try:
            if inspect.iscoroutinefunction(tool.function):
                text = await tool.function(context, **arguments)
            else:
                result = tool.function(context, **arguments)
                text = await result if inspect.isawaitable(result) else result
            text = str(text)
            if not tool.public:
                context.turn.private.add(text)
            return text, True
        except (ToolError, ValueError, TypeError) as error:
            return f"Error: {error}", False
        except Exception as error:  # a crash is text for the model, and a line in the server log
            log.exception("tool %s crashed", tool.name)
            return f"Error: the tool failed ({type(error).__name__}).", False


# ----------------------------------------------------------------------
# Small helpers for tools
# ----------------------------------------------------------------------
def whole_number(value: Any, problem: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ToolError(problem) from None


def optional_number(value: Any, name: str) -> int | None:
    return None if value is None or value == "" else whole_number(value, f"{name} must be a whole number.")


def flag(value: Any) -> bool:
    return value is True or str(value).lower() == "true"


def texts(value: Any, problem: str = "expected a list of texts") -> list[str]:
    """The model may send a list, a single text or a comma-separated one."""
    if value is None or value == "":
        return []
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ToolError(problem)
