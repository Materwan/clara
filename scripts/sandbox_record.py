"""Record what the real Clara server answers: the API contract of the clients, and the design sandbox (web/sandbox).

Builds a throwaway server (a scripted model, a temporary data folder, no connector, no Discord), drives it through its own
API, and writes each answer the web client asks for to web/sandbox/fixtures/<scenario>.json: the status code and the body
of every GET, and the events of every chat turn. The sandbox replays `full` and `empty` without the server; `contract`
holds a sample of what the web site, the island and the phone read, with every list filled. tests/test_api_contract.py
records all three again and fails when the shape of an answer differs from the committed file.

Run from the worktree root:  uv run python scripts/sandbox_record.py            (all three)
                             uv run python scripts/sandbox_record.py contract   (or full, or empty)
What changes at each run (ids, dates, durations, the temporary folder) is replaced by fixed values, so that a re-run
rewrites only what the server really answers differently.
Nothing is read from a real data folder or key: the server lives in a temporary folder and is deleted at the end.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from clara.app import build_services, create_app, extend, open_database  # noqa: E402
from clara.gate.modes import builtin_default, to_toml  # noqa: E402
from clara.llm.types import LlmChunk, LlmError  # noqa: E402
from clara.settings import load_settings  # noqa: E402
from fakes import FakeLLM, FakeTranscriber, Hang, calls  # noqa: E402

FIXTURES = ROOT / "web" / "sandbox" / "fixtures"
SCENARIOS = ("full", "empty", "contract")
KEY = "ab" * 32

PLAN = """Here is a plan for the week:

- **Monday**: write the report for the team
- **Tuesday**: meet the supplier at 10:00
- **Wednesday**: free afternoon

```python
print("Have a good week")
```

