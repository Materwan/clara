"""An answer that began outside the page (an automation, the Discord bot) is announced, followed and answered from the web."""

from __future__ import annotations

import asyncio
import contextlib
from types import SimpleNamespace

import httpx
import pytest

from clara.agent.turn import ChatRequest
from clara.app import create_app
from clara.timekeeping.clara_jobs import ClaraJobs
from clara.tools.base import Tool, fixed
from conftest import parse_sse
from fakes import calls


@contextlib.asynccontextmanager
async def _client(services, name: str, kind: str):
    token = services.tokens.create(name, kind)[1]
    transport = httpx.ASGITransport(app=create_app(services))
    async with httpx.AsyncClient(
        transport=transport, base_url="http://clara.test", headers={"Authorization": f"Bearer {token}"}
    ) as http:
        yield http


@pytest.fixture
async def web(services):
    async with _client(services, "page", "web") as http:
        yield http


@pytest.fixture
async def bot(services):
    async with _client(services, "bot", "discord") as http:
        yield http


async def _until(check, tries: int = 300) -> None:
    for _ in range(tries):
        if check():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the condition never came true")


@contextlib.asynccontextmanager
async def _stream(services, kind: str):
    """What the event stream of a client of `kind` is given while the block runs, and nothing before it."""
    token = services.tokens.create(f"listener-{kind}", kind)[0]
    got: list = []

    async def read() -> None:
        async for event in services.events.listen(token.id, kind):
            got.append(event)

    task = asyncio.create_task(read())
    await _until(lambda: services.events.listeners > 0)
    try:
        yield got
    finally:
        task.cancel()


def _held(services) -> asyncio.Event:
    let_go = asyncio.Event()

    async def hold(context) -> str:
        await let_go.wait()
        return "released"

    services.toolbox.add(Tool("hold", "h", hold, fixed("read", "read", "ws:x", "wait"), {}, ()))
    return let_go


async def test_a_discord_message_is_announced_to_the_web_only_and_followed_by_it(services, llm, web, bot):
    let_go = _held(services)
    llm.replies = [calls(("hold", {})), "Done."]
    async with _stream(services, "web") as seen, _stream(services, "cli") as other:
        sent = asyncio.create_task(bot.post("/v1/chat/stream", json={"message": "from Discord", "keep_running": True}))
        await _until(lambda: seen)
        conversation = seen[0].conversation_id
        assert (seen[0].kind, seen[0].id) == ("answer_started", 0) and not other
        followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
        await _until(lambda: services.agent.runs.of(conversation).followers == 2)
        let_go.set()
        events = parse_sse((await followed).text)
        await sent
    assert events[0] == {"type": "resume", "message": "from Discord", "attachments": []}
    assert events[-1]["type"] == "done" and events[-1]["reply"] == "Done."
    assert not services.events.recent(kinds=["answer_started"])  # never stored, so never replayed
    await services.agent.drain_background()


async def test_the_bots_messages_still_wait_their_turn_and_the_webs_are_refused(services, llm, web, bot):
    let_go = _held(services)
    llm.replies = [calls(("hold", {})), "First.", "Second."]
    conversation = services.conversations.create("discord").id
    body = {"conversation": conversation, "keep_running": True}
    first = asyncio.create_task(bot.post("/v1/chat/stream", json={**body, "message": "one"}))
    await _until(lambda: services.agent.answering(conversation))
    second = asyncio.create_task(bot.post("/v1/chat/stream", json={**body, "message": "two"}))
    await _until(lambda: len(services.agent.runs._runs) == 2)
    assert (await web.post("/v1/chat/stream", json={**body, "message": "three"})).status_code == 409
    # the run that answers is the one followed; a client that started the other names its turn
    queued = list(services.agent.runs._runs)[1]
    named = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run?turn={queued}"))
    let_go.set()
    assert parse_sse((await named).text)[0]["message"] == "two"
    assert "First." in (await first).text and "Second." in (await second).text
    await services.agent.drain_background()


async def test_an_approval_of_an_answer_started_elsewhere_is_answered_from_the_web(services, llm, web, bot):
    ran: list[int] = []

    async def act(context) -> str:
        ran.append(1)
        return "done it"

    action = fixed("drive_write", "write", "drive:f1", "change a file")
    services.toolbox.add(Tool("act", "a", act, action, {}, ()))
    llm.replies = [calls(("act", {})), "It is done."]
    conversation = services.conversations.create("discord").id
    body = {"message": "change it", "conversation": conversation, "keep_running": True}
    sent = asyncio.create_task(bot.post("/v1/chat/stream", json=body))
    await _until(lambda: services.approvals.pending_count(conversation))
    followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
    [card] = (await web.get("/v1/approvals", params={"status": "pending"})).json()["approvals"]
    decided = await web.post(f"/v1/approvals/{card['id']}/decide", json={"answer": "allow_once"})
    assert decided.status_code == 200
    events = parse_sse((await followed).text)
    assert [e["type"] for e in events].count("approval") == 1 and "It is done." in events[-1]["reply"]
    assert ran == [1]
    await sent
    await services.agent.drain_background()


async def test_an_unattended_turn_is_followed_with_its_question_from_the_run(services, llm, web):
    let_go = _held(services)
    llm.replies = [calls(("hold", {})), "Report."]
    conversation = services.conversations.create("server").id
    request = ChatRequest(
        message="[hidden text]", shown="Morning report", client="server", conversation=conversation, mode="unattended"
    )
    running = asyncio.create_task(services.agent.answer(request))
    await _until(lambda: services.agent.runs.followable(conversation) is not None)
    assert services.conversations.message_count(conversation) == 0  # not stored before the end
    followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
    await _until(lambda: services.agent.runs.followable(conversation).followers == 1)
    let_go.set()
    assert await running == "Report."
    events = parse_sse((await followed).text)
    assert events[0]["message"] == "Morning report" and events[-1]["type"] == "done"
    assert services.conversations.message_count(conversation) > 0 and not services.agent.runs.active
    await services.agent.drain_background()


