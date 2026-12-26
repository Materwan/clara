"""A round of a turn: the model's answer, then the calls it asked for. Part of `Agent` (turn.py)."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from functools import partial

from ..llm import Choice, ToolCall
from ..textutil import cut
from ..tools.background import Waited
from ..tools.base import CallResult, Dispatch, ToolContext, TurnState
from .model import Budget, RoundResult
from .turn_types import (
    ROUND_SEPARATOR,
    Aside,
    ChatRequest,
    _Pending,
)

TOOL_EVENT_RESULT = 8_000


class TurnTools:
    async def _model_round(
        self,
        current: RoundResult,
        messages: list[dict],
        tools: list[dict] | None,
        choice: Choice,
        request: ChatRequest,
        state: TurnState,
        separate: bool,
        budget: Budget,
    ) -> AsyncIterator[dict]:
        begun = time.monotonic()
        pool = "chat" if request.kind == "chat" else "background"
        try:
            async with contextlib.aclosing(
                self.runner.stream(
                    messages,
                    tools,
                    choice,
                    pool=pool,
                    kind=request.kind,
                    client=request.client,
                    conversation_id=state.conversation_id or None,
                    budget=budget,
                )
            ) as chunks:
                async for chunk in chunks:
                    if chunk.notice:
                        current.used = next(
                            (option for option in choice.fallbacks if option.ref == chunk.switched), current.used
                        )
                        yield {"type": "retrying", "message": chunk.notice, "model": chunk.switched}
                        continue
                    current.prompt_tokens += chunk.prompt_tokens
                    current.completion_tokens += chunk.completion_tokens
                    current.cached_tokens += chunk.cached_tokens
                    current.calls.extend(chunk.tool_calls)
                    if chunk.thinking:
                        current.thinking_parts.append(chunk.thinking)
                        yield {"type": "thinking", "text": chunk.thinking}
                    if chunk.text:
                        if separate and chunk.text.strip():
                            separate = False
                            yield {"type": "token", "text": ROUND_SEPARATOR}
                        current.text_parts.append(chunk.text)
                        yield {"type": "token", "text": chunk.text}
        finally:
            current.seconds = time.monotonic() - begun

    def _batches(self, calls: list[tuple[str, ToolCall]]) -> list[list[tuple[str, ToolCall]]]:
        batches: list[list[tuple[str, ToolCall]]] = []
        for item in calls:
            if batches and self.s.toolbox.parallel(item[1].name) and self.s.toolbox.parallel(batches[-1][-1][1].name):
                batches[-1].append(item)
            else:
                batches.append([item])
        return batches

    async def _run_tools(
        self,
        calls: list[tuple[str, ToolCall]],
        state: TurnState,
        client_tools: set[str],
        results: dict[str, str],
        request: ChatRequest,
        offered: frozenset[str],
        aside: Aside | None = None,
    ) -> AsyncIterator[dict]:
        """Run a round's calls: server tools here (consecutive read-only ones together), through the gate; client tools
        and the folder tools (the person's browser runs them) in one `tool_requests` event, settled when it is answered.
        `aside`: how the person's messages are answered while the turn waits for the answers to `ask_questions`.
        A call held for the person's permission, and a sub agent's task (`delegate`), return at once and become background work
        of the turn."""
        remote = [(call_id, call) for call_id, call in calls if call.name in client_tools]
        local = [(call_id, call) for call_id, call in calls if call.name not in client_tools]
        toolbox = self.s.toolbox
        sent: list[tuple[str, ToolCall, Dispatch, int]] = []  # the browser's calls: call, dispatch, approval id (or 0)
        for batch in self._batches(local):
            for _, call in batch:
                yield {"type": "tool_start", "name": call.name, "arguments": call.arguments}
            contexts = [ToolContext(self.s, state) for _ in batch]
            work = asyncio.gather(
                *(
                    toolbox.call(call.name, context, call.arguments, offered)
                    for (_, call), context in zip(batch, contexts)
                )
            )
            outcomes: list[CallResult] = await work
            asked: list[tuple[str, ToolCall, CallResult, ToolContext]] = []
            for (call_id, call), outcome, context in zip(batch, outcomes, contexts):
                if context.asks:  # ask_questions: the questions replace the box you write in, and the turn waits
                    async for event in self._ask(call_id, call, outcome, context, results, aside):
                        yield event
                    continue
                if outcome.approval is not None and state.waits_for_approvals:
                    asked.append((call_id, call, outcome, context))
                    continue
                if outcome.approval is not None and state.mode == "interactive":
                    self.s.approvals.push(outcome.approval)  # nobody waits here: your clients are asked at once
                if outcome.dispatch is not None:
                    sent.append((call_id, call, outcome.dispatch, 0))
                    continue
                results[call_id] = outcome.text
                yield self._tool_event(call, outcome.text, outcome)
                for extra in context.events:
                    yield extra
            deadline = asyncio.get_running_loop().time() + self.settings.approval_wait
            held = [
                Waited(
                    "approval",
                    str(outcome.approval.id),
                    self.s.approvals.answer_of(outcome.approval.id),
                    partial(self._settle_approval, call_id, call, context, request, outcome.approval.id),
                    deadline,
                )
                for call_id, call, outcome, context in asked
            ]
            for _, _, outcome, _ in asked:
                yield {"type": "approval", "approval": outcome.approval.describe()}
            for (call_id, call, outcome, _), item in zip(asked, held):
                # « Waiting for permission (request #N) »: the stored words stay (settled_in)
                results[call_id] = outcome.text
                state.background.add(item)  # she goes on; the turn resumes her when it is answered
                yield self._tool_event(call, results[call_id], outcome)
        if not remote and not sent:
            return
        browser = [(call_id, call) for call_id, call, _, _ in sent]
        self._pending[state.turn_id] = _Pending(
            request.token_id,
            frozenset(call_id for call_id, _ in [*remote, *browser]),
            asyncio.get_running_loop().create_future(),
        )
        try:
            yield {
                "type": "tool_requests",
                "turn": state.turn_id,
                "calls": [
                    {"id": call_id, "name": call.name, "arguments": call.arguments}
                    for call_id, call in [*remote, *browser]
                ],
            }
            results.update(await self._wait_for_client(state.turn_id))
            # a client's tool is not in the toolbox, so no `taints` flag says it: the row is what later turns see
            for call_id, call in remote:
                ToolContext(self.s, state).taint(f"client tool {call.name}")
                state.private.add(results[call_id])
        except Exception:
            for _, _, _, approval_id in sent:  # an allowed call that the page never answered: not done
                if approval_id:
                    self.s.approvals.finish(approval_id, "failed", "the folder did not answer in time", told=True)
            raise
        finally:
            self._pending.pop(state.turn_id, None)
        for call_id, call, dispatch, approval_id in sent:
            text, ok = toolbox.settle(dispatch, results[call_id])
            if approval_id:
                self.s.approvals.finish(approval_id, "done" if ok else "failed", text, told=True)
            results[call_id] = text
            yield self._tool_event(call, text, CallResult(text, ran=True))
            for extra in dispatch.context.events:
                yield extra

    @staticmethod
    def _tool_event(call: ToolCall, text: str, outcome: CallResult) -> dict:
        event = {
            "type": "tool",
            "name": call.name,
            "arguments": call.arguments,
            "result": cut(text, TOOL_EVENT_RESULT),
            "truncated": len(text) > TOOL_EVENT_RESULT,
        }
        if outcome.approval is not None:
            event["approval"] = outcome.approval.id
        if outcome.grant:
            event["grant"] = outcome.grant
        return event
