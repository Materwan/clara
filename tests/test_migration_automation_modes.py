"""Schema version 43: an automation's `tools` and `packs` become a mode that keeps what it could do."""

from __future__ import annotations

import fnmatch
import json

import pytest

from clara.db.connection import connect
from clara.db.migrate import _apply, migrations, schema_version
from clara.packs.registry import PACKS

NOW = "2026-12-02T10:00:00+00:00"
MAIL_TOOLS = next(pack.tools for pack in PACKS if pack.id == "mail")


def database(path):
    connection = connect(path)
    for migration in migrations()[:42]:
        _apply(connection, migration)
    return connection


def automation(connection, name, *, tools=(), packs=(), kinds=(), action="run", mode=None, project=None) -> int:
    tree = {"type": "or", "of": [{"type": "event", "kind": kind, "filter": None} for kind in kinds]
            or [{"type": "cron", "expr": "0 9 * * *"}]}
    cursor = connection.execute(
        "INSERT INTO automations (name, tree, kinds, action, prompt, packs, tools, mode, project_id, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, 'x', ?, ?, ?, ?, ?, ?)",
        (name, json.dumps(tree), "," + ",".join(kinds) + "," if kinds else ",", action, json.dumps(list(packs)),
         json.dumps(list(tools)), mode, project, NOW, NOW),
    )
    return int(cursor.lastrowid)


def mode(connection, name, packs=(), lines=()):
    connection.execute("INSERT INTO modes (name, created_at, updated_at) VALUES (?, ?, ?)", (name, NOW, NOW))
    connection.executemany("INSERT INTO mode_packs (mode, pack) VALUES (?, ?)", [(name, pack) for pack in packs])
    connection.executemany(
        "INSERT INTO mode_verdicts (mode, tool, klass, target, verdict, tainted) VALUES (?, ?, ?, ?, ?, ?)",
        [(name, *line) for line in lines],
    )


def upgrade(connection):
    _apply(connection, migrations()[42])


def stored(connection, name):
    packs = [row[0] for row in connection.execute("SELECT pack FROM mode_packs WHERE mode = ? ORDER BY rowid", (name,))]
    lines = connection.execute(
        "SELECT tool, klass, target, verdict, tainted FROM mode_verdicts WHERE mode = ? ORDER BY rowid", (name,)
    ).fetchall()
    return packs, [tuple(line) for line in lines]


def mode_of(connection, automation_id):
    return connection.execute("SELECT mode FROM automations WHERE id = ?", (automation_id,)).fetchone()[0]


def refused(lines):
    """The tools these lines refuse, by name or by glob, among the tools there are."""
    names = {tool for pack in PACKS for tool in pack.tools} | {"notify", "remember", "ws_read", "ws_write", "vault_read"}
    return {name for name in names if any(fnmatch.fnmatchcase(name, line[0]) for line in lines if line[3] == "refuse")}


@pytest.fixture
def connection(tmp_path):
    connection = database(tmp_path / "clara.db")
    yield connection
    connection.close()


def test_a_tools_list_becomes_a_mode_that_refuses_the_rest(connection):
    one = automation(connection, "Invoices", tools=["mail_read", "notify"], kinds=["mail.received"])
    upgrade(connection)
    name = mode_of(connection, one)
    packs, lines = stored(connection, name)
    assert name == "Invoices"
    assert packs == ["web", "mail"]  # the pack on by default, and the pack of the tool it named
    gone = refused(lines)
    assert "mail_read" not in gone and "notify" not in gone
    assert {"mail_send", "mail_search", "web_fetch", "web_search", "remember", "ws_write", "vault_read"} <= gone
    assert all(line[3:] == ("refuse", "refuse") and not line[1] and not line[2] for line in lines)
    assert len(lines) < 40  # families are one glob each


def test_packs_only_keeps_every_tool_of_them_and_leaves_web_out(connection):
    one = automation(connection, "Reader", packs=["mail"])
    upgrade(connection)
    packs, lines = stored(connection, mode_of(connection, one))
    assert packs == ["web", "mail"]
    assert refused(lines) == {"web_fetch", "web_search"}  # its conversation never had the pack on by default


def test_packs_only_that_lists_web_has_no_refusal(connection):
    one = automation(connection, "Browser", packs=["web", "plan"])
    upgrade(connection)
    assert stored(connection, mode_of(connection, one)) == (["web", "plan"], [])


def test_a_list_and_packs_together(connection):
    one = automation(connection, "Both", tools=["mail_read"], packs=["github"])
    upgrade(connection)
    packs, lines = stored(connection, mode_of(connection, one))
    assert packs == ["web", "mail", "github"]
    gone = refused(lines)
    assert "mail_read" not in gone and {"mail_send", "github_read", "github_write"} <= gone  # only `tools` was allowed


def test_a_glob_in_the_list_keeps_every_tool_it_matches(connection):
    one = automation(connection, "Mails", tools=["mail_*", "web_fetch"])
    upgrade(connection)
    packs, lines = stored(connection, mode_of(connection, one))
    assert packs == ["web", "mail"]
    gone = refused(lines)
    assert not gone & (MAIL_TOOLS | {"web_fetch"}) and "web_search" in gone and "remember" in gone


def test_no_list_gives_the_read_tools_of_its_trigger_and_notify(connection):
    one = automation(connection, "Mail hook of mine", kinds=["mail.received"])
    upgrade(connection)
    packs, lines = stored(connection, mode_of(connection, one))
    assert packs == ["web", "mail"]
    gone = refused(lines)
    assert not gone & {"mail_search", "mail_read", "mail_attachment_read", "notify"}
    assert {"mail_send", "mail_draft", "mail_trash", "web_fetch", "remember"} <= gone


