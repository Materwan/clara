"""Background work: a call held for the person's permission returns at once, and the server resumes Clara in the same turn when it
is answered, with a hidden message (DECISIONS.md, « Background work: Clara resumes when an approval ends », 2026-12-01)."""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import replace

import pytest

from clara.agent.turn import ChatRequest
from clara.gate.approvals import HEADER
from clara.memory.conversations import TurnRow
from clara.settings import load_settings
from clara.tools.base import Tool, fixed
from fakes import Hang, calls
from modeset import default, line

WAITING = "Waiting for permission (request #"


@pytest.fixture
def ran(services) -> list[str]:
    """A tool the default mode of these tests asks about, that reads outside content and records each time it really runs."""
    done: list[str] = []

    async def send(context, text: str) -> str:
        done.append(text)
        return f"sent {text}"

    services.toolbox.add(
        Tool("fake_send", "s", send, fixed("ws_destroy", "destructive", "ws:x", "send"), {"text": {"type": "string"}}, ("text",),
             taints=True)
    )
    default(services, line("ask", klass="ws_destroy"))
    return done


@pytest.fixture
def owner(services):
    return services.tokens.create("owner", "web")[0]


async def _turn(services, request: ChatRequest, on_event=None) -> list[dict]:
    events: list[dict] = []
    async with contextlib.aclosing(services.agent.turn(request)) as stream:
        async for event in stream:
            events.append(event)
            if on_event is not None:
                await on_event(event)
    return events


async def _until(check) -> None:
    for _ in range(200):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("timed out")


def _hidden(llm_call: dict) -> list[str]:
    return [m["content"] for m in llm_call["messages"] if m["role"] == "user" and HEADER in m["content"]]


async def test_a_hidden_row_is_in_the_prompt_and_in_no_message_list(services, client, llm):
    cid = services.conversations.create("web").id
    services.conversations.add_turn(cid, "Send it.", [TurnRow("assistant", "I asked."), TurnRow("user", "SECRET RESUME", hidden=True),
                                                      TurnRow("assistant", "It is sent.")])
    shown = (await client.get(f"/v1/conversations/{cid}/messages", params={"calls": True})).json()["messages"]
    assert [m["content"] for m in shown] == ["Send it.", "I asked.", "It is sent."]
    assert all("SECRET" not in turn["user"]["text"] for turn in services.mirror.stored_turns(cid))
    assert services.conversations.turns_after(cid) == 1  # a hidden row is no question
    llm.replies = ["ok"]
    await services.agent.answer(ChatRequest(message="And now?", client="web", conversation=cid))
    assert any(m["content"] == "SECRET RESUME" for m in llm.seen[-1]["messages"] if m["role"] == "user")


async def test_an_answer_while_she_waits_resumes_her_at_once_and_once(services, client, llm, ran, owner):
    cid = services.conversations.create("web").id
    llm.replies = [calls(("fake_send", {"text": "hello"})), "I asked you.", "It is sent."]

    async def answer_when_idle() -> None:
        await _until(lambda: len(llm.seen) == 2)
        await asyncio.sleep(0.2)  # her answer has ended: the turn waits
        await services.approvals.decide(services.approvals.list("pending")[0].id, "allow_once", owner)

    answering = asyncio.create_task(answer_when_idle())
    started = time.monotonic()
    events = await _turn(services, ChatRequest(message="send hello", client="web", conversation=cid))
    await answering
    assert time.monotonic() - started < 1.5  # resumed at the answer, not at the end of the 2 s the tests wait at most
    assert ran == ["hello"] and len(llm.seen) == 3
    tool = next(e for e in events if e["type"] == "tool")
    assert tool["result"].startswith(WAITING)  # the call returned at once
    [resume] = _hidden(llm.seen[2])
    assert "approved and done" in resume and "sent hello" in resume
    assert events[-1]["reply"] == "I asked you.\n\nIt is sent."
    stored = services.conversations.read_back(cid, calls=True)
    assert not any(HEADER in m["content"] for m in stored)
    assert [m["content"] for m in stored if m["role"] == "tool"][0].startswith(WAITING)  # the stored words stay (settled_in)
    approval = services.approvals.list()[0]
    assert approval.status == "done" and approval.told
    assert [e["items"] for e in events if e["type"] == "waiting"] == [[{"kind": "approval", "id": str(approval.id)}], []]