Tell me what you want to change."""

SHORT = "Done. The file is saved in your workspace."

CONVERSATIONS = [
    ("Plan the week", ["Plan my week, please."], [PLAN]),
    ("A longer chat", ["What is a good name for a cat?", "Give me three more.", "Thanks, I keep the first one."],
     ["Milo is a classic choice.", "Ginger, Pepper and Tofu.", "You are welcome."]),
    ("Notes on a file", ["Save a note called ideas.txt."], [SHORT]),
]


def environ(folder: Path) -> dict[str, str]:
    (folder / "default-mode.toml").write_text(to_toml(builtin_default()), encoding="utf-8")
    return {
        "CLARA_DEFAULT_MODE_FILE": str(folder / "default-mode.toml"),
        "CLARA_DATA_DIR": str(folder / "data"),
        "CLARA_SECRET_KEY": KEY,
        "CLARA_TIMEZONE": "Europe/Paris",
        "CLARA_TAILSCALE": "off",
        "CLARA_RUN": "off",
        "CLARA_CHECK_PERMISSIONS": "false",
        "CLARA_OLLAMA_HOSTS": "local=http://127.0.0.1:9",
        "CLARA_APPROVAL_WAIT": "2",
        "CLARA_WORKSPACE": str(folder / "workspace"),
    }


def key_of(path: str, params: dict | None = None) -> str:
    """The key of a recorded GET: its path and its query string sorted by name, as the sandbox (mock-api.ts) builds it."""
    query = urlencode(sorted((params or {}).items()))
    return f"GET {path}" + (f"?{query}" if query else "")


async def record(http: httpx.AsyncClient, routes: dict, path: str, params: dict | None = None) -> object:
    response = await http.get(path, params=params)
    try:
        body = response.json()
    except ValueError:
        body = response.text
    routes.setdefault(key_of(path, params), {"status": response.status_code, "body": body})  # the first sample stays
    return body


async def chat(http: httpx.AsyncClient, message: str, conversation: str | None, **more) -> list[dict]:
    body = {"message": message, "conversation": conversation, "timezone": "Europe/Paris", **more}
    events = []
    async with http.stream("POST", "/v1/chat/stream", json=body) as response:
        async for line in response.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


async def seed(http: httpx.AsyncClient, llm: FakeLLM) -> list[dict]:
    turns = []
    for title, questions, replies in CONVERSATIONS:
        llm.replies.extend(replies)
        created = await http.post("/v1/conversations", json={"title": title})
        conversation = created.json()["id"]
        for question in questions:
            turns.append({"message": question, "events": await chat(http, question, conversation)})
        if title == "Plan the week":
            await http.patch(f"/v1/conversations/{conversation}", json={"pinned": True})
        if title == "Notes on a file":
            await http.patch(f"/v1/conversations/{conversation}", json={"archived": True})
    return turns


async def post(http: httpx.AsyncClient, routes: dict, path: str, body: dict | None = None,
               method: str = "POST", name: str = "", **options) -> None:
    """A write whose answer a client reads, kept in the fixtures too (`name` stands for an id in the path)."""
    response = await http.request(method, path, json=body, **options)
    routes[f"{method} {name or path}"] = {"status": response.status_code, "body": response.json()}


async def made(http: httpx.AsyncClient, path: str, body: dict) -> dict:
    """Something to find in a list. A refused seed would leave the list empty and its items unchecked."""
    response = await http.post(path, json=body)
    if response.status_code >= 300:
        raise RuntimeError(f"seeding {path}: {response.status_code} {response.text}")
    return response.json()


async def seed_lists(http: httpx.AsyncClient) -> None:
    await made(http, "/v1/modes", {"name": "Mail reader", "packs": ["mail"]})
    await made(http, "/v1/automations", {"name": "Mail digest", "prompt": "Summarise the new mail.",
                                         "when": {"type": "event", "kind": "mail.received"}})


def seed_notifications(s, conversation: str | None) -> None:
    """A few of each look for the Notifications tab."""
    for kind, source, title, text, payload in (
        ("reminder", "reminders", "Reminder", "Water the plants.", {}),
        ("schedule", "schedules", "Mail digest", "Two mails, nothing urgent.", {}),
        ("alert", "server", "Backup", "The last backup failed.", {}),
        ("notification", "clara", "Invoice", "A mail asks you to pay an invoice by Friday.", {"tainted": True}),
    ):
        about = conversation if kind == "schedule" else None
        s.events.publish(kind, title, text, source=source, payload=payload, conversation_id=about)


async def until(found):
    """Poll until `found` returns something (the server runs in the same event loop)."""
    for _ in range(500):
        if result := await found():
            return result
        await asyncio.sleep(0.01)
    raise RuntimeError("the recorder waited for something that never came")


def slow_sub_agent(messages: list[dict], tools) -> str | Hang:
    """The sub agent answers after its parent has started waiting for it, so the `wait` events are always sent."""
    return Hang(0.3, "Done.") if messages[-1].get("content", "").startswith("Count the beans") else "Done."


async def seed_contract(http: httpx.AsyncClient, island: httpx.AsyncClient, s, llm: FakeLLM, routes: dict) -> list[dict]:
    """Fill every list the clients read, and drive the chat through the events they handle. Returns those events."""
    events: list[dict] = []
    await seed_lists(http)
    await made(http, "/v1/projects", {"name": "Garden"})
    await made(http, "/v1/memory/facts", {"text": "The garden faces south."})
    await made(http, "/v1/reminders", {"text": "Water the plants", "at": "2030-01-01T09:00"})
    await made(http, "/v1/tasks", {"title": "Buy seeds", "due": "2030-01-02T09:00", "reminders": ["2030-01-01T09:00"]})
    await made(http, "/v1/skills", {"skill_md": "---\nname: tidy\ndescription: Tidy a note.\n---\nTidy the note."})
    source = await made(http, "/v1/event-sources", {"name": "Sensor", "fields": {"state": "text"}})
    await made(http, f"/v1/event-sources/{source['source']['kind']}/fire", {"data": {"state": "dry"}})

    # plan, file, QCM, questions, the sub agent's wait: one followed answer
    conversation = (await made(http, "/v1/conversations", {"title": "Everything", "packs": ["plan", "qcm"]}))["id"]
    seed_notifications(s, conversation)
    question = {"header": "Colour", "question": "Which colour?",
                "options": [{"label": "Red", "description": "Warm"}, {"label": "Blue"}]}
    llm.replies.extend([
        [LlmChunk(thinking="Let me see.")] + calls(
            ("plan_set", {"title": "Garden", "steps": [{"text": "Dig", "status": "doing", "note": "Today"}]}),
            ("ws_write", {"path": "notes/ideas.txt", "content": "Beans"}),
            ("present", {"path": "notes/ideas.txt"}),
            ("qcm", {"title": "Plants", "questions": [{"text": "Is a bean a plant?", "type": "single",
                                                       "options": ["Yes", "No"], "correct": [0]}]})),
        calls(("ask_questions", {"questions": [question]})),
        calls(("delegate", {"task": "Count the beans.", "title": "Beans"})),
        slow_sub_agent, slow_sub_agent, slow_sub_agent,
    ])
    turn = asyncio.create_task(chat(http, "Plan my garden.", conversation, keep_running=True))

    async def asked():
        return (await island.get("/v1/questions")).json()["questions"]

    ask = (await until(asked))[0]
    await record(island, routes, "/v1/questions")
    follow = asyncio.create_task(http.get(f"/v1/conversations/{conversation}/run"))
    await asyncio.sleep(0.05)
    await post(island, routes, f"/v1/conversations/{conversation}/questions/{ask['id']}",
               {"answers": [{"options": [0]}]}, name="/v1/conversations/{conversation}/questions/{ask}")
    events += await turn
    followed = (await follow).text.splitlines()
    events += [json.loads(line[6:]) for line in followed if line.startswith("data: ")][:1]  # `resume`

    # an approval asked during an answer, granted for the next calls
    await made(http, "/v1/modes", {"name": "Careful", "verdicts": [{"class": "ws_write", "verdict": "ask"}]})
    careful = (await made(http, "/v1/conversations", {"title": "Careful", "mode": "Careful"}))["id"]

    async def pending():
        return (await island.get("/v1/approvals", params={"status": "pending"})).json()["approvals"]

    llm.replies.extend([calls(("ws_write", {"path": "a.txt", "content": "a"})), "Done.", "Done."])
    turn = asyncio.create_task(chat(http, "Write a.", careful))
    held = (await until(pending))[0]
    await post(http, routes, f"/v1/approvals/{held['id']}/grant", name="/v1/approvals/{approval}/grant")
    events += await turn
    await record(http, routes, f"/v1/conversations/{careful}/grants")

    # an approval nobody waits for: pending, pushed as an event, then answered from the island
    other = (await made(http, "/v1/conversations", {"title": "Later", "mode": "Careful"}))["id"]
    llm.replies.extend([calls(("ws_write", {"path": "b.txt", "content": "b"})), "I asked you."])
    await post(http, routes, "/v1/chat", {"message": "Write b.", "conversation": other})
    await record(island, routes, "/v1/approvals", {"status": "pending"})
    held = (await until(pending))[0]
    await post(island, routes, f"/v1/approvals/{held['id']}/decide", {"answer": "refuse_once"},
               name="/v1/approvals/{approval}/decide")

    # a client's own tool, and an answer that fails
    tool = {"type": "function", "function": {"name": "local_time", "description": "The time",
                                             "parameters": {"type": "object", "properties": {}}}}
    llm.replies.extend([calls(("local_time", {})), "Noon."])
    turn = asyncio.create_task(chat(http, "What time is it?", None, tools=[tool]))

    async def waiting():
        return next(iter(s.agent._pending.items()), None)

    turn_id, request = await until(waiting)
    await made(http, f"/v1/turns/{turn_id}/tool-results",
               {"results": [{"id": next(iter(request.expected)), "content": "12:00"}]})
    events += await turn
    llm.replies.append(LlmError("The model is down.", 500))
    events += await chat(http, "Are you there?", None)

    llm.replies.extend(["ok"] * 5)
    await made(http, f"/v1/conversations/{conversation}/goal", {"text": "--turns 1 The beans are counted."})

    async def idle():
        return s.agent.runs.of(conversation) is None

    await until(idle)

    # what the island and the phone ask
    await http.get("/v1/admin/models")  # asks the providers
    response = await http.patch("/v1/admin/models", json={"refs": ["local:fake"], "shown": True})
    response.raise_for_status()
    await record(island, routes, "/v1/models")
    s.dictation.engine = FakeTranscriber()
    await post(island, routes, "/v1/dictation", params={"client": "island"}, content=b"audio",
               headers={"Content-Type": "audio/wav"})
    await record(island, routes, "/v1/dictation/clients/island")
    await post(island, routes, "/v1/dictation/clients/island/conversation")
    await post(http, routes, "/v1/notifications", {"text": "The seeds arrived."})
    await record(island, routes, "/v1/events", {"limit": "8"})
    await record(island, routes, "/v1/auth/me")
    await post(island, routes, "/v1/approvals/999999/decide", {"answer": "refuse_once"},
               name="/v1/approvals/{gone}/decide")
    await post(http, routes, "/v1/admin/models/default", {"ref": "local:fake"}, method="PUT")
    return events


def in_order(conversations: list[dict]) -> list[dict]:
    """By title: the server's own order (last written first) ties within a second, differently at each run."""
    return sorted(conversations, key=lambda item: (item["title"], item.get("preview", "")))