def test_identical_modes_are_shared_under_a_generic_name(connection):
    first = automation(connection, "Mails A", kinds=["mail.received"])
    second = automation(connection, "Mails B", kinds=["mail.received"])
    third = automation(connection, "Morning", kinds=[])
    fourth = automation(connection, "Evening", kinds=[])
    pushes = automation(connection, "Pushes", kinds=["github.push"])
    upgrade(connection)
    assert mode_of(connection, first) == mode_of(connection, second) == "Mail hook"
    assert mode_of(connection, third) == mode_of(connection, fourth) == "Notify only"
    assert mode_of(connection, pushes) == "Pushes"  # alone: its own name
    assert not refused(stored(connection, "Notify only")[1]) & {"notify"}
    assert stored(connection, "Notify only")[0] == ["web"]
    assert connection.execute("SELECT COUNT(*) FROM modes").fetchone()[0] == 3
    assert connection.execute("SELECT COUNT(*) FROM audit_log WHERE tool = 'mode'").fetchone()[0] == 3


def test_a_source_that_is_gone_has_no_read_tools(connection):
    gone = automation(connection, "Old source", kinds=["custom.revoked"])
    nothing = automation(connection, "Nothing", kinds=[])
    upgrade(connection)
    assert mode_of(connection, gone) == mode_of(connection, nothing) == "Notify only"  # `notify` alone, as for an instant


def test_two_automations_with_the_same_list_share_the_first_ones_name(connection):
    one = automation(connection, "First", tools=["mail_read"])
    two = automation(connection, "Second", tools=["mail_read"])
    other = automation(connection, "Third", tools=["mail_search"])
    upgrade(connection)
    assert mode_of(connection, one) == mode_of(connection, two) == "First"
    assert mode_of(connection, other) == "Third"


def test_names_are_checked_against_existing_modes_and_cut(connection):
    mode(connection, "Invoices")
    mode(connection, "invoices 2")
    long = "A very long name of an automation that goes on"
    one = automation(connection, "invoices", tools=["mail_read"])
    two = automation(connection, long, tools=["mail_search"])
    three = automation(connection, long + " again", tools=["mail_draft"])
    four = automation(connection, "a/b?c#d%e", tools=["mail_send"])
    five = automation(connection, "Default", tools=["mail_label"])
    upgrade(connection)
    assert mode_of(connection, one) == "invoices 3"
    assert mode_of(connection, two) == long[:30].rstrip()
    assert len(mode_of(connection, two)) <= 30
    assert mode_of(connection, three) == long[:28].rstrip() + " 2"  # the same first 30 characters
    assert mode_of(connection, four) == "a b c d e"
    assert mode_of(connection, five) == "Default 2"  # `default` is the default mode's name


def test_a_notify_automation_gets_no_mode(connection):
    one = automation(connection, "Tell me", kinds=["mail.received"], action="notify")
    upgrade(connection)
    assert mode_of(connection, one) is None


def test_its_own_mode_is_copied_and_never_changed(connection):
    mode(connection, "Work", ["plan"], [("mail_send", "", "", "ask", "ask"), ("mail_send", "", "*@epita.fr", "approve", "ask"),
                                       ("remember", "", "", "approve", "approve")])
    one = automation(connection, "Chosen", tools=["mail_read"], mode="Work")
    upgrade(connection)
    assert stored(connection, "Work")[0] == ["plan"] and len(stored(connection, "Work")[1]) == 3
    name = mode_of(connection, one)
    assert name == "Chosen"
    packs, lines = stored(connection, name)
    assert packs == ["web", "mail", "plan"]  # the registry's order
    assert ("mail_send", "", "", "refuse", "refuse") in lines and ("remember", "", "", "refuse", "refuse") in lines
    assert not [line for line in lines if line[0] == "mail_send" and line[1:3] != ("", "")]  # the exception no longer outweighs it
    assert ("mail_read", "", "", "refuse", "refuse") not in lines


def test_an_own_mode_with_nothing_to_add_is_kept(connection):
    mode(connection, "Free", ["web", "mail"])
    one = automation(connection, "Chosen", packs=["web"], mode="Free")  # packs only: every tool, the web pack is listed
    upgrade(connection)
    assert mode_of(connection, one) == "Free"


def test_a_project_s_mode_is_the_base_when_it_has_no_mode_of_its_own(connection):
    mode(connection, "House", ["plan"], [("remember", "", "", "ask", "ask")])
    connection.execute("INSERT INTO projects (id, name, mode, created_at, updated_at) VALUES (1, 'P', 'House', ?, ?)", (NOW, NOW))
    one = automation(connection, "Follows", tools=["notify"], project=1)
    upgrade(connection)
    packs, lines = stored(connection, mode_of(connection, one))
    assert "plan" in packs and ("remember", "", "", "refuse", "refuse") in lines  # the project's `ask` is made a refusal


def test_the_columns_go_and_the_version_is_set(connection):
    automation(connection, "One", tools=["mail_read"])
    upgrade(connection)
    columns = {row[1] for row in connection.execute("PRAGMA table_info(automations)")}
    assert "tools" not in columns and "packs" not in columns and "mode" in columns
    assert schema_version(connection) == 43


def test_the_framework_runs_it_in_one_transaction_with_a_backup(tmp_path):
    from clara.db.migrate import migrate

    path = tmp_path / "data" / "clara.db"
    path.parent.mkdir()
    connection = database(path)
    one = automation(connection, "Invoices", tools=["mail_read"])
    connection.commit()
    connection.close()
    before, after, backup = migrate(path, tmp_path / "backups")
    assert (before, after) == (42, len(migrations())) and backup is not None
    connection = connect(path)
    try:
        assert mode_of(connection, one) == "Invoices"
        assert schema_version(connection) == len(migrations())
    finally:
        connection.close()
