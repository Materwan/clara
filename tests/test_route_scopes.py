"""Every write route declares the approval scope it needs (`needs` in api/common.py), and an undeclared one is closed."""

from __future__ import annotations

import httpx
import pytest
from fastapi.routing import APIRoute, iter_route_contexts

from clara import console
from clara.api.common import WRITES, declared
from clara.api.door import create_door_app
from clara.api.middleware import OPEN_PATHS
from clara.app import create_app

SOURCE = "k" + "0" * 32


def routes(app) -> list[tuple[str, str, object]]:
    """(method, path, the route) of everything the app serves, hidden routes too."""
    found = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        # a mount or a WebSocket has no methods and would pass by unseen
        assert getattr(context, "methods", None), f"{context.path} is not a plain HTTP route: it has no declared scope"
        found += [(method, context.path, route) for method in context.methods]
    return found


def writes(app) -> list[tuple[str, str, object]]:
    return [found for found in routes(app) if found[0] in WRITES]


@pytest.mark.parametrize("door", [False, True])
def test_every_write_route_declares_its_scope(services, door):
    app = create_door_app(services).route if door else create_app(services)
    found = writes(app)
    assert found, "no write route seen: the listing above is out of date"
    missing = [f"{m} {p}" for m, p, route in found if not isinstance(route, APIRoute) or declared(route) is None]
    assert not missing, "declare needs(...) on these routes"


def test_public_is_what_needs_no_token(services):
    public = {f"{m} {p}" for m, p, route in writes(create_app(services)) if declared(route).scope == "public"}
    assert public == {"POST /v1/auth/web-login", "POST /v1/events/{source_id}"}
    assert "/v1/auth/web-login" in OPEN_PATHS


def test_every_connection_write_needs_all(services):
    found = {declared(route).scope for _, p, route in writes(create_app(services)) if p.startswith("/v1/connections")}
    assert found == {"all"}


async def call(app, secret: str, method: str, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://clara.test") as http:
        return await http.request(method, path, headers={"Authorization": f"Bearer {secret}"})


def fill(path: str) -> str:
    for name in ("source_id", "mailbox"):
        path = path.replace("{" + name + "}", {"source_id": SOURCE, "mailbox": "gmail"}[name])
    return path.replace("{", "").replace("}", "")


@pytest.mark.parametrize("scope", ["safe", "none"])
async def test_a_lesser_token_is_refused_on_every_route_that_needs_all(services, scope):
    app = create_app(services)
    secret = services.tokens.create("lesser", "script", scope)[1]
    refused = [(m, p) for m, p, route in writes(app) if declared(route).scope == "all"]
    assert refused
    for method, path in refused:
        response = await call(app, secret, method, fill(path).replace("approval_id", "1"))
        assert response.status_code == 403, f"{method} {path}: {response.status_code} {response.text}"
        assert response.json()["error"]["code"] == "forbidden"


async def test_an_undeclared_write_is_open_to_scope_all_only(services):
    app = create_app(services)

    @app.post("/v1/undeclared")
    def undeclared() -> dict:
        return {"ran": True}

    everything = services.tokens.create("everything", "cli")[1]
    for scope in ("safe", "none"):
        secret = services.tokens.create(f"only-{scope}", "script", scope)[1]
        assert (await call(app, secret, "POST", "/v1/undeclared")).status_code == 403
        assert (await call(app, secret, "GET", "/v1/tasks")).status_code == 200
    assert (await call(app, everything, "POST", "/v1/undeclared")).status_code == 200


async def test_the_console_disconnect_needs_all(services):
    lesser = services.tokens.create("lesser", "script", "safe")[0]
    assert "may not change connections" in await console.run(services, "/school disconnect moodle", lesser)
