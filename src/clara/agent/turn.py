"""One turn of conversation, whatever client it comes from.

    find or start the conversation -> choose the model -> wait for the conversation's turn -> build the prompt
    -> stream the model, running tools through the gate -> store the turn -> compact if too long

`Agent.turn()` yields events (dicts), so the same code serves streaming clients (events as they come) and plain ones
(the answer is the `done` event). After `done`, a long conversation is summarised: `compacting`, then `compacted` or
`warning`.

    turn, thinking, token, tool_start, tool, qcm, plan, file, present, tool_requests, approval, retrying, discarded, usage,
    wait, waiting, interjection, done, compacting, compacted, warning

**Client tools** are tools a client describes in its request and runs on its own machine: when the model calls one,
the turn emits `tool_requests` and waits for the client to post the results (only the token that opened the turn may).

**Approvals.** A tool call the gate says to *ask* about is shown as an `approval` event, and returns at once (« Waiting for
permission »). In a chat the turn holds the request as background work (`tools/background.py`): an answer that comes while the
model is busy is given to her in one resume before her next model call, and when her answer ends with a request still open the
turn waits for it (CLARA_APPROVAL_WAIT, `waiting` says what for) and resumes her as soon as it is answered. The resume is a hidden
row: she reads it, no client shows it. Unattended a turn never waits for a card. Either way, what was not allowed was not done, and
the model is told so. A sub agent's task (`delegate`) is background work the same way, in every turn, with no deadline: its report
resumes her (`agent/subagents.py`).

**A message during a wait.** A kept answer (`Runs`) that waits for a sub agent's report, an approval or the answers to
`ask` takes the person's message (`wait` says when it is waiting). The turn reads it at the wait point, never in the
middle of a model call, shows it (`interjection`), answers it with the turn's context, and the same wait goes on: it does not start
again, and an open card or question stays open and is asked again after the answer. The answer may call `stop` (a sub agent that
works), which always asks. The message and its answer are stored in the turn, after the results of the round they interrupted.

**A prompt is never silently truncated.** Before each round the size is estimated; above 95% of the window the older
turns are summarised, then the oldest replayed turns are left out, then the oldest tool outputs of this answer (each
with a `warning`); if it still does not fit, the turn ends with PromptTooLarge. One message above half the window is
refused at once.

**The question is stored when it is sent** (an interactive turn), before the model is asked, and the answer when the turn ends: a
turn that is stopped, fails or is cut by the server's stop keeps its question and ends with a note saying why
(`[This answer was interrupted: …]`), as far as it went, so Clara knows what changed. A server killed outright leaves the
question alone: the next start writes its note (`Conversations.close_unanswered`). An unattended run stores its question and its
answer together when it ends, and nothing when it was cut before it said anything (its own recovery reads that).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
import uuid
import weakref
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING

from .. import offload
from ..folders.tools import TOOL_FOLDERS
from ..knowledge.projects import READ_CHARS_LIMIT
from ..knowledge.tools import ASK, CONVERSATION_FILE_TOOLS, PROJECT_TOOLS, QCM
from ..llm import Choice
from ..memory.conversations import RAN, Conversation, TurnRow, interrupted
from ..panel.forms import CLIENTS as FORM_CLIENTS
from ..textutil import cut
from ..timeutil import zone
from ..tools.base import TurnState
from .compaction import Compaction
from .estimate import CHARS_PER_TOKEN, IMAGE_TOKENS, estimate_prompt_tokens, estimate_tokens
from .goals import WAITING, drive
from .model import Budget, ModelRunner, RoundResult
from .prompt import Persona
from .runs import AlreadyRunning, Runs
from .turn_prompt import TurnPrompt
from .turn_tools import TurnTools
from .turn_types import (
    CUT_IN_TURN,
    IN_TURN_RESULT_KEEP,
    ROUND_SEPARATOR,
    ChatRequest,
    ClientToolTimeout,
    Instructions,
    NoSuchConversation,
    NothingToCompact,
    NothingToTitle,
    PromptTooLarge,
    ServerStopping,
    TurnPlan,
    _asks,
    _Pending,
    _Said,
    log,
    normal_url,
    urls_in,
)
from .turn_waits import TurnWaits

if TYPE_CHECKING:
    from ..services import Services

__all__ = [
    "Agent",
    "ChatRequest",
    "ClientToolTimeout",
    "Instructions",
    "NoSuchConversation",
    "NothingToCompact",
    "NothingToTitle",
    "PromptTooLarge",
    "ServerStopping",
    "TurnPlan",
    "_asks",
    "normal_url",
]

OUTSIDE_TOOL_PREFIXES = (
    "web_",
    "github_",
    "drive_",
    "mail_",
    "moodle_",
    "school_",
)  # tools that only reach outside: not offered when local only
NOT_RUN = "[not run: the answer was interrupted]"
ROUNDS_USED = (
    "(The {} tool rounds an answer may take are used: no tool is offered now. Answer with what you have found, say "
    "what is established and what is still missing, and offer to go on if the person asks.)"
)
MAX_MESSAGE_SHARE = 0.5
READ_SHARE = 0.2
NOTIFIED_REPLY = 200
MODES = ("interactive", "unattended")
WAIT_OVER = "(The wait is over: the results of your calls are above. Go on with what you were doing.)"


@dataclass
class AgentStats:
    turns: int = 0
    active: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0


class Agent(TurnPrompt, TurnTools, TurnWaits, Compaction):
    def __init__(
        self, services: Services, runner: ModelRunner, persona: Persona, clock: Callable[[str], datetime] | None = None
    ):
        self.s = services
        self.runner = runner
        self.persona = persona
        settings = services.settings
        self.settings = settings
        self._clock = clock or (lambda tz: datetime.now(zone(tz)))
        self.stats = AgentStats()
        self.accepting = True
        self._locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()
        self._pending: dict[str, _Pending] = {}
        self._background: set[asyncio.Task] = set()
        self._side_jobs = 0
        # turns that go on when their client leaves (and goals, which are several turns)
        self.runs = Runs(
            self._driven, lambda conversation_id: self.s.events.announce("answer_started", conversation_id=conversation_id)
        )
        # Blocks of the system prompt that connectors add (GitHub, Drive...): each gives text for a turn, or ""
        self.context_blocks: list[Callable[[TurnState], str]] = []
        # Tools offered only when a condition holds for the turn (name -> condition)
        self.tool_conditions: dict[str, Callable[[TurnState], bool]] = {}
        # Text added to a tool's description for the turn (name -> text): the packs `load_pack` may load
        self.tool_notes: dict[str, Callable[[TurnState], str]] = {}
        self.vault_prompt: Callable[[], str] | None = None  # the vault's full prompt block (None: no vault)
        self.vault_closed_block = ""
        self.vault_tools: frozenset[str] = frozenset()
        self.vault_opener = ""
        # conversation id -> limits its later turns keep (an automation run: tainted if an event started it, only its tools), as ChatRequest fields
        self.restrictions: list[Callable[[str], dict]] = []

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self.stats.active > 0 or self._side_jobs > 0 or bool(self._background) or self.runs.active

    def _lock(self, conversation_id: str) -> asyncio.Lock:
        lock = self._locks.get(conversation_id)
        if lock is None:
            lock = self._locks[conversation_id] = asyncio.Lock()
        return lock

    def answering(self, conversation_id: str) -> bool:
        lock = self._locks.get(conversation_id)
        return lock is not None and lock.locked()

    async def drain_background(self) -> None:
        if self._background:
            await asyncio.gather(*self._background, return_exceptions=True)

    def _spawn(self, coroutine) -> None:
        task = asyncio.ensure_future(coroutine)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    def _driven(self, request: ChatRequest, plan: TurnPlan) -> AsyncIterator[dict]:
        return drive(self, request, plan) if request.goal else self.watched_turn(request, plan)

    def start_turn(self, request: ChatRequest) -> None:
        """A turn nobody waits for, run to its end: an edited Discord message asked again. Its answer is shown by the mirror."""
        self._spawn(self._run_to_end(request))

    async def _run_to_end(self, request: ChatRequest) -> None:
        try:
            async for _ in self.turn(request):
                pass
        except Exception:
            log.exception("a turn started by the Discord mirror failed")

    # ------------------------------------------------------------------
    # Checks
    # ------------------------------------------------------------------
    def validate(self, request: ChatRequest) -> None:
        if request.mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        if request.timezone:
            zone(request.timezone)
        names: set[str] = set()
        for schema in request.tools:
            function = schema.get("function") if isinstance(schema, dict) else None
            name = function.get("name") if isinstance(function, dict) else None
            if not isinstance(name, str) or not name:
                raise ValueError("Each client tool needs a function name.")
            if name in names or name in self.s.toolbox.names:
                raise ValueError(f"Tool name used twice, or reserved by the server: {name}")
            names.add(name)

    def _reads_pictures(self, choice: Choice) -> bool | None:
        return self.s.catalog.capabilities(choice.ref).vision

    @staticmethod
    def _read_chars(window: int) -> int:
        return max(2_000, min(READ_CHARS_LIMIT, int(window * CHARS_PER_TOKEN * READ_SHARE)))

    # ------------------------------------------------------------------
    # Planning a turn
    # ------------------------------------------------------------------
    def plan(self, request: ChatRequest) -> TurnPlan:
        """Find or start the conversation, choose the model, and decide the tools offered."""
        self.validate(request)
        conversation: Conversation | None = None
        if request.conversation and self.s.mirror.is_archived(request.conversation):
            # an archived conversation is read, never written: a run that would write in it is recorded as failed
            raise ValueError("This conversation is archived: unarchive it to write in it.")
        if request.conversation:
            conversation = self.s.conversations.get(request.conversation)
            if conversation is None:
                if request.conversation_kind == "schedule":
                    conversation = self.s.conversations.create(
                        request.client,
                        kind="schedule",
                        title=request.title,
                        project_id=request.project,
                        local_only=request.local_only,
                        conversation_id=request.conversation,
                    )
                else:
                    raise NoSuchConversation(f"No conversation {request.conversation}.")
        local_only = conversation.local_only if conversation else request.local_only
        choice = self.s.router.choose(request.model or (conversation.model if conversation else ""), local_only)
        if request.images and self._reads_pictures(choice) is False:
            raise ValueError(
                f"{choice.ref} cannot read pictures: choose another model, or send the message without them."
            )
        new_tokens = (
            estimate_tokens(request.message) + estimate_tokens(request.prefix) + IMAGE_TOKENS * len(request.images)
        )
        if new_tokens > MAX_MESSAGE_SHARE * choice.window:
            raise PromptTooLarge(
                f"This message is too long for the model: about {new_tokens:,} tokens, and at most "
                f"{int(MAX_MESSAGE_SHARE * choice.window):,} fit (the context window is {choice.window:,})."
            )
        if conversation is None and not request.ephemeral and request.store:
            conversation = self.s.conversations.create(
                request.client,
                kind=request.conversation_kind,
                title=request.title,
                project_id=request.project,
                incognito=request.incognito,
                local_only=request.local_only,
                mode=request.conversation_mode,
            )
        if conversation is not None and self.s.packs is not None:
            conversation = self.s.packs.with_mode(
                conversation
            )  # the packs of its mode are on, added to the ones that were
        state = TurnState(
            turn_id=uuid.uuid4().hex,
            conversation_id=conversation.id if conversation else "",
            client=request.client,
            mode=request.mode,
            waits_for_approvals=(
                request.mode == "interactive" and request.wait_for_approvals and self.settings.approval_wait > 0
            ),
            can_ask=(
                request.mode == "interactive"
                and request.wait_for_approvals
                and self.settings.approval_wait > 0
                and (request.client in FORM_CLIENTS or request.can_answer_questions)
            ),
            timezone=request.timezone or self.settings.timezone,
            project_id=conversation.project_id if conversation else None,
            incognito=bool(conversation and conversation.incognito),
            local_only=local_only,
            tainted=request.tainted,
            sub_agent=bool(conversation and conversation.parent_id),
            read_chars=self._read_chars(choice.window),
        )
        if (
            request.folder is not None
            and conversation is not None
            and request.client == "web"
            and state.mode == "interactive"
        ):
            state.folder = self.s.folders.begin(conversation.id, request.folder)
        return TurnPlan(conversation, choice, state, self._hidden(request, conversation, state, choice))

    def _hidden(
        self, request: ChatRequest, conversation: Conversation | None, state: TurnState, choice: Choice
    ) -> set[str]:
        names = self.s.toolbox.names
        if request.ephemeral or request.no_tools:
            return set(names)
        hidden: set[str] = set()
        if state.folder is None:  # a folder on the person's computer is only read when a web chat has opened one
            hidden |= TOOL_FOLDERS
        if state.incognito:
            hidden |= {"remember", "forget", "recall_facts"}
        if state.local_only:  # the gate refuses them anyway; not offering them saves the model a refusal
            hidden |= {name for name in names if name.startswith(OUTSIDE_TOOL_PREFIXES)}
        if request.client not in FORM_CLIENTS:
            hidden.add(QCM)
        # `ask` waits in a chat that can; in an automation's run with the « Ask you » pack it sends the question and stops
        # (its answer may come from a client that cannot wait, and the run may ask again)
        if not state.can_ask and not (
            conversation is not None
            and "ask_person" in conversation.packs
            and self.s.packs.run_of(conversation.id) is not None
        ):
            hidden.add(ASK)
        if conversation is None or not self.s.conversation_files.of(conversation.id):
            hidden |= CONVERSATION_FILE_TOOLS
        if state.project_id is None or self.s.projects.inline(state.project_id, choice.window):
            hidden |= PROJECT_TOOLS
        if self.vault_prompt is None:
            hidden |= self.vault_tools | {self.vault_opener}
        elif conversation is not None and conversation.vault_open:
            hidden.add(self.vault_opener)
        else:
            hidden |= self.vault_tools
        if self.s.packs is not None:
            hidden |= self.s.packs.hidden(conversation)
        for name, condition in self.tool_conditions.items():
            if not condition(state):
                hidden.add(name)
        for client in (
            {request.client, conversation.client} if conversation and conversation.parent_id else {request.client}
        ):
            # a sub agent does not have what is hidden from the client of the conversation that started it
            hidden |= set(self.s.runtime.get("hidden_tools").get(client, []))
        return hidden & set(names)

    def _public_tool(self, name: str | None) -> bool:
        tool = self.s.toolbox.get(name) if name else None
        return tool is not None and tool.public

    # ------------------------------------------------------------------
    # A turn
    # ------------------------------------------------------------------
    async def turn(self, request: ChatRequest, plan: TurnPlan | None = None) -> AsyncIterator[dict]:
        """One turn, for whoever reads it. The one door for every turn that is not already a run, so that the web page
        can follow it too (`Runs.watch`)."""
        if not self.accepting:
            raise ServerStopping("The server is stopping and takes no new question.")
        plan = plan or self.plan(request)
        run = self.runs.watch(request, plan)
        try:
            async with contextlib.aclosing(self.watched_turn(request, plan)) as events:
                async for event in events if run is None else run.tee(events):
                    yield event
        finally:
            if run is not None:
                self.runs.forget(run)

    async def watched_turn(self, request: ChatRequest, plan: TurnPlan) -> AsyncIterator[dict]:
        """A turn inside a run (`Runs.start`, a goal's turns, or `turn` above)."""
        if not self.accepting:
            raise ServerStopping("The server is stopping and takes no new question.")
        self.stats.active += 1
        self.stats.turns += 1
        started = time.monotonic()
        # a resume's follow-up is not followed live (its question is no question): the mirror shows its answer after the one
        # before, at its next sync
        watch = (
            None
            if request.hidden
            else self.s.mirror.watch(request.message, request.ref, request.mirror_thread, request.shown)
        )
        try:
            async with contextlib.aclosing(self._turn(request, plan)) as events:
                async for event in events:
                    if watch is not None:
                        watch.see(event)  # a turn of a mirrored conversation is shown in Discord while it is written
                    if event["type"] == "done":
                        self.stats.prompt_tokens += event["usage"]["prompt_tokens"]
                        self.stats.completion_tokens += event["usage"]["completion_tokens"]
                        self._after_turn(request, plan, event, time.monotonic() - started)
                    yield event
        finally:
            if watch is not None:
                watch.close()
            self.stats.active -= 1

    def _after_turn(self, request: ChatRequest, plan: TurnPlan, done: dict, seconds: float) -> None:
        conversation = plan.conversation
        if conversation is not None and not request.ephemeral and request.store and done.get("message_id"):
            current = self.s.conversations.get(conversation.id)
            if current is not None and not current.title and not current.incognito:
                self._spawn(self._title_quietly(conversation.id))
        threshold = self.settings.notify_long_turn
        if request.quiet or request.ephemeral or not threshold or seconds < threshold:
            return
        reply = cut(" ".join(done["reply"].split()), NOTIFIED_REPLY)
        minutes, rest = divmod(int(seconds), 60)
        took = f"{minutes} min {rest:02d} s" if minutes else f"{rest} s"
        text = f"Clara has finished answering (it took {took})." + (f"\n{reply}" if reply else "")
        try:
            self.s.events.publish(
                "notification", "Answer ready", text, source="server", conversation_id=done.get("conversation")
            )
        except ValueError:
            log.exception("could not publish the long-turn notification")

    @contextlib.asynccontextmanager
    async def _versioning(
        self, request: ChatRequest, conversation_id: str, detached: list[int]
    ) -> AsyncIterator[list[str]]:
        async with self._lock(conversation_id):
            discarded: list[str] = []
            if request.fork_of is not None:
                conversation = self.s.conversations.require(conversation_id)
                question = self.s.conversations.question(conversation_id, request.fork_of)
                if question is None or question.id <= conversation.summary_upto:
                    raise ValueError("That message is no longer there to ask again.")
                ran = self.s.conversations.tools_after(conversation_id, question.id)
                discarded = sorted({name for name in ran if not self.s.toolbox.parallel(name)})
                detached.extend(self.s.conversations.detach_from(conversation_id, question.id))
            try:
                yield discarded
            finally:
                if detached:
                    self.s.conversations.reattach(detached)

    def _offered(self, request: ChatRequest, plan: TurnPlan) -> tuple[list[dict], frozenset[str]]:
        if request.ephemeral or request.no_tools:
            names: frozenset[str] = frozenset()
        else:
            names = frozenset(self.s.toolbox.names - plan.hidden)
        schemas = self.s.toolbox.schemas(names)
        for schema in schemas:  # each schema is a new dict: the tool's own description is not changed
            note = self.tool_notes.get(schema["function"]["name"])
            if note is not None:
                schema["function"]["description"] += note(plan.state)
        return schemas + list(request.tools), names

    async def _turn(self, request: ChatRequest, plan: TurnPlan) -> AsyncIterator[dict]:
        conversation = plan.conversation
        state = plan.state
        choice = plan.choice
        window = choice.window
        stored = conversation is not None and not request.ephemeral and request.store
        if stored and (request.files or "<document" in request.message):
            self.s.conversation_files.save_message(conversation.id, request.client, request.files, request.message)
            plan.hidden -= CONVERSATION_FILE_TOOLS if self.s.conversation_files.of(conversation.id) else set()
        schemas, names = self._offered(request, plan)
        client_tools = {schema["function"]["name"] for schema in request.tools}
        written = "" if request.hidden else request.message if request.trusted_text is None else request.trusted_text
        state.trusted_urls |= urls_in(written)  # addresses you wrote: web_fetch reads them without asking
        state.private.allow(written)  # what you wrote, you may search for (egress.py)
        # what the server said in the conversation of an automation run (the run's message, with its events) is not the person's words
        of_a_run = conversation is not None and (
            bool(conversation.parent_id)  # a sub agent's task is Clara's text, not the person's
            or (self.s.packs is not None and self.s.packs.run_of(conversation.id) is not None)
        )
        if conversation is not None:
            for message in self.s.conversations.history(conversation.id, 30, conversation.summary_upto):
                if message.role == "user":
                    if (of_a_run and message.client == "server") or message.shown.startswith(RAN) or message.hidden:
                        continue  # not your words: the server's, a skill Clara ran with arguments she chose, or a resume
                    state.trusted_urls |= urls_in(message.content)
                    state.private.allow(message.content)
                elif message.role == "tool" and not self._public_tool(message.tool_name):
                    state.private.add(message.content)  # read earlier in this conversation: a query must not repeat it
        yield {
            "type": "turn",
            "id": state.turn_id,
            "conversation": state.conversation_id or None,
            "model": choice.ref,
            "incognito": state.incognito,
            "local_only": state.local_only,
        }
        budget = Budget(self.settings.answer_budget)
        detached: list[int] = []
        lock = self._versioning(request, conversation.id, detached) if stored else _no_versioning()
        async with lock as discarded:
            if discarded:
                yield {"type": "discarded", "tools": discarded}
            question_id: int | None = None
            if stored and request.mode == "interactive":
                # At the send: whatever happens to the answer, the question and the conversation are there. The old version of a
                # question asked again stays off the path: the new one is on it.
                question_id = self.s.conversations.add_question(
                    conversation.id,
                    request.message,
                    prefix=request.prefix,
                    client=request.client,
                    turn_id=state.turn_id,
                    ref=request.ref,
                    shown=request.shown,
                )
                detached.clear()
            latest_outputs: list[dict] = []
            rows: list[TurnRow] = []
            reply_parts: list[str] = []
            tools_used: list[str] = []
            prompt_tokens = completion_tokens = context_tokens = 0
            breakdown: dict = {}
            current = RoundResult()
            round_open = False
            spoke = False
            said = _Said()  # what the answers to messages sent during this round's wait added
            finished = False
            reason = "the connection to the client was lost"
            used = choice
            try:
                if stored and self._history_overflows(conversation.id, state.turn_id):
                    try:
                        before, after = await self._compact_locked(
                            conversation.id,
                            keep=max(1, self.settings.history_turns // 2),
                            choice=choice,
                            without_turn=state.turn_id,
                        )
                        yield {"type": "compacted", "before": before, "after": after}
                    except Exception as error:
                        log.warning("compaction of %s before the turn failed: %s", conversation.id, error)
                        yield {"type": "warning", "message": f"Could not compact the conversation: {error}"}
                    plan = replace(plan, conversation=self.s.conversations.get(conversation.id))
                messages, told = await self.build_messages(request, plan)
                fixed_tokens = estimate_prompt_tokens(messages[:1], schemas)
                round_number = 0  # rounds of calls: what she says with no call, and a resume, take none
                while True:
                    ended = state.background.ended()
                    if ended:  # what ended while the model was busy, or while she waited: one resume
                        async with contextlib.aclosing(self._resume(ended, messages, rows)) as events:
                            async for event in events:
                                yield event
                    # what the tools of the last round, or the actions a resume ran, changed for the next model call
                    for ran in state.skills_run:  # skills she ran: their instructions are messages, not tool results
                        messages.append(Instructions({"role": "user", "content": ran.text}))
                        rows.append(TurnRow("user", ran.text, shown=ran.shown))
                    state.skills_run.clear()
                    if (
                        state.packs_on and conversation
                    ):  # a skill or load_pack switched packs on (or unload_pack off): the tools offered change from the next round
                        state.packs_on.clear()
                        fresh = self.s.conversations.get(conversation.id)
                        plan.hidden = self._hidden(request, fresh, state, choice)
                        schemas, names = self._offered(request, plan)
                        if self.vault_prompt is not None and fresh is not None and fresh.vault_open:
                            messages[0]["content"] = messages[0]["content"].replace(
                                self.vault_closed_block, await offload.run(self.vault_prompt)
                            )
                    if state.pictures:
                        messages.append(self._pictures_message(state.pictures, choice))
                        state.pictures.clear()
                    if (  # she opened the vault (in the last round, or in what a resume ran)
                        self.vault_opener
                        and conversation
                        and self.vault_opener not in plan.hidden
                        and (fresh_conversation := self.s.conversations.get(conversation.id)) is not None
                        and fresh_conversation.vault_open
                    ):
                        plan.hidden = (plan.hidden - self.vault_tools) | {self.vault_opener}
                        schemas, names = self._offered(request, plan)
                        if self.vault_prompt is not None:
                            messages[0]["content"] = messages[0]["content"].replace(
                                self.vault_closed_block, await offload.run(self.vault_prompt)
                            )
                    waiting = state.background.waiting_event()
                    if waiting is not None:
                        yield waiting
                    offer = round_number < self.settings.max_tool_rounds
                    tools = schemas if offer and schemas else None
                    if not offer:  # only reached after a round of calls: the answer is cut short, and says so
                        limit = self.settings.max_tool_rounds
                        messages.append({"role": "user", "content": ROUNDS_USED.format(limit)})
                        yield {
                            "type": "warning",
                            "message": f"Clara used the {limit} tool rounds an answer may take: she answers with what she has.",
                        }
                    async for event in self._fit(request, plan, messages, tools, compact=round_number == 0 and stored):
                        yield event
                    current = RoundResult()
                    round_open = True
                    async with contextlib.aclosing(
                        self._model_round(current, messages, tools, choice, request, state, spoke, budget)
                    ) as events:
                        async for event in events:
                            yield event
                    used = current.used or used
                    prompt_tokens += current.prompt_tokens
                    completion_tokens += current.completion_tokens
                    text = current.text
                    reported = current.prompt_tokens + current.completion_tokens
                    context_tokens = max(reported, estimate_prompt_tokens(messages, tools) + estimate_tokens(text))
                    breakdown = self._breakdown(plan, messages, tools, text, context_tokens, used)
                    yield {
                        "type": "usage",
                        "prompt_tokens": current.prompt_tokens,
                        "completion_tokens": current.completion_tokens,
                        "cached_tokens": current.cached_tokens,
                    }
                    separator = ROUND_SEPARATOR if spoke and text.strip() else ""
                    reply_parts.append(separator + text)
                    spoke = spoke or bool(text.strip())
                    if not (offer and current.calls):
                        if text.strip():
                            rows.append(TurnRow("assistant", text))
                        round_open = False
                        background = state.background
                        if not offer or not (background.watched() or background.ended_any()):
                            break  # nothing to wait for (or no round left): what is still held ends in a follow-up turn
                        if not background.ended_any():  # she is idle and waits: she resumes as soon as one item ends
                            listening = (
                                self._listening(messages, [], [], {}, said, state, request, plan, choice, budget, names)
                                if state.hears
                                else None
                            )
                            async with contextlib.aclosing(self._idle(state, listening)) as events:
                                async for event in events:
                                    yield event
                            if said.rows:
                                messages.extend(said.messages)
                                rows.extend(said.rows)
                                spoke = True
                                said = _Said()
                            if not background.ended_any():
                                break  # it waited as long as it may: « still waiting », as the calls' results say
                        continue
                    calls = current.calls
                    ids = [f"call_{round_number}_{index}" for index in range(len(calls))]
                    call_dicts = [
                        {"function": {"name": c.name, "arguments": c.arguments}}
                        | ({"extra_content": c.extra} if c.extra else {})
                        for c in calls
                    ]
                    assistant = {"role": "assistant", "content": text, "tool_calls": call_dicts}
                    if current.thinking:
                        assistant["thinking"] = current.thinking
                    messages.append(assistant)
                    rows.append(TurnRow("assistant", text, call_dicts, thinking=current.thinking or None))
                    round_open = False
                    tools_used += [call.name for call in calls]
                    results: dict[str, str] = {}
                    listening = (  # only a kept answer is written to while it waits
                        self._listening(
                            messages, ids, calls, results, said, state, request, plan, choice, budget, names
                        )
                        if state.hears
                        else None
                    )
                    async with contextlib.aclosing(
                        self._run_tools(list(zip(ids, calls)), state, client_tools, results, request, names, listening)
                    ) as events:
                        async for event in events:
                            yield event
                    for output in latest_outputs:
                        if len(output["content"]) > IN_TURN_RESULT_KEEP:
                            output["content"] = output["content"][:IN_TURN_RESULT_KEEP] + CUT_IN_TURN
                    latest_outputs = []
                    for call_id, call in zip(ids, calls):
                        output = {"role": "tool", "tool_name": call.name, "content": results[call_id]}
                        messages.append(output)
                        latest_outputs.append(output)
                        rows.append(TurnRow("tool", results[call_id], tool_name=call.name))
                    # the person wrote during the wait: their message and the answer come after the results
                    if said.rows:
                        messages.extend(said.messages)
                        messages.append(Instructions({"role": "user", "content": WAIT_OVER}))
                        rows.extend(said.rows)
                        spoke = True  # what she writes next is a new paragraph after her answer
                        said = _Said()
                    round_number += 1
                if state.background.shown:  # the turn no longer waits: the line goes
                    state.background.shown = []
                    yield {"type": "waiting", "items": []}
                finished = True
            except BaseException as error:
                if isinstance(error, (GeneratorExit, asyncio.CancelledError)):
                    reason = state.stop_reason or reason
                else:
                    reason = str(error) or type(error).__name__
                raise
            finally:
                self.s.approvals.release(state.turn_id)  # requests this turn held and did not take the answer of
                self.s.questions.release(state.turn_id)  # questions it was still waiting for you to answer
                # sub agents stop with a turn that was stopped; a report that ends after a finished one is a follow-up
                await self.s.subagents.let_go(state.conversation_id, state.background.items, stopped=not finished)
                if not finished and stored:
                    if self._keep_interrupted(
                        request,
                        conversation.id,
                        state,
                        rows,
                        current.text if round_open else "",
                        reason,
                        question_id,
                        said.rows,
                    ):
                        detached.clear()
            reply = "".join(reply_parts).strip()
            compact = False
            kept = False
            if question_id is not None:  # a model that said nothing leaves no question without an answer
                self.s.conversations.add_answer(
                    conversation.id,
                    question_id,
                    rows or [TurnRow("assistant", interrupted("the model gave no answer"))],
                    turn_id=state.turn_id,
                )
                kept = True
            elif stored and (reply or rows):  # an unattended run: its question and its answer together, as they end
                question_id = self.s.conversations.add_turn(
                    conversation.id,
                    request.message,
                    rows,
                    prefix=request.prefix,
                    client=request.client,
                    turn_id=state.turn_id,
                    ref=request.ref,
                    shown=request.shown,
                    hidden=request.hidden,
                )
                detached.clear()
                kept = True
            if kept:
                if told:
                    self.s.approvals.mark_told(told)
                self.s.conversations.set_context(conversation.id, context_tokens, breakdown)
                over_window = (
                    bool(self.settings.compact_percent)
                    and 100 * context_tokens / window >= self.settings.compact_percent
                )
                over_tokens = (
                    bool(self.settings.compact_tokens) and context_tokens - fixed_tokens >= self.settings.compact_tokens
                )
                compact = over_window or over_tokens
        yield {
            "type": "done",
            "reply": reply,
            "conversation": state.conversation_id or None,
            "tools": tools_used,
            "files": state.files_written,
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
            "message_id": question_id,
            "versions": self._versions(state.conversation_id, question_id),
            "context": {
                "tokens": context_tokens,
                "window": window,
                "percent": round(100 * context_tokens / window, 1),
                "assumed": self.s.catalog.assumed(choice.ref),
                "breakdown": breakdown | {"changed": False} if kept and breakdown else None,
            },
            "model": used.ref,
            "tainted": state.tainted,
            "seconds": round(budget.spent, 2),  # model time, which a goal counts
        }
        if compact:  # after the answer, which is complete and stored: the summary is a step of its own
            yield {"type": "compacting"}
            try:
                before, after = await self._compact_locked(conversation.id, choice=choice)
                yield {"type": "compacted", "before": before, "after": after}
            except Exception as error:
                log.warning("automatic compaction of %s failed: %s", conversation.id, error)
                yield {"type": "warning", "message": f"Could not compact the conversation: {error}"}

    def _versions(self, conversation_id: str, question_id: int | None) -> list[int]:
        if question_id is None:
            return []
        return self.s.conversations.versions_of(conversation_id, [question_id]).get(question_id, [question_id])

    def _keep_interrupted(
        self,
        request: ChatRequest,
        conversation_id: str,
        state: TurnState,
        rows: list[TurnRow],
        partial: str,
        reason: str,
        question_id: int | None,
        heard: Sequence[TurnRow] = (),
    ) -> bool:
        """Store what an answer cut short had done, ending with its note. An interactive turn stored its question at the send
        (`question_id`): the note follows it, even when nothing was said. An unattended run stores nothing when it said nothing.
        `heard`: the messages the person wrote during the wait that was cut, with their answers; the ones nobody read (in the
        turn's inbox) come last, after the note."""
        if question_id is None and not rows and not partial.strip():
            return False
        rows = list(rows)
        last = next((i for i in range(len(rows) - 1, -1, -1) if rows[i].role == "assistant"), None)
        if last is not None and rows[last].tool_calls:
            answered = sum(1 for row in rows[last + 1 :] if row.role == "tool")
            for call in rows[last].tool_calls[answered:]:
                rows.append(TurnRow("tool", NOT_RUN, tool_name=call["function"]["name"]))
        rows.extend(heard)
        note = interrupted(reason)
        rows.append(TurnRow("assistant", f"{partial.strip()}\n\n{note}" if partial.strip() else note))
        rows.extend(TurnRow("user", text, turn_id=uuid.uuid4().hex) for _, text in state.inbox)
        try:
            if question_id is not None:
                self.s.conversations.add_answer(conversation_id, question_id, rows, turn_id=state.turn_id)
            else:
                self.s.conversations.add_turn(
                    conversation_id,
                    request.message,
                    rows,
                    prefix=request.prefix,
                    client=request.client,
                    turn_id=state.turn_id,
                    ref=request.ref,
                    shown=request.shown,
                    hidden=request.hidden,
                )
        except Exception:
            log.exception("could not store the interrupted turn of %s", conversation_id)
            return False
        return True

    # ------------------------------------------------------------------
    # Turns the server starts by itself
    # ------------------------------------------------------------------
    async def answer(self, request: ChatRequest) -> str:
        """Run a turn to its end and return the reply (announcements, follow-ups, scheduled runs)."""
        reply = ""
        async with contextlib.aclosing(self.turn(request)) as events:
            async for event in events:
                if event["type"] == "done":
                    reply = event["reply"]
        return reply

    async def followup(self, conversation_id: str, message: str) -> None:
        conversation = self.s.conversations.get(conversation_id)
        if conversation is None:
            return
        limits: dict = {}
        for restrict in self.restrictions:
            limits.update(restrict(conversation_id))
        request = ChatRequest(
            message=message,
            client="server",
            conversation=conversation_id,
            mode="unattended",
            kind="followup",
            quiet=True,
            hidden=True,  # the resume of a turn that had ended: Clara reads it, no client shows it
            **limits,
        )
        goal = self.s.goals.get(conversation_id)
        if (
            goal is not None
            and goal.state == "paused"
            and goal.reason == WAITING
            and not self.s.approvals.waiting(conversation_id)
            and await self._resume_goal(replace(request, model=goal.model))
        ):
            return
        await self.answer(request)

    async def _resume_goal(self, request: ChatRequest) -> bool:
        """The goal paused for an approval: this follow-up turn, which tells Clara how it ended, is the goal's next turn, and the
        goal goes on after it (the judge reads it). False: a run is there already, and the goal stays paused."""
        request = replace(request, goal=True)
        plan = self.plan(request)
        failed: list[Exception] = []

        def fail(error: Exception) -> dict:
            failed.append(error)
            return {"type": "error", "message": str(error)}

        self.s.goals.set_state(request.conversation or "", "active", "")
        try:
            run = self.runs.start(request, plan, fail)
        except AlreadyRunning:
            self.s.goals.set_state(request.conversation or "", "paused", WAITING)
            return False
        await asyncio.wait({run.task})  # type: ignore[arg-type]
        if failed:  # the model is down: Clara is told at her next turn instead (Approvals._followup)
            raise failed[0]
        return True


@contextlib.asynccontextmanager
async def _no_versioning() -> AsyncIterator[list[str]]:
    yield []