@pytest.mark.parametrize("path", ["/v1/chat/stream", "/v1/chat"])
async def test_a_turn_without_keep_running_is_followed_and_still_ends_with_its_client(services, llm, web, bot, path):
    _held(services)
    llm.replies = [calls(("hold", {})), "Never."]
    conversation = services.conversations.create("cli").id
    async with _stream(services, "web") as seen:
        sent = asyncio.create_task(bot.post(path, json={"message": "typed", "conversation": conversation}))
        await _until(lambda: seen and services.agent.answering(conversation))
        followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
        await _until(lambda: services.agent.runs.followable(conversation).followers == 1)
        assert services.agent.runs.of(conversation) is None  # nothing is refused because of it
        sent.cancel()  # the client leaves
        events = parse_sse((await followed).text)
    assert events[0]["message"] == "typed" and events[-1]["type"] != "done"
    assert not services.agent.runs.active and not services.agent.answering(conversation)
    assert "interrupted" in services.conversations.read_back(conversation)[-1]["content"]


async def test_the_web_waits_behind_a_tied_turn_and_can_stop_it(services, llm, web, bot):
    _held(services)
    llm.replies = [calls(("hold", {})), "Second."]
    conversation = services.conversations.create("cli").id
    first = asyncio.create_task(bot.post("/v1/chat", json={"message": "one", "conversation": conversation}))
    await _until(lambda: services.agent.answering(conversation))
    body = {"message": "two", "conversation": conversation, "keep_running": True}
    second = asyncio.create_task(web.post("/v1/chat/stream", json=body))  # queued, as before: no 409
    await _until(lambda: services.agent.runs.of(conversation) is not None)
    turn = services.agent.runs.followable(conversation).turn_id
    assert (await web.delete(f"/v1/conversations/{conversation}/run", params={"turn": turn})).status_code == 200
    stopped = await first
    assert stopped.status_code == 409 and "stopped" in stopped.text
    assert "Second." in (await second).text
    await services.agent.drain_background()


async def test_a_follower_is_not_given_the_callers_tool_requests(services, llm, web, bot):
    llm.replies = [calls(("local_tool", {})), "Done."]
    conversation = services.conversations.create("cli").id
    tools = [{"type": "function", "function": {"name": "local_tool", "parameters": {"type": "object"}}}]
    body = {"message": "go", "conversation": conversation, "tools": tools}
    sent = asyncio.create_task(bot.post("/v1/chat/stream", json=body))
    await _until(lambda: services.agent._pending)
    followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
    await _until(lambda: services.agent.runs.followable(conversation).followers == 1)
    [turn] = services.agent._pending
    results = {"results": [{"id": call, "content": "x"} for call in ["call_0_0"]]}
    assert (await web.post(f"/v1/turns/{turn}/tool-results", json=results)).status_code == 404
    assert (await bot.post(f"/v1/turns/{turn}/tool-results", json=results)).status_code == 200
    assert "tool_requests" in (await sent).text
    assert "tool_requests" not in (await followed).text
    await services.agent.drain_background()


async def test_a_follow_up_is_followed_without_a_question_and_nothing_unstored_is_announced(services, llm, web):
    let_go = _held(services)
    llm.replies = [calls(("hold", {})), "After your answer."]
    conversation = services.conversations.create("server").id
    async with _stream(services, "web") as seen:
        running = asyncio.create_task(services.agent.followup(conversation, "[Background update] done"))
        await _until(lambda: seen)
        followed = asyncio.create_task(web.get(f"/v1/conversations/{conversation}/run"))
        await _until(lambda: services.agent.runs.followable(conversation).followers == 1)
        let_go.set()
        await running
        events = parse_sse((await followed).text)
        assert events[0] == {"type": "resume", "message": "", "attachments": [], "hidden": True}
        incognito = services.conversations.create("web", incognito=True).id
        for fields in ({"conversation": incognito}, {"store": False}, {"ephemeral": True}):
            await services.agent.answer(ChatRequest(message="x", client="server", mode="unattended", **fields))
        assert [event.conversation_id for event in seen if event.kind == "answer_started"] == [conversation]
    await services.agent.drain_background()


async def test_a_reminder_announced_in_its_conversation_is_followable(services, llm):
    conversation = services.conversations.create("web").id
    llm.replies = ["Time to run."]
    async with _stream(services, "web") as seen:
        reminder = SimpleNamespace(conversation_id=conversation, text="run", timezone="Europe/Paris")
        assert await ClaraJobs(services.agent, 5).announce(reminder) == "Time to run."
        assert [(event.kind, event.conversation_id) for event in seen] == [("answer_started", conversation)]
    await services.agent.drain_background()


async def test_a_server_stop_leaves_a_tied_turn_to_its_caller(services, llm):
    let_go = _held(services)
    llm.replies = [calls(("hold", {})), "Finished."]
    conversation = services.conversations.create("server").id
    request = ChatRequest(message="go", client="server", conversation=conversation, mode="unattended")
    running = asyncio.create_task(services.agent.answer(request))
    await _until(lambda: services.agent.answering(conversation))
    await services.agent.runs.cancel_all("the server stopped")
    let_go.set()
    assert await running == "Finished."
    await services.agent.drain_background()