async def test_two_answers_while_the_model_is_busy_make_one_resume(services, llm, ran, owner):
    llm.replies = [calls(("fake_send", {"text": "a"}), ("fake_send", {"text": "b"})), Hang(0.4, "Asked for both."), "Both sent."]

    async def answer_both() -> None:
        for _ in range(100):
            pending = services.approvals.list("pending")
            if len(pending) == 2 and len(llm.seen) == 2:  # the model is busy with its second round
                for item in pending:
                    await services.approvals.decide(item.id, "allow_once", owner)
                return
            await asyncio.sleep(0.02)

    answering = asyncio.create_task(answer_both())
    events = await _turn(services, ChatRequest(message="send both", client="web"))
    await answering
    assert sorted(ran) == ["a", "b"] and len(llm.seen) == 3
    [resume] = _hidden(llm.seen[2])
    assert resume.count("approved and done") == 2
    assert events[-1]["reply"].endswith("Both sent.")


async def test_a_request_nobody_answers_gives_up_with_still_waiting(services, llm, ran):
    services.agent.settings = replace(services.agent.settings, approval_wait=0.3)
    llm.replies = [calls(("fake_send", {"text": "x"})), "I asked you."]
    started = time.monotonic()
    events = await _turn(services, ChatRequest(message="send x", client="web"))
    assert 0.3 <= time.monotonic() - started < 1.5
    assert len(llm.seen) == 2 and ran == []
    assert next(e for e in events if e["type"] == "tool")["result"].startswith(WAITING)
    assert events[-1]["reply"] == "I asked you."
    assert [e["items"] for e in events if e["type"] == "waiting"][-1] == []
    assert services.approvals.list()[0].status == "pending"  # the request stays valid: a later answer starts a follow-up


def test_the_turn_waits_one_hour_by_default(environ):
    environ.pop("CLARA_APPROVAL_WAIT")
    assert load_settings(environ, use_file=False).approval_wait == 3600


async def test_a_late_answer_resumes_her_in_a_hidden_follow_up(services, client, llm, ran, owner):
    services.agent.settings = replace(services.agent.settings, approval_wait=0.1)
    services.approvals.followup_delay = 0.0
    cid = services.conversations.create("web", title="Late").id
    llm.replies = [calls(("fake_send", {"text": "late"})), "I asked you.", "It went out after all."]
    await services.agent.answer(ChatRequest(message="send late", client="web", conversation=cid))
    await services.approvals.decide(services.approvals.list("pending")[0].id, "allow_once", owner)
    for _ in range(100):
        if len(llm.seen) == 3 and not services.agent.busy:
            break
        await asyncio.sleep(0.02)
    assert ran == ["late"]
    assert _hidden(llm.seen[2])  # the follow-up's message is the same resume
    shown = [m["content"] for m in (await client.get(f"/v1/conversations/{cid}/messages")).json()["messages"]]
    assert shown == ["send late", "I asked you.", "It went out after all."]  # no message of the owner's in between


async def test_a_hidden_result_that_read_outside_content_still_taints(services, llm, ran, owner):
    cid = services.conversations.create("web").id
    llm.replies = [calls(("fake_send", {"text": "page"})), "Asked.", "Read it."]

    async def answer(event: dict) -> None:
        if event["type"] == "waiting" and event["items"]:
            await services.approvals.decide(int(event["items"][0]["id"]), "allow_once", owner)

    events = await _turn(services, ChatRequest(message="read the page", client="web", conversation=cid), answer)
    assert events[-1]["tainted"] is True
    assert services.agent.starts_tainted(cid)


async def test_a_restart_marks_the_answers_a_turn_held_failed(services):
    from clara.gate import Action, Situation
    from clara.tools.base import ToolContext, TurnState

    cid = services.conversations.create("web").id
    question = services.conversations.add_question(cid, "send it", client="web", turn_id="t1")
    context = ToolContext(services, TurnState("t1", cid, "web", mode="interactive", waits_for_approvals=True))
    act = Action("fake_send", "destructive", "ws_destroy", ("ws:x",), "send")
    approval = services.approvals.create(act, Situation("interactive"), context, {"text": "x"}, services.gate.decide(act, Situation("interactive")))
    services.db.execute("UPDATE approvals SET status = 'approved' WHERE id = ?", (approval.id,))  # answered; the server stopped
    assert services.approvals.recover() == 1 and services.conversations.close_unanswered() == 1
    assert services.approvals.get(approval.id).status == "failed"
    assert services.approvals.news(cid)[0].id == approval.id  # Clara is told at her next turn
    assert services.conversations.read_back(cid)[-1]["content"].startswith("[This answer was interrupted")
    assert question
