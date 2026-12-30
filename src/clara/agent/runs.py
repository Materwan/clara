"""Turns that go on without their client.

A turn is normally tied to the request that asked it: close the stream and the answer stops. A client may ask for a
`Run` instead (`keep_running`): the turn is driven by a task of its own, and the request only *follows* it. The page
closed, the phone asleep, another conversation opened: the answer goes on, is stored when it ends, and whoever comes
back follows the same run from its first event.

Every other turn that is stored (a client that did not ask `keep_running`, a reminder, an automation, a follow-up) is
*tied*: it goes on in whoever asked for it, and as it did; what it says is only copied into a `Run` (`Runs.watch`,
`Run.tee`), so the web page can follow it too. Each start is announced to the web page (`answer_started`).

A run keeps what it said for as long as it goes (consecutive `token` and `thinking` events are kept as one), so a
follower that joins late is given everything so far, then what comes. Once it ends it is forgotten: the answer is in
the conversation.

Only an explicit stop (`Runs.stop`) or the server stopping (`Runs.cancel_all`) ends a run early; what had been said is
then stored as interrupted, as for any turn cut short.

A run that waits (for a sub agent's report, an approval, the answers to `ask_questions`) takes a message of the person
(`Run.tell`): the turn reads it at its wait point, answers it, and the same wait goes on (`Agent._wait`).
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..tools.base import TurnState
    from .turn import ChatRequest, TurnPlan

MERGED = ("token", "thinking")  # events whose consecutive runs are kept as one


class AlreadyRunning(Exception):
    """Clara is already answering in that conversation."""


class Stopped(Exception):
    """A tied turn was stopped by someone else than the one that reads it."""


class Run:
    def __init__(
        self, state: TurnState, question: str, attachments: list[str], *, tied: bool = False, hidden: bool = False
    ):
        self.state = state
        self.turn_id = state.turn_id
        self.conversation = state.conversation_id or None
        self.question = question
        self.attachments = attachments
        self.tied = tied  # its turn belongs to its caller: nothing is refused because of it
        self.hidden = hidden  # a follow-up: its question is shown by no client
        self.stopped = False
        self.cut = False  # Stop cancelled the task a tied turn runs in
        self.gone = asyncio.Event()  # forgotten: what it did is stored
        self.task: asyncio.Task | None = None
        self.ended = False
        self._log: list[dict] = []
        self._queues: set[asyncio.Queue[dict | None]] = set()

    def publish(self, event: dict) -> None:
        kind = event["type"]
        if kind in MERGED and self._log and self._log[-1]["type"] == kind:
            self._log[-1]["parts"].append(event["text"])
        elif kind in MERGED:
            self._log.append({"type": kind, "parts": [event["text"]]})
        else:
            self._log.append(event)
        for queue in self._queues:
            queue.put_nowait(event)

    def tell(self, ref: str, text: str) -> bool:
        """Hand the person's message to the turn if it is waiting now; False when it is not (nothing was taken)."""
        state = self.state
        if self.ended or self.tied or state.waits <= 0:
            return False
        state.inbox.append((ref, text))
        if state.wake is not None and not state.wake.done():
            state.wake.set_result(None)
        return True

    async def tee(self, events: AsyncIterator[dict]) -> AsyncIterator[dict]:
        """The events of a tied turn, unchanged, copied to the followers. It goes on in the caller's own task: Stop
        cancels that task only while it is inside a step of the turn (`cut`), and the cancellation ends here."""
        while not self.stopped:
            task = self.task = asyncio.current_task()
            assert task is not None
            try:
                event = await anext(events, None)
            except asyncio.CancelledError:
                if not self.cut or task.uncancel():  # not Stop, or the caller was cancelled too
                    raise
                break
            finally:
                self.task = None
            if self.cut and task.cancelling():
                task.uncancel()  # the step ended before the cancellation reached it
            if event is None:
                return
            # client tools are the caller's alone, and a tied turn takes no message while it waits
            if event["type"] not in ("tool_requests", "wait"):
                self.publish(event)
            yield event
        raise Stopped(self.state.stop_reason)

    def end(self) -> None:
        if self.ended:
            return
        self.ended = True
        for queue in self._queues:
            queue.put_nowait(None)

    @property
    def followers(self) -> int:
        return len(self._queues)

    def events(self) -> list[dict]:
        """What the run has said so far."""
        return [{"type": e["type"], "text": "".join(e["parts"])} if "parts" in e else e for e in self._log]

    async def follow(self) -> AsyncIterator[dict]:
        """Everything the run has said, then what it says, until it ends. Leaving does not stop it."""
        queue: asyncio.Queue[dict | None] = asyncio.Queue()
        so_far = self.events()
        if not self.ended:  # no await between the two: nothing is missed or said twice
            self._queues.add(queue)
        try:
            for event in so_far:
                yield event
            while not self.ended or not queue.empty():
                event = await queue.get()
                if event is None:
                    return
                yield event
        finally:
            self._queues.discard(queue)


