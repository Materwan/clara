"""The Notifications tab: what it lists, the one read state, and what the store keeps for it."""

from __future__ import annotations

import httpx

from clara.app import create_app
from clara.db.connection import connect
from clara.db.migrate import _apply, migrate, migrations
from clara.events.routing import category_of
from clara.events.store import KINDS, LISTED_KINDS
from clara.timeutil import iso, utcnow


def client(services, name: str, kind: str, approvals: str | None = None) -> httpx.AsyncClient:
    secret = services.tokens.create(name, kind, approvals)[1]
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(services)),
        base_url="http://clara.test",
        headers={"Authorization": f"Bearer {secret}"},
    )


def test_the_listed_kinds_are_the_ones_with_a_category():
    assert set(LISTED_KINDS) == {kind for kind in KINDS if category_of(kind, "", {}) is not None}


async def test_list_read_and_targets(services):
    events = services.events
    first = events.publish("reminder", "Reminder", "Water", conversation_id="c-gone")
    phone = events.publish("notification", "Phone only", "x", targets=("phone",), source="clara")
    events.publish("approval", "Permission", "no")
    events.publish("ask", "A question", "no")
    events.publish("notification", "Discord only", "x", targets=("discord",))
    last = events.publish("alert", "Disk", "full")

    async with client(services, "browser", "web") as web, client(services, "phone", "script", "none") as handset:
        body = (await web.get("/v1/notifications")).json()
        assert [item["id"] for item in body["notifications"]] == [last.id, first.id]
        assert body["unread"] == 2 and body["more"] is False
        assert body["notifications"][1]["conversation"] is None  # it no longer exists
        assert body["notifications"][0]["category_label"] == "Alerts"
        page = (await web.get("/v1/notifications", params={"limit": 1})).json()
        assert page["more"] is True
        older = (await web.get("/v1/notifications", params={"before": last.id})).json()
        assert [item["id"] for item in older["notifications"]] == [first.id]
        assert (await handset.get("/v1/notifications/unread")).json() == {"unread": 3}

        assert (await web.post(f"/v1/notifications/{phone.id}/read")).status_code == 404  # not for this client
        assert (await handset.post(f"/v1/notifications/{first.id}/read")).json() == {"unread": 2}
        assert (await web.get("/v1/notifications/unread")).json() == {"unread": 1}  # one state for every device
        assert (await web.post(f"/v1/notifications/{first.id}/read")).status_code == 200  # twice is fine

        later = events.publish("task", "Task", "unseen")
        assert (await web.post("/v1/notifications/read", json={"up_to": last.id})).json() == {"unread": 1}
        assert events.unread("web") == 1 and events.listed("web")[0][0].id == later.id
        assert events.unread("script", "phone") == 2  # the web did not read what only the phone is shown
        assert (await web.post("/v1/notifications/read", json={})).json() == {"unread": 0}


def test_prune_keeps_the_listed_ones_for_the_whole_time(services):
    events = services.events
    token = services.tokens.create("browser", "web")[0]
    kept = events.publish("reminder", "r", "x")
    gone = events.publish("approval", "a", "x")
    old = events.publish("reminder", "o", "x")
    events.acknowledge(token.id, old.id)
    services.db.execute("UPDATE events SET created_at = ?", (iso(utcnow().replace(year=utcnow().year - 1)),))
    two_days = iso(utcnow().fromtimestamp(utcnow().timestamp() - 2 * 86400, utcnow().tzinfo))
    services.db.execute("UPDATE events SET created_at = ? WHERE id IN (?, ?)", (two_days, kept.id, gone.id))
    events.prune()
    assert events.get(kept.id) is not None
    assert events.get(gone.id) is None and events.get(old.id) is None


def test_what_existed_before_the_migration_is_read(tmp_path):
    found = migrations()
    path = tmp_path / "db.sqlite"
    connection = connect(path)
    for migration in found[:45]:
        _apply(connection, migration)
    connection.execute("INSERT INTO events (kind, created_at) VALUES ('reminder', '2026-12-01T00:00:00+00:00')")
    connection.close()
    migrate(path, tmp_path / "backups")
    connection = connect(path)
    assert connection.execute("SELECT read_at FROM events").fetchone()[0] == "2026-12-01T00:00:00+00:00"
    connection.close()