def normalise(recorded: dict, folder: str) -> dict:
    """Fixed values for what differs from one run to the next: ids, dates, durations, commits, the temporary folder."""
    fixed = {"uptime": 1.0, "seconds": 2.0, "duration_ms": 0, "modified": 1767258000.0, "disk_percent": 10.0}

    def walk(value):
        if isinstance(value, dict):
            return {key: fixed[key] if key in fixed and isinstance(item, (int, float))
                    else walk(in_order(item) if key == "conversations" and isinstance(item, list) else item)
                    for key, item in value.items()}
        return [walk(item) for item in value] if isinstance(value, list) else value

    text = json.dumps(walk(recorded), ensure_ascii=False).replace(folder, "/srv/clara-sandbox")
    text = re.sub(r"\d{1,2} [A-Z][a-z]{2} \d\d:\d\d", "1 Jan 09:00", text)  # in a dictation conversation's title
    text = re.sub(r'("commit": "|commit )[0-9a-f]{7,40}', r"\g<1>0000001", text)
    seen: dict[str, str] = {}

    def numbered(match: re.Match) -> str:
        prefix = "c" if len(match[0]) == 17 else ""
        return seen.setdefault(match[0], f"{prefix}{len(seen) + 1:0{len(match[0]) - len(prefix)}x}")

    text = re.sub(r"(?<![0-9a-f])(?:c[0-9a-f]{16}|[0-9a-f]{32}|[0-9a-f]{12})(?![0-9a-f])", numbered, text)

    def moment(match: re.Match) -> str:
        time = f"{match[1]}09:00{':00' if match[2] else ''}" if match[1] else ""
        return "2026-01-01" + time + ("Z" if match[3] == "Z" else "+00:00" if match[3] else "")

    text = re.sub(r"\d{4}-\d\d-\d\d(?:([T ])\d\d:\d\d(:\d\d(?:\.\d+)?)?)?(Z|[+-]\d\d:\d\d)?", moment, text)
    return json.loads(text)