class Runs:
    def __init__(
        self,
        open_turn: Callable[[ChatRequest, TurnPlan], AsyncIterator[dict]],
        announce: Callable[[str], None],
    ):
        self._open = open_turn
        self._announce = announce
        self._runs: dict[str, Run] = {}

    @property
    def active(self) -> bool:
        return bool(self._runs)

    def of(self, conversation_id: str) -> Run | None:
        """The kept run of a conversation (tied turns are not counted: they refuse nothing)."""
        return next((r for r in self._runs.values() if r.conversation == conversation_id and not r.tied), None)

    def followable(self, conversation_id: str) -> Run | None:
        """What is being answered in a conversation: the oldest run, tied or not (the others wait behind it)."""
        return next((r for r in self._runs.values() if r.conversation == conversation_id), None)

    def _add(self, run: Run) -> None:
        self._runs[run.turn_id] = run
        if run.conversation and not run.state.incognito:
            self._announce(run.conversation)

    def watch(self, request: ChatRequest, plan: TurnPlan) -> Run | None:
        """A tied run for a turn its caller drives, or None when there is nothing to follow (nothing stored)."""
        state = plan.state
        if not state.conversation_id or state.incognito or request.ephemeral or not request.store:
            return None
        state.hears = False
        question = "" if request.hidden else request.shown or request.message
        run = Run(state, question, [file.name for file in request.files], tied=True, hidden=request.hidden)
        self._add(run)
        return run

    def forget(self, run: Run) -> None:
        run.end()
        run.gone.set()
        self._runs.pop(run.turn_id, None)

    def turn(self, turn_id: str) -> Run | None:
        return self._runs.get(turn_id)

    def start(
        self, request: ChatRequest, plan: TurnPlan, fail: Callable[[Exception], dict], *, queue: bool = False
    ) -> Run:
        """Drive the turn in a task of its own. `fail` turns the error that ends it into its last event. `queue`: an answer
        already being given in the conversation does not refuse this one, which waits for it on the conversation's lock."""
        state = plan.state
        if not queue and state.conversation_id and self.of(state.conversation_id) is not None:
            raise AlreadyRunning(state.conversation_id)
        state.hears = not request.goal  # a goal's turns are not waits the person breaks into (DECISIONS, 2026-11-26)
        run = Run(state, request.shown or request.message, [file.name for file in request.files])
        run.task = asyncio.ensure_future(self._drive(run, self._open(request, plan), fail))
        self._add(run)
        return run

    async def _drive(self, run: Run, events: AsyncIterator[dict], fail: Callable[[Exception], dict]) -> None:
        try:
            async with contextlib.aclosing(events) as stream:
                async for event in stream:
                    run.publish(event)
        except Exception as error:  # once going, a failure is the last event
            run.publish(fail(error))
        finally:
            self.forget(run)

    async def stop(self, run: Run, reason: str) -> None:
        """Cut the run short and wait until what it had done is stored."""
        run.state.stop_reason = reason
        run.stopped = True
        if run.tied:  # the task is the caller's: cancel the step, and do not wait for the task itself
            if run.task is not None and not run.cut:
                run.cut = True
                run.task.cancel()
            waiter = asyncio.ensure_future(run.gone.wait())
            await asyncio.wait({waiter}, timeout=10)  # a reader that stopped reading ends it at its next step
            waiter.cancel()
            return
        if run.task is not None and not run.task.done():
            run.task.cancel()
            await asyncio.wait({run.task})
        self.forget(run)  # a task cancelled before it began never reached its own end

    async def cancel_all(self, reason: str) -> None:
        # tied turns end with whoever drives them, as they did
        await asyncio.gather(*(self.stop(run, reason) for run in list(self._runs.values()) if not run.tied))
