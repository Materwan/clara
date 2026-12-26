"""Record what the real Clara server answers, for the design sandbox (web/sandbox).

Builds a throwaway server (a scripted model, a temporary data folder, no connector, no Discord), drives it through its own
API, and writes each answer the web client asks for to web/sandbox/fixtures/<scenario>.json: the status code and the body
of every GET, and the events of every chat turn. The sandbox then replays those answers without the server.

Run from the worktree root:  uv run python scripts/sandbox_record.py full   (a few conversations)
                             uv run python scripts/sandbox_record.py empty  (a fresh server)
Nothing is read from a real data folder or key: the server lives in a temporary folder and is deleted at the end.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlencode

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from clara.app import build_services, create_app, extend, open_database  # noqa: E402
from clara.gate.modes import builtin_default, to_toml  # noqa: E402
from clara.settings import load_settings  # noqa: E402
from fakes import FakeLLM  # noqa: E402

FIXTURES = ROOT / "web" / "sandbox" / "fixtures"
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
    routes[key_of(path, params)] = {"status": response.status_code, "body": body}
    return body


async def chat(http: httpx.AsyncClient, message: str, conversation: str | None) -> list[dict]:
    body = {"message": message, "conversation": conversation, "timezone": "Europe/Paris"}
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


async def main(scenario: str) -> None:
    if scenario not in ("full", "empty"):
        raise SystemExit("usage: sandbox_record.py full|empty")
    llm = FakeLLM()
    with tempfile.TemporaryDirectory(prefix="clara-sandbox-") as folder:
        env = environ(Path(folder))
        settings = load_settings(env, use_file=False)
        db = open_database(settings)
        s = build_services(settings, db, provider_factory=llm.factory)
        extend(s)
        s.runtime.set("default_model", "local:fake")
        s.runtime.set("reader", False)
        token = s.tokens.create("sandbox", "cli")[1]
        app = create_app(s)
        transport = httpx.ASGITransport(app=app)
        routes: dict = {}
        async with httpx.AsyncClient(transport=transport, base_url="http://sandbox.test",
                                     headers={"Authorization": f"Bearer {token}"}) as http:
            turns = await seed(http, llm) if scenario == "full" else []
            # the variants the rail asks for (history, archived) and the chat's list of commands
            listed = await record(http, routes, "/v1/conversations", {"kind": "any", "history": "true", "limit": "200"})
            await record(http, routes, "/v1/conversations", {"kind": "any", "archived": "yes", "limit": "100"})
            await record(http, routes, "/v1/conversations")
            await record(http, routes, "/v1/commands", {"project": "none"})
            # the filtered lists the pages ask for (the values the pages send by default)
            for params in [{"where": "chat"}, {"where": "automation"}]:
                await record(http, routes, "/v1/packs", params)
            await record(http, routes, "/v1/trigger-events", {"limit": "30"})
            await record(http, routes, "/v1/approvals", {"limit": "100"})
            await record(http, routes, "/v1/audit", {"limit": "200"})
            await record(http, routes, "/v1/workspace/tree", {"depth": "6"})
            await record(http, routes, "/v1/workspace/log", {"limit": "100"})
            ids = [item["id"] for item in listed.get("conversations", [])]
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
        db.close()

    OUT = FIXTURES / f"{scenario}.json"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    recorded = {"scenario": scenario, "routes": routes, "turns": turns}
    OUT.write_text(json.dumps(recorded, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(routes)} routes, {len(turns)} chat turns")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else ""))
