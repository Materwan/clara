"""Audit API-1: only a token with scope `all` changes tokens, secrets, settings, models or the process (API and console)."""

from __future__ import annotations

from clara.console import ADMIN_REFUSAL
from test_modes import client_as

WRITES = (
    ("POST", "/v1/admin/tokens", {"name": "mine", "client": "cli", "approvals": "all"}),
    ("PATCH", "/v1/admin/tokens/{me}", {"approvals": "all"}),
    ("DELETE", "/v1/admin/tokens/tester", None),
    ("PUT", "/v1/admin/secrets/brave_api_key", {"value": "x"}),
    ("DELETE", "/v1/admin/secrets/brave_api_key", None),
    ("PUT", "/v1/admin/settings/fallbacks", {"value": []}),
    ("POST", "/v1/admin/debug", {"on": True}),
    ("POST", "/v1/admin/stop", {}),
    ("POST", "/v1/admin/restart", {}),
    ("POST", "/v1/admin/backups", None),
    ("POST", "/v1/admin/update", {"tag": "v9.9.9"}),
    ("PUT", "/v1/admin/providers/ollama", {"enabled": False}),
    ("PATCH", "/v1/admin/models", {"refs": ["ollama:x"], "shown": True}),
    ("PUT", "/v1/admin/models/default", {"ref": "ollama:x"}),
    ("PUT", "/v1/admin/models/upkeep", {"ref": ""}),
    ("PUT", "/v1/admin/models/fallbacks", {"refs": []}),
)
KEYS = ("default_model", "upkeep_model", "fallbacks", "providers_enabled", "debug_until")
COMMANDS = (
    "/tokens create mine cli all", "/tokens revoke tester", "/tokens approvals {me} all",
    "/secrets set brave_api_key x", "/secrets unset brave_api_key", "/stop", "/restart", "/update v9.9.9",
    "/provider disable ollama", "/model ollama:x", "/models hide ollama:x", "/fallbacks clear", "/upkeep none",
    "/debug on", "/backup now",
)


async def test_a_token_without_scope_all_cannot_change_the_administration(services, token):
    before, shown = {key: services.runtime.get(key) for key in KEYS}, services.db.all("SELECT * FROM models")
    for kind in ("discord", "script"):  # the bot (scope safe) and a script made without --approvals (scope none)
        me = f"as-{kind}"
        async with await client_as(services, me, kind) as other:
            for method, path, body in WRITES:
                answer = await other.request(method, path.format(me=me), **({} if body is None else {"json": body}))
                assert answer.status_code == 403, (kind, method, path, answer.text)
            for line in COMMANDS:
                answer = await other.post("/v1/admin/command", json={"line": line.format(me=me)})
                assert answer.json()["output"] == ADMIN_REFUSAL, (kind, line)
            assert "tester" in (await other.post("/v1/admin/command", json={"line": "/tokens"})).json()["output"]
            assert (await other.post("/v1/admin/command", json={"line": "/model"})).json()["output"].startswith("Default")
            assert (await other.get("/v1/admin/tokens")).status_code == 200  # reading stays free
        assert services.tokens.find(me).approvals == ("safe" if kind == "discord" else "none")
    assert services.tokens.find("tester").revoked_at is None and services.tokens.find("mine") is None
    assert {key: services.runtime.get(key) for key in KEYS} == before
    assert services.db.all("SELECT * FROM models") == shown
    assert not services.secrets.has("brave_api_key") and not services.lifecycle.stopping
    assert services.backups is None or services.backups.listing() == []


async def test_a_token_with_scope_all_still_administers(services):
    services.tokens.create("other", "script")
    async with await client_as(services, "phone", "script") as phone:  # the island and the phone: scope `all`
        services.tokens.set_approvals("phone", "all")
        assert (await phone.post("/v1/admin/tokens", json={"name": "new", "client": "cli"})).status_code == 201
        assert (await phone.patch("/v1/admin/tokens/other", json={"approvals": "safe"})).status_code == 200
        assert (await phone.put("/v1/admin/secrets/brave_api_key", json={"value": "x"})).status_code == 200
        assert (await phone.put("/v1/admin/models/upkeep", json={"ref": ""})).status_code == 200
        assert (await phone.post("/v1/admin/restart", json={})).status_code == 409  # past the guard: no launcher here
        line = {"line": "/tokens approvals other none"}
        assert (await phone.post("/v1/admin/command", json=line)).json()["output"] == "other may answer: none"
        line = {"line": "/secrets unset brave_api_key"}
        assert (await phone.post("/v1/admin/command", json=line)).json()["output"] == "brave_api_key: removed"
