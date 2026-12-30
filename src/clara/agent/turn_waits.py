"""What a turn waits for: client tools, approvals, questions, and messages sent meanwhile. Part of `Agent` (turn.py)."""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Callable
from functools import partial

from ..gate.approvals import DENIED, resume_message
from ..gate.outside import one_line
from ..llm import Choice, ToolCall
from ..memory.conversations import TurnRow
from ..panel import asks
from ..tools.background import Waited
from ..tools.base import CallResult, ToolContext, TurnState
from .model import Budget, RoundResult
from .turn_types import (
    Aside,
    ChatRequest,
    ClientToolTimeout,
    Instructions,
    TurnPlan,
    _Pending,
    _Said,
    log,
    urls_in,
)

STOP = "stop"  # the tool that stops a sub agent: offered only to the answer to a message sent during a wait
ASIDE_ROUNDS = 2  # model rounds of that answer: the first may call `stop`, the second says what came of it
STILL_WAITING = "[This call has not ended: you are still waiting for its result, which comes when the wait is over.]"


class TurnWaits:
    # ------------------------------------------------------------------
    # Client tools
    # ------------------------------------------------------------------
    def submit_results(self, turn_id: str, token_id: int | None, results: dict[str, str]) -> None:
        pending = self._pending.get(turn_id)
        if pending is None or pending.token_id != token_id or pending.future.done():
            raise KeyError(turn_id)
        if set(results) != pending.expected:
            raise ValueError(f"Expected results for exactly: {', '.join(sorted(pending.expected))}")
        pending.future.set_result(results)

    async def _wait_for_client(self, turn_id: str) -> dict[str, str]:
        pending = self._pending[turn_id]
        try:
            return await asyncio.wait_for(pending.future, self.settings.client_tool_timeout)
        except TimeoutError:
            raise ClientToolTimeout("The client did not return its tool results in time.") from None
        finally:
            self._pending.pop(turn_id, None)

    async def _idle(self, state: TurnState, aside: Aside | None) -> AsyncIterator[dict]:
        """Her answer ended and the turn waits for its background work: until one item ends, or the deadlines of all pass. A message
        the person writes meanwhile is read and answered, and the open cards are asked again after it."""
        approvals = [int(item.id) for item in state.background.watched() if item.kind == "approval"]
        work = asyncio.ensure_future(state.background.next_end())  # a `stop` card asked in an answer is waited for too
        async with contextlib.aclosing(self._wait(state, work, aside, partial(self._reasked, approvals))) as waited:
            async for event in waited:
                yield event

    async def _resume(self, ended: list[Waited], messages: list[dict], rows: list[TurnRow]) -> AsyncIterator[dict]:
        """Resume Clara on what ended: each source settles its item and says how it ended, and the lines make one hidden message, in
        her prompt now and in the conversation's next turns, shown by no client."""
        lines: list[str] = []
        for item in ended:
            async with contextlib.aclosing(item.settle(item.future.result(), lines)) as events:
                async for event in events:
                    yield event
        text = resume_message(lines)
        messages.append(Instructions({"role": "user", "content": text}))
        rows.append(TurnRow("user", text, hidden=True))

    async def _settle_approval(
        self,
        call_id: str,
        call: ToolCall,
        context: ToolContext,
        request: ChatRequest,
        approval_id: int,
        answer: str | None,
        lines: list[str],
    ) -> AsyncIterator[dict]:
        """A request the turn held was answered: run the action as it was frozen (allowed), or settle it (refused; None: it expired).
        The clients hear how it ended (the tag on the call that asked), and Clara reads its whole result in the resume."""
        approvals = self.s.approvals
        toolbox = self.s.toolbox
        approvals.taken(approval_id)  # before any await: the turn's `release` must not run it a second time
        frozen = approvals.get(approval_id)  # what was asked: for `ask`, not the call that asked
        if answer is None:  # expired while held: the sweep settled it
            approvals.mark_told([approval_id])
        elif not answer.startswith("allow"):
            approvals.finish(approval_id, "denied", DENIED.format(id=approval_id), told=True)
        elif toolbox.is_remote(call.name):  # the person's browser runs a folder call
            found = toolbox.dispatch_approved(call.name, context, call.arguments, approval_id)
            if found.dispatch is None:
                approvals.finish(approval_id, "failed", found.text, told=True)
            else:
                turn_id = context.turn.turn_id
                self._pending[turn_id] = _Pending(
                    request.token_id, frozenset({call_id}), asyncio.get_running_loop().create_future()
                )
                try:
                    yield {
                        "type": "tool_requests",
                        "turn": turn_id,
                        "calls": [{"id": call_id, "name": call.name, "arguments": call.arguments}],
                    }
                    answered = await self._wait_for_client(turn_id)
                except Exception:
                    approvals.finish(approval_id, "failed", "the folder did not answer in time", told=True)
                    raise
                finally:
                    self._pending.pop(turn_id, None)
                text, ok = toolbox.settle(found.dispatch, answered[call_id])
                approvals.finish(approval_id, "done" if ok else "failed", text, told=True)
                for extra in found.dispatch.context.events:
                    yield extra
        else:
            text, ok = await toolbox.execute(frozen.tool, context, frozen.arguments)
            approvals.finish(approval_id, "done" if ok else "failed", text, told=True)
            for extra in context.events:
                yield extra
        settled = approvals.announce(approval_id)
        lines.append(settled.outcome_line(len(settled.result)))

    async def _ask(
        self,
        call_id: str,
        call: ToolCall,
        outcome: CallResult,
        context: ToolContext,
        results: dict[str, str],
        aside: Aside | None = None,
    ) -> AsyncIterator[dict]:
        """Show the questions of an `ask` call with questions, wait for the answers (as long as an approval is waited for),
        and make them the result of the call."""
        pending = context.asks[0]
        yield {"type": "questions", "ask": pending.describe()}
        work = asyncio.ensure_future(self.s.questions.wait(pending, self.settings.approval_wait))
        async with contextlib.aclosing(
            self._wait(context.turn, work, aside, partial(self._reasked_questions, pending))
        ) as waited:
            async for event in waited:
                yield event
        reply = work.result()
        declined = reply is not None and bool(reply.get("declined"))
        if reply is None:
            text = asks.TIMED_OUT
        elif declined:
            text = asks.DECLINED
        else:
            text = asks.format_replies(pending.ask, reply["answers"])
        results[call_id] = text
        yield {"type": "questions_done", "id": pending.id, "declined": declined, "timed_out": reply is None}
        yield self._tool_event(call, text, outcome)

    # ------------------------------------------------------------------
    # A message during a wait
    # ------------------------------------------------------------------
    async def _wait(
        self, state: TurnState, work: asyncio.Future, aside: Aside | None, again: Callable[[], list[dict]] | None = None
    ) -> AsyncIterator[dict]:
        """Wait until `work` is done (the caller then reads its result). With `aside` this is a wait the person may break into: a
        message sent meanwhile is read at once, answered by `aside`, and the same `work` goes on (`again`: what the answer leaves
        open, said to the person once more). The wait takes a message only until the instant it ends: no `await` lies between
        the last look at the inbox and `waits` going down."""
        if aside is None:
            await work
            return
        state.waits += 1
        yield {"type": "wait", "on": True}
        try:
            while True:
                if state.inbox:
                    ref, text = state.inbox.pop(0)
                    try:
                        async with contextlib.aclosing(aside(ref, text)) as events:
                            async for event in events:
                                yield event
                    except Exception as error:  # the message is kept; the wait goes on
                        log.warning("the answer to a message sent during a wait failed: %s", error)
                        yield {
                            "type": "warning",
                            "message": f"Clara could not answer your message while she waited: {error}",
                        }
                    for event in again() if again else ():
                        yield event
                elif work.done():
                    break
                else:
                    state.wake = asyncio.get_running_loop().create_future()
                    try:
                        await asyncio.wait({work, state.wake}, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        state.wake = None
        finally:
            state.waits -= 1
            if not work.done():  # the turn was stopped
                work.cancel()
                await asyncio.gather(work, return_exceptions=True)
        yield {"type": "wait", "on": False}

    def _reasked(self, approval_ids: list[int]) -> list[dict]:
        """The cards still open after an answer to the person's message: they are asked again."""
        found = (self.s.approvals.get(approval_id) for approval_id in approval_ids)
        return [
            {"type": "approval", "approval": item.describe()} for item in found if item and item.status == "pending"
        ]

    @staticmethod
    def _reasked_questions(pending) -> list[dict]:
        return [] if pending.future.done() else [{"type": "questions", "ask": pending.describe()}]

    def _listening(
        self,
        messages: list[dict],
        ids: list[str],
        calls: list[ToolCall],
        results: dict[str, str],
        said: _Said,
        state: TurnState,
        request: ChatRequest,
        plan: TurnPlan,
        choice: Choice,
        budget: Budget,
        names: frozenset[str],
    ) -> Aside:
        """How the person's messages are answered while this round waits: the prompt so far, the calls of the round that have no
        result yet standing in as « not ended », and what earlier messages of the same wait were answered."""

        def aside(ref: str, text: str) -> AsyncIterator[dict]:
            standing = [
                {"role": "tool", "tool_name": call.name, "content": results.get(call_id, STILL_WAITING)}
                for call_id, call in zip(ids, calls)
            ]
            view = [*messages, *standing, *said.messages]
            return self._aside(ref, text, view, said, state, request, plan, choice, budget, bool(names))

        return aside

    def _wait_note(self, state: TurnState) -> str:
        """What the answer to a message sent during a wait is told about the wait."""
        conversation = state.conversation_id
        lines = [
            "(The person wrote this while you wait for something. Answer it now, with what the conversation shows. Your wait goes "
            "on after your answer: do not start it again.)"
        ]
        working = self.s.subagents.working(conversation)
        if working:
            lines.append(
                "Sub agents working now: "
                + "; ".join(f"{id} “{one_line(title, 60)}”" for id, title in working)
                + ". If the person "
                f"asks you to stop one, call `{STOP}` with its id: the person is asked first."
            )
        waiting = self.s.approvals.waiting(conversation)
        if waiting:
            lines.append(
                "Requests still waiting for the person: "
                + "; ".join(f"#{item.id} {item.for_model}" for item in waiting)
                + ". This message is not an answer to them: they stay open, and the person is asked again after your answer."
            )
        if self.s.questions.waiting(conversation):
            lines.append("Your questions are still open: this message does not answer them.")
        return "\n".join(lines)

    async def _aside(
        self,
        ref: str,
        text: str,
        view: list[dict],
        said: _Said,
        state: TurnState,
        request: ChatRequest,
        plan: TurnPlan,
        choice: Choice,
        budget: Budget,
        tools: bool,
    ) -> AsyncIterator[dict]:
        """The person wrote while the turn waits. They see their message (`interjection`), Clara answers it with the turn's
        context (a message of its own, stored after the results of the round), and may call `stop` when a sub agent works and the
        person asks for it. The wait the turn was in is not touched."""
        turn_id = uuid.uuid4().hex
        yield {"type": "interjection", "ref": ref, "message": text}
        state.trusted_urls |= urls_in(text)  # their own words, as for a question
        state.private.allow(text)
        # `Instructions`: no question of its own, so cutting a long prompt keeps the question of the turn it belongs to
        said.add(Instructions({"role": "user", "content": text}), TurnRow("user", text, turn_id=turn_id))
        now = self._clock(state.timezone).strftime("%H:%M")
        view = [
            *view,
            Instructions({"role": "user", "content": f"[time: {now}]\n\n{self._wait_note(state)}\n\n{text}"}),
        ]
        schemas = self.s.toolbox.schemas({STOP}) if tools and self.s.subagents.running(state.conversation_id) else None
        for round_number in range(ASIDE_ROUNDS):
            offer = schemas if round_number == 0 else None
            async for event in self._fit(request, plan, view, offer, compact=False):
                yield event
            current = RoundResult()
            async with contextlib.aclosing(
                self._model_round(current, view, offer, choice, request, state, False, budget)
            ) as events:
                async for event in events:
                    yield event
            if not (offer and current.calls):
                if current.text.strip():
                    said.add(
                        {"role": "assistant", "content": current.text},
                        TurnRow("assistant", current.text, turn_id=turn_id),
                    )
                return
            ids = [f"aside_{round_number}_{index}" for index in range(len(current.calls))]
            call_dicts = [
                {"function": {"name": c.name, "arguments": c.arguments}}
                | ({"extra_content": c.extra} if c.extra else {})
                for c in current.calls
            ]
            assistant = {"role": "assistant", "content": current.text, "tool_calls": call_dicts}
            if current.thinking:
                assistant["thinking"] = current.thinking
            view.append(assistant)
            said.add(
                assistant,
                TurnRow("assistant", current.text, call_dicts, thinking=current.thinking or None, turn_id=turn_id),
            )
            results: dict[str, str] = {}
            async with contextlib.aclosing(
                self._run_tools(list(zip(ids, current.calls)), state, set(), results, request, frozenset({STOP}))
            ) as events:
                async for event in events:
                    yield event
            for call_id, call in zip(ids, current.calls):
                output = {"role": "tool", "tool_name": call.name, "content": results[call_id]}
                view.append(output)
                said.add(output, TurnRow("tool", results[call_id], tool_name=call.name, turn_id=turn_id))
