"""Clara loads a tool pack herself in a chat, and removes one (packs/loader.py): only the packs her mode lists, checked at the
call, offered from the next round, with no request even when tainted; never in an automation's run or a run nobody watches. A sub agent that a person can read loads as a chat does."""

from __future__ import annotations

import contextlib

from clara.agent.turn import ChatRequest
from clara.gate import CLASSES
from clara.gate.actions import RAISED_WHEN_TAINTED
from clara.gate.modes import builtin_default
from clara.packs.deferred import BOOKED_NEVER
from fakes import calls
from modeset import make, own


def script(llm, *replies):
    """Replies for the model, each recording the tools it was offered and the last message it was given."""
    seen: list[dict] = []

    def wrap(reply):
        def step(messages, tools):
            seen.append({"last": messages[-1]["content"], "tools": {t["function"]["name"]: t["function"]["description"] for t in tools or []}})
            return reply

        return step

    llm.replies = [wrap(reply) for reply in replies]
    return seen


async def chat(services, conversation, message="go", **kwargs):
    events = []
    request = ChatRequest(message=message, client="web", conversation=conversation, **kwargs)
    async with contextlib.aclosing(services.agent.turn(request)) as stream:
        async for event in stream:
            events.append(event)
    return events


def in_mode(services, *packs):
    make(services, "Work", packs=list(packs))
    conversation = services.conversations.create("web", title="t", packs=["web"])
    own(services, conversation.id, "Work")
    return conversation.id


async def test_a_mode_pack_is_not_switched_on_in_a_chat_but_clara_loads_it_and_its_tools_come_next_round(services, llm):
    cid = in_mode(services, "day_activity", "plan")
    seen = script(llm, calls(("load_pack", {"pack": "day_activity"})), "Done.", "Again.")
    events = await chat(services, cid)
    assert not [e for e in events if e["type"] == "approval"]
    assert "day_activity" not in seen[0]["tools"] and "day_activity" in seen[1]["tools"]
    assert "You may load: day_activity (Day activity), plan (Plan)." in seen[0]["tools"]["load_pack"]
    assert seen[1]["last"].startswith("Loaded Day activity")
    assert services.conversations.get(cid).active_packs() == ["web", "day_activity"]  # where the « + » menu reads it
    await chat(services, cid)  # the next turn: still on, and plan is still only loadable
    assert "day_activity" in seen[2]["tools"] and "plan_set" not in seen[2]["tools"]
    assert "You may load: plan (Plan)." in seen[2]["tools"]["load_pack"]


async def test_a_pack_outside_the_mode_is_refused_at_the_call(services, llm):
    cid = in_mode(services, "day_activity")
    seen = script(llm, calls(("load_pack", {"pack": "plan"})), "ok")
    await chat(services, cid)
    assert seen[1]["last"].startswith("Error: Your mode does not let you load Plan")
    assert "plan" not in services.conversations.get(cid).active_packs() and "plan_set" not in seen[1]["tools"]


async def test_a_pack_that_cannot_be_used_is_refused_with_why(services, llm):
    cid = in_mode(services, "mail")
    seen = script(llm, calls(("load_pack", {"pack": "mail"})), "ok")
    await chat(services, cid)
    assert "mail (Mail, cannot be used now)" in seen[0]["tools"]["load_pack"]
    assert seen[1]["last"].startswith("Error: Mail cannot be used now: No mailbox is connected")
    assert "mail" not in services.conversations.get(cid).active_packs()


async def test_a_tainted_turn_still_loads_without_asking(services, llm):
    assert "pack_load" not in RAISED_WHEN_TAINTED
    assert [(x.verdict, x.tainted) for x in builtin_default().lines if x.klass == "pack_load"] == [("approve", "approve")]
    cid = in_mode(services, "day_activity")
    seen = script(llm, calls(("load_pack", {"pack": "day_activity"})), "Done.")
    events = await chat(services, cid, tainted=True)
    assert not [e for e in events if e["type"] == "approval"] and "day_activity" in seen[1]["tools"]


async def test_unload_removes_it_and_a_pack_switched_off_stays_off_at_the_next_turn(services, llm):
    cid = in_mode(services, "day_activity")
    services.conversations.update(cid, packs=["web", "day_activity"])
    seen = script(llm, calls(("unload_pack", {"pack": "day_activity"})), "Done.", "Next.")
    await chat(services, cid)
    assert "day_activity" in seen[0]["tools"] and "day_activity" not in seen[1]["tools"]
    assert seen[1]["last"].startswith("Removed Day activity") and "load_pack" in seen[1]["tools"]
    await chat(services, cid)
    assert services.conversations.get(cid).active_packs() == ["web"] and "day_activity" not in seen[2]["tools"]


async def test_not_offered_in_an_automation_run_or_a_sub_agent_nobody_watches(services):
    make(services, "Work", packs=["day_activity"])
    chat_ = services.conversations.create("web", title="t", mode="Work")
    assert {"load_pack", "unload_pack"}.isdisjoint(services.agent.plan(ChatRequest(message="x", client="web", conversation=chat_.id)).hidden)
    unattended = ChatRequest(message="x", client="server", conversation=chat_.id, mode="unattended")
    assert {"load_pack", "unload_pack"} <= services.agent.plan(unattended).hidden
    sub = services.conversations.create("web", title="s", parent_id=chat_.id, mode="Work")
    nobody = ChatRequest(message="x", client="server", conversation=sub.id, mode="unattended")
    assert {"load_pack", "unload_pack"} <= services.agent.plan(nobody).hidden  # a run nobody watches loads nothing
    schedule = services.automations.create("W", {"type": "once", "at": "2099-01-05T09:00"}, prompt="p")
    shared = services.conversations.create("server", kind="schedule", title="W")
    services.db.execute("UPDATE automations SET conversation_id = ? WHERE id = ?", (shared.id, schedule.id))
    services.modes.set_stored("automations", schedule.id, "Work")
    plan = services.agent.plan(ChatRequest(message="x", client="web", conversation=shared.id))
    assert {"load_pack", "unload_pack"} <= plan.hidden and "day_activity" in plan.conversation.active_packs()


async def test_a_sub_agent_of_a_chat_loads_a_pack_as_a_chat_does_and_its_mode_switches_none_on(services, llm):
    make(services, "Work", packs=["day_activity", "plan"])
    parent = services.conversations.create("web", title="p", packs=["web"], mode="Work")
    sub = services.conversations.create("web", title="s", packs=["web"], parent_id=parent.id, mode="Work")
    seen = script(llm, calls(("load_pack", {"pack": "day_activity"})), "Done.")
    events = await chat(services, sub.id)
    assert not [e for e in events if e["type"] == "approval"]
    assert "day_activity" not in seen[0]["tools"] and "day_activity" in seen[1]["tools"]  # offered from the next round
    assert "You may load: day_activity (Day activity), plan (Plan)." in seen[0]["tools"]["load_pack"]
    assert services.conversations.get(sub.id).active_packs() == ["web", "day_activity"]  # plan is only loadable
    assert services.conversations.get(parent.id).active_packs() == ["web"]  # the parent is not touched


def test_the_class_and_its_tools(services):
    assert services.toolbox.get("load_pack").classes == ("pack_load",) == services.toolbox.get("unload_pack").classes
    assert "pack_load" in CLASSES and {"load_pack", "unload_pack"} <= set(BOOKED_NEVER)