async def recording(scenario: str) -> dict:
    """What a throwaway server answers in this scenario, as its fixture file holds it."""
    llm = FakeLLM()
    with tempfile.TemporaryDirectory(prefix="clara-sandbox-") as folder:
        env = environ(Path(folder))
        settings = load_settings(env, use_file=False)
        db = open_database(settings)
        s = build_services(settings, db, provider_factory=llm.factory)
        extend(s)
        s.runtime.set("default_model", "local:fake")
        s.runtime.set("reader", False)
        transport = httpx.ASGITransport(app=create_app(s))

        def client(name: str, kind: str, approvals: str | None = None) -> httpx.AsyncClient:
            token = s.tokens.create(name, kind, approvals)[1]
            return httpx.AsyncClient(transport=transport, base_url="http://sandbox.test",
                                     headers={"Authorization": f"Bearer {token}"})

        routes: dict = {}
        result: dict = {"scenario": scenario, "routes": routes}
        kind = "web" if scenario == "contract" else "cli"
        async with client("sandbox", kind) as http, client("island", "script", "all") as island:
            if scenario == "contract":
                result["events"] = await seed_contract(http, island, s, llm, routes)
            else:
                result["turns"] = await seed(http, llm) if scenario == "full" else []
                if scenario == "full":
                    await seed_lists(http)
                    plan = s.db.value("SELECT id FROM conversations WHERE title = 'Plan the week'")
                    seed_notifications(s, plan)
            await record_pages(http, routes)
        s.traffic.close()
        db.close()
        return normalise(result, folder)


