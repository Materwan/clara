"""« Save, then tell » (audit of 2026-11-27: AUT-5, CON-13, OPS-10 / CTR-4, OPS-3): what a notification reports and the
notification are written together, and the cursor moves only once it was delivered."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import discord
import pytest

from clara.connectors.mail_watch import MailWatch
from clara.settings import load_settings
from clara.timekeeping import Reminders, Tasks
from clara_discord.api import ClaraError
from clara_discord.bot import GIVE_UP
from clara_discord.mirror import temporary
from clara_discord.settings import Settings as BotSettings
from conftest import parse_sse
from test_discord import bot, env_for  # noqa: F401 - the fixture
from test_discord_mirror import FakeForum, FakeThread, conversation, place, turn, world  # noqa: F401


@pytest.fixture
def settings(tmp_path, environ, request):
    """The bot's settings for the bot's test, the server's for the others (both fixtures are called `settings`)."""
    if "bot" in request.fixturenames:
        return BotSettings.load(env_for(tmp_path))
    return load_settings(environ, use_file=False)


class Clock:
    def __init__(self, text: str):
        self.now = datetime.fromisoformat(text).replace(tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def failing(events, monkeypatch, when=lambda *args, **kwargs: True):
    """`events.publish` raises for what `when` picks: the failure between saving and telling."""
    real = events.publish

    def publish(*args, **kwargs):
        if when(*args, **kwargs):
            raise OSError("disk")
        return real(*args, **kwargs)

    monkeypatch.setattr(events, "publish", publish)


def told(services, kind: str) -> list[str]:
    return [event.text for event in services.events.recent(50, [kind])]


async def test_a_stream_sees_an_event_only_once_it_is_kept(services):
    stream = services.events.listen(services.tokens.create("site", "web")[0].id, "web")
    first = asyncio.ensure_future(anext(stream))
    await asyncio.sleep(0)
    with pytest.raises(OSError), services.db.transaction():
        services.events.publish("notification", "t", "rolled back")
        raise OSError("disk")
    with services.db.transaction():
        services.events.publish("notification", "t", "kept")
        assert not first.done()
    assert (await first).text == "kept"
    await stream.aclose()


async def test_aut5_a_reminder_that_could_not_be_told_stays_due_and_the_others_go(services, monkeypatch):
    clock = Clock("2026-10-23T12:00")
    reminders = Reminders(services.db, services.events, "Europe/Paris", clock=clock)
    broken = reminders.create("broken", "2026-10-23T15:00")
    reminders.create("fine", "2026-10-23T15:30")
    clock.now = datetime(2026, 10, 23, 14, 0, tzinfo=UTC)
    with monkeypatch.context() as patch:
        failing(services.events, patch, lambda kind, title, text, **kw: text == "broken")
        with pytest.raises(OSError):  # the loop backs off
            await reminders.fire_due()
    assert reminders.get(broken.id) is not None and told(services, "reminder") == ["fine"]
    assert await reminders.fire_due() == 1
    assert reminders.get(broken.id) is None and told(services, "reminder") == ["broken", "fine"]


async def test_aut5_a_task_reminder_is_not_counted_unless_told(services, monkeypatch):
    clock = Clock("2026-10-23T12:00")
    tasks = Tasks(services.db, services.events, "Europe/Paris", clock=clock)
    task = await tasks.create("Report", reminders=["2026-10-23T15:00"])
    clock.now = datetime(2026, 10, 23, 14, 0, tzinfo=UTC)
    with monkeypatch.context() as patch:
        failing(services.events, patch)
        with pytest.raises(OSError):
            await tasks.fire_due()
    assert tasks.find(task.id).reminders_sent == 0 and tasks.find(task.id).next == task.next
    assert await tasks.fire_due() == 1
    assert tasks.find(task.id).reminders_sent == 1 and len(told(services, "task")) == 1


@pytest.mark.parametrize("broken", ["publish", "save"])
async def test_con13_mail_is_announced_once_with_the_place_it_moves(services, monkeypatch, broken):
    watch = MailWatch(services)
    watch.save("gmail", 1000, [])
    mail = SimpleNamespace(id="m1", received_ms=2000, sender="Alice <a@b.cc>", subject="Hi")

    class Client:
        async def new_since(self, cursor, limit):
            return [mail]

    services.connectors.mail_client = lambda provider: Client()
    with monkeypatch.context() as patch:
        if broken == "publish":
            failing(services.events, patch)
        else:
            patch.setattr(watch, "save", lambda *args: (_ for _ in ()).throw(OSError("disk")))
        with pytest.raises(OSError):
            await watch._poll("gmail", True, False)
    assert watch.cursor("gmail") == (1000, []) and told(services, "notification") == []
    await watch._poll("gmail", True, False)
    await watch._poll("gmail", True, False)
    assert watch.cursor("gmail") == (2000, ["m1"]) and told(services, "notification") == ["Alice <a@b.cc>: Hi"]


def test_an_approval_or_an_alert_that_could_not_be_told_is_told_later(services, monkeypatch):
    approval = services.approvals.ask_outside("x", {}, "x:1", "Delete it?")
    services.db.execute("UPDATE approvals SET notified = 0")
    with monkeypatch.context() as patch:
        failing(services.events, patch)
        with pytest.raises(OSError):
            services.approvals.push(approval)
        assert not services.alerts.raise_("disk", "Disk", "full")
    assert services.db.value("SELECT notified FROM approvals") == 0
    assert services.alerts.raise_("disk", "Disk", "full")  # no cool-down for what was never stored


@pytest.mark.parametrize(("query", "moved"), [("", True), ("&ack=client", False)])
async def test_ops10_the_cursor_waits_for_a_client_that_says_it_acknowledges(client, services, token, query, moved):
    event = services.events.publish("notification", "t", "hello")
    services.events.closed = True  # the stream ends after what was missed
    response = await client.get(f"/v1/events/stream?after=0{query}")
    assert [item["text"] for item in parse_sse(response.text) if item["type"] != "server"] == ["hello"]
    who = services.tokens.find("tester").id
    assert (services.events.cursor(who) == event.id) is moved
    await client.post("/v1/events/ack", json={"id": event.id})
    assert services.events.cursor(who) == event.id


async def test_ops10_the_bot_acknowledges_only_what_discord_took(bot, monkeypatch):  # noqa: F811
    acknowledged = []

    async def call(method, path, **options):
        acknowledged.append(options["json"]["id"])
        return {}

    def refusal(status):
        return discord.HTTPException(SimpleNamespace(status=status, reason="no"), "no")

    problem = refusal(503)

    async def send(*args, **kwargs):
        if problem:
            raise problem

    monkeypatch.setattr(bot.clara, "call", call)
    monkeypatch.setattr(bot.channels["general"], "send", send)
    event = {"id": 7, "type": "reminder", "text": "Stand up", "channel": "general"}
    for _ in range(GIVE_UP + 1):  # Discord is down: tried for as long as it takes
        with pytest.raises(discord.HTTPException):
            await bot.receive(event)
    problem = refusal(400)
    for _ in range(GIVE_UP - 1):
        with pytest.raises(discord.HTTPException):
            await bot.receive(event)
    assert acknowledged == []
    await bot.receive(event)  # refused for good: dropped, so that later events pass
    problem = None
    await bot.receive({**event, "id": 8})
    assert acknowledged == [7, 8]
    problem = refusal(503)  # a request's card waits for Discord too
    monkeypatch.setattr(bot.channels["approval"], "send", send)
    approval = {"id": 1, "level": "write", "summary": "x", "reason": ""}
    with pytest.raises(discord.HTTPException):
        await bot.receive({"id": 9, "type": "approval", "payload": {"approval": approval}})
    assert acknowledged == [7, 8]


def payload(cursor: int, *conversations) -> dict:
    return {"places": [place(category="1", forum="2")], "dropped": [], "trash": [], "cursor": cursor, "stopped": None,
            "conversations": list(conversations)}


@pytest.mark.parametrize(("status", "cursor"), [(403, 5), (503, 0)])
async def test_ops3_one_failing_conversation_does_not_stop_the_others(world, monkeypatch, status, cursor):  # noqa: F811
    world.mirror.places = {"main": {"category": 1, "forum": 2}}
    world.guild.channels[2] = FakeForum(2, "Conversations")
    real, done = world.mirror.conversation, []

    async def one(data):
        if data["id"] == "bad":
            raise discord.HTTPException(SimpleNamespace(status=status, reason="no"), "no")
        await real(data)
        done.append(data["id"])

    monkeypatch.setattr(world.mirror, "conversation", one)
    world.clara.sync_payload = payload(5, conversation("bad"), conversation("good", turns=[turn()]))
    await world.mirror.sync_once()
    assert done == ["good"] and world.mirror.cursor == cursor  # a passing trouble is asked for again
    assert any("error" in report for report in world.clara.reports)


async def test_ops3_a_message_deleted_by_hand_is_posted_again(world, monkeypatch):  # noqa: F811
    world.mirror.places = {"main": {"category": 1, "forum": 2}}
    forum = FakeForum(2, "Conversations")
    world.guild.channels[2] = forum
    thread = FakeThread(55, "Plan", forum=forum)
    forum.threads.append(thread)

    class Deleted:
        async def edit(self, **kwargs):
            raise discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "gone")

    monkeypatch.setattr(thread, "get_partial_message", lambda message_id: Deleted())
    world.clara.sync_payload = payload(5, conversation(
        turns=[turn(reply="new", ref="777")], thread={"thread_id": "55", "place": "main", "archived": False},
        posted={"t1": {"reply": {"ids": ["8001"], "digest": "old"}}},
    ))
    await world.mirror.sync_once()
    assert thread.sent == ["new"] and world.mirror.cursor == 5


def test_a_refusal_from_clara_is_not_retried_for_ever():
    assert all(temporary(ClaraError(status, "")) for status in (0, 429, 500))
    assert not any(temporary(ClaraError(status, "")) for status in (400, 403, 404, 422))
