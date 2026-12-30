"""The one question tool: `ask` with an action is an approval request (accepted, it runs once; refused or expired, never),
and in an automation's run the question stops the run until it is answered."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from clara.agent.turn import ChatRequest
from clara.gate.approvals import AlreadyAnswered
from clara.gate.modes import Line
from clara.timeutil import iso, utcnow
from fakes import calls
from test_automation_runs import clock, plan, run_due, runs, s, vault_dir  # noqa: F401 (fixtures)
from test_panel import run_turn

NOTE = {"tool": "ws_write", "arguments": {"path": "a.txt", "content": "hello"}}


def web_token(services):
    return services.tokens.find("page") or services.tokens.create("page", "web")[0]


def written(services) -> bool:
    return (services.workspace.root / "a.txt").exists()


async def ask(services, llm, *replies, action=NOTE, answer=None, **request):
    """One web turn that asks with an action; `answer` (if any) is given while the turn waits."""
    llm.replies = [calls(("ask", {"action": action, "message": "Shall I?"})), *replies]

    async def on_event(event):
        if event["type"] == "approval" and answer and event["approval"]["status"] == "pending":
            await services.approvals.decide(event["approval"]["id"], answer, web_token(services))

    return await run_turn(services, "do it", on_event=on_event, **request)


def card(events) -> dict:
    return next(event["approval"] for event in events if event["type"] == "approval")


async def test_an_accepted_ask_runs_the_frozen_call_once(services, llm):
    services.modes.create("Free", [], [Line("approve", tool="ws_write")])
    services.approvals.followup = None
    events = await ask(services, llm, "Waiting.", "Done.", answer="allow_once")
    shown = card(events)
    assert shown["ask"] and shown["tool"] == "ws_write" and shown["arguments"] == NOTE["arguments"]
    assert shown["message"] == "Shall I?" and shown["reason"] and not shown["grantable"]
    settled = services.approvals.get(shown["id"])
    assert settled.status == "done" and written(services)
    audit = [row for row in services.audit.recent(20) if row["approval_id"] == shown["id"] and row["outcome"] == "done"]
    assert len(audit) == 1
    with pytest.raises(AlreadyAnswered):
        await services.approvals.decide(shown["id"], "allow_once", web_token(services))


async def test_a_refused_ask_runs_nothing_and_clara_is_told(services, llm):
    events = await ask(services, llm, "Waiting.", "Fine.", answer="refuse_once")
    assert services.approvals.get(card(events)["id"]).status == "denied" and not written(services)
    assert "refused" in llm.seen[-1]["messages"][-1]["content"]


async def test_a_yes_after_expiry_does_nothing(services, llm):
    object.__setattr__(services.settings, "approval_wait", 0.2)
    events = await ask(services, llm, "Waiting.")
    number = card(events)["id"]
    services.db.execute("UPDATE approvals SET expires_at = ? WHERE id = ?", (iso(utcnow() - timedelta(1)), number))
    with pytest.raises(AlreadyAnswered):
        await services.approvals.decide(number, "allow_once", web_token(services))
    llm.replies = ["It expired."]
    services.approvals.followup_delay = 0
    services.approvals.sweep()
    await _settle(services)
    assert services.approvals.get(number).status == "expired" and not written(services)
    assert "nobody answered" in llm.seen[-1]["messages"][-1]["content"]


async def _settle(services):
    for task in list(services.approvals._tasks):
        await task


async def test_what_the_mode_refuses_or_the_turn_does_not_offer_cannot_be_proposed(services, llm):
    services.modes.create("No write", [], [Line("refuse", tool="ws_write")])
    cid = services.conversations.create("web", mode="No write").id
    events = await ask(services, llm, "No.", conversation=cid)
    assert not services.approvals.list() and not written(services)
    assert next(e["result"] for e in events if e["type"] == "tool").startswith("Refused: ")
    for proposal in (
        {"tool": "ask", "arguments": {}},
        {"tool": "qcm", "arguments": {}},
        {"tool": "load_pack", "arguments": {"pack": "mail"}},
        {"tool": "mail_send", "arguments": {}},  # its pack is off: not offered
        {"tool": "nothing", "arguments": {}},
    ):
        events = await ask(services, llm, "No.", action=proposal)
        assert next(e["result"] for e in events if e["type"] == "tool").startswith("Error: "), proposal
    assert not services.approvals.list()


async def test_a_tainted_ask_says_so_and_a_fourth_one_is_refused(services, llm):
    object.__setattr__(services.settings, "approval_wait", 0.2)
    one = ("ask", {"action": NOTE})
    llm.replies = [calls(one, one, one, one), "Waiting."]
    async with contextlib.aclosing(
        services.agent.turn(ChatRequest(message="do it", client="web", tainted=True))
    ) as stream:
        events = [event async for event in stream]
    assert "tainted" in card(events)["situation"] and len(services.approvals.list("pending")) == 3
    assert "At most 3" in [e["result"] for e in events if e["type"] == "tool"][3]


async def test_an_action_left_running_by_a_stop_is_not_run_again(services, llm):
    object.__setattr__(services.settings, "approval_wait", 0.2)
    number = card(await ask(services, llm, "Waiting."))["id"]
    services.db.execute("UPDATE approvals SET status = 'approved' WHERE id = ?", (number,))
    assert services.approvals.recover() == 1
    assert services.approvals.get(number).status == "failed" and not written(services)


# ---- an automation's run -----------------------------------------------------------------------------------


async def test_a_run_waits_on_an_ask_with_an_action_and_goes_on_when_accepted(s, llm, clock):  # noqa: F811
    s.approvals.followup_delay = 0
    plan(s, per_run=True)
    llm.replies = [calls(("ask", {"action": NOTE, "message": "Write it?"})), calls(("finish_run", {"summary": "x"})), "."]
    await run_due(s, clock, "2026-10-18T21:59:30")
    (run,) = runs(s, s.automations.listing()[0].id)
    (pending,) = s.approvals.list("pending")
    assert run["status"] == "waiting" and pending.ask  # finish_run does not end it while the question waits
    llm.replies = [calls(("finish_run", {"summary": "Written."})), "Done."]
    await s.approvals.decide(pending.id, "allow_once", web_token(s))
    await _settle(s)
    (run,) = runs(s, s.automations.listing()[0].id)
    assert run["status"] == "ok" and written(s)


async def test_closing_a_waiting_run_withdraws_its_card(s, llm, clock):  # noqa: F811
    schedule = plan(s, per_run=True, overlap="replace")
    llm.replies = [calls(("ask", {"action": NOTE})), "Waiting."]
    await run_due(s, clock, "2026-10-18T21:59:30")
    (pending,) = s.approvals.list("pending")
    llm.replies = [calls(("finish_run", {"summary": "No answer."})), "Ok."]
    assert s.automations.close_waiting(schedule.id)
    await s.automations.wait_running()
    assert s.approvals.get(pending.id).status == "denied" and not written(s)
    with pytest.raises(AlreadyAnswered):
        await s.approvals.decide(pending.id, "allow_once", web_token(s))


def test_the_migration_moves_the_mode_lines_to_ask():
    db = sqlite3.connect(":memory:")
    db.executescript(
        "CREATE TABLE approvals (id);"
        "CREATE TABLE mode_packs (mode, pack); CREATE TABLE settings (key, value); CREATE TABLE automations (prompt);"
        "CREATE TABLE mode_verdicts (mode, tool, klass DEFAULT '', target DEFAULT '', verdict,"
        " PRIMARY KEY (mode, tool, klass, target));"
        "INSERT INTO mode_packs VALUES ('run', 'ask_person');"
        "INSERT INTO mode_verdicts (mode, tool, verdict) VALUES ('run', 'ask_questions', 'refuse'),"
        " ('run', 'ask_person', 'ask'), ('chat', 'ask_questions', 'refuse'), ('chat', 'ask_person', 'approve'),"
        " ('glob', 'ask_*', 'refuse');"
    )
    db.execute("INSERT INTO settings VALUES ('hidden_tools', ?)", (json.dumps({"web": ["ask_questions"]}),))
    db.execute("INSERT INTO automations VALUES ('use `ask_person`')")
    migrations = Path(__file__).resolve().parent.parent / "src/clara/db/migrations"
    db.executescript((migrations / "0047_one_ask_tool.sql").read_text())
    assert sorted(db.execute("SELECT mode, tool, verdict FROM mode_verdicts")) == [
        ("chat", "ask", "refuse"),
        ("glob", "ask", "refuse"),
        ("run", "ask", "ask"),
    ]
    assert db.execute("SELECT value FROM settings").fetchone() == ('{"web": ["ask"]}',)
    assert db.execute("SELECT prompt FROM automations").fetchone() == ("use `ask`",)