async def record_pages(http: httpx.AsyncClient, routes: dict) -> None:
    """Every GET the web client's pages ask for."""
    for path in ("/v1/admin/backups", "/v1/admin/discord", "/v1/admin/secrets", "/v1/admin/tokens", "/v1/admin/usage",
                 "/v1/admin/usage/history", "/v1/deferred", "/v1/memory/facts", "/v1/workspace/runs"):
        await record(http, routes, path)
    for project in (await record(http, routes, "/v1/projects"))["projects"]:
        await record(http, routes, f"/v1/projects/{project['id']}")
    for automation in (await record(http, routes, "/v1/automations"))["automations"]:
        await record(http, routes, f"/v1/automations/{automation['id']}/runs")
    for source in (await record(http, routes, "/v1/event-sources"))["sources"]:
        await record(http, routes, f"/v1/event-sources/{source['kind']}/events")
    # the variants the rail asks for (history, archived) and the chat's list of commands
    listed = await record(http, routes, "/v1/conversations", {"kind": "any", "history": "true", "limit": "200"})
    await record(http, routes, "/v1/conversations", {"kind": "any", "archived": "yes", "limit": "100"})
    await record(http, routes, "/v1/conversations")
    await record(http, routes, "/v1/commands", {"project": "none"})
    # the filtered lists the pages ask for (the values the pages send by default)
    for params in [{"where": "chat"}, {"where": "automation"}]:
        await record(http, routes, "/v1/packs", params)
    await record(http, routes, "/v1/trigger-events", {"limit": "30"})
    await record(http, routes, "/v1/notifications", {"limit": "100"})
    await record(http, routes, "/v1/notifications/unread")
    await record(http, routes, "/v1/approvals", {"limit": "100"})
    await record(http, routes, "/v1/audit", {"limit": "200"})
    await record(http, routes, "/v1/workspace/tree", {"depth": "6"})
    await record(http, routes, "/v1/workspace/log", {"limit": "100"})
    ids = [item["id"] for item in in_order(listed.get("conversations", []))]
    for conversation in ids:
        await record(http, routes, f"/v1/conversations/{conversation}")
        await record(http, routes, f"/v1/conversations/{conversation}/messages")
        await record(http, routes, f"/v1/conversations/{conversation}/mode")
        for part in ("grants", "panel", "goal", "plan", "sub-agents"):
            await record(http, routes, f"/v1/conversations/{conversation}/{part}")
    modes = await record(http, routes, "/v1/modes")
    for mode in modes.get("modes", []):
        await record(http, routes, f"/v1/modes/{mode['name']}")
    for path, params in [
        ("/v1/auth/me", None), ("/v1/approvals", {"status": "pending"}), ("/v1/admin/alerts", None),
        ("/v1/models", None), ("/v1/packs", None), ("/v1/tools", None), ("/v1/projects", None), ("/v1/connections", None),
        ("/v1/memory/scopes", None), ("/v1/feeds", None), ("/v1/trigger-events", None), ("/v1/skills", None),
        ("/v1/tasks", None), ("/v1/reminders", None), ("/v1/automations", None), ("/v1/event-sources", None),
        ("/v1/admin/status", None), ("/v1/admin/settings", None), ("/v1/admin/models", None),
        ("/v1/admin/providers", None), ("/v1/dictation/clients", None), ("/v1/workspace", None),
        ("/v1/vault", None), ("/v1/retention/preview", None), ("/v1/usage", None),
    ]:
        await record(http, routes, path, params)
    health = await http.get("/health")
    routes["GET /health"] = {"status": health.status_code, "body": health.text}


async def main(scenarios: list[str]) -> None:
    if unknown := set(scenarios) - set(SCENARIOS):
        raise SystemExit(f"usage: sandbox_record.py [{' '.join(SCENARIOS)}] (not {', '.join(unknown)})")
    for scenario in scenarios or SCENARIOS:
        recorded = await recording(scenario)
        out = FIXTURES / f"{scenario}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(recorded, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}: {len(recorded['routes'])} routes")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
