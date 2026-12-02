"""Schema version 43: an automation receives a mode, not a list of tools (DECISIONS.md, 2026-12-02).

Until now an automation had its own `packs` and `tools`, and a run never had more than them (or, with no list, more than the read
tools of its trigger and `notify`). From now on its **mode** gives its runs their packs and their verdicts, and a trigger narrows
nothing. This migration keeps what each automation could do, then drops the two columns.

This migration is Python because it makes modes. It runs in the one transaction that also sets the version, after the automatic
backup. It does not import the live code (a migration must say the same thing in any later release): the packs, the tool names and
the read tools of the kinds of event are copied below as they were at version 43.

What becomes of each automation whose action is `run` (a `notify` one never had tools or packs and gets no mode)
------------------------------------------------------------------------------------------------------------------
1. **What it could use.** Its `tools` (names or globs); else, when it listed packs only, every tool of them; else (no list) the read
   tools of the kinds of event in its trigger and `notify` (an automation with instants only had `notify` alone). A glob is matched
   with `fnmatch` over the names below: the core tools of version 43 and the tools of the packs. A tool that did not exist then
   cannot be matched, and a kind that no longer exists (a source of events that was revoked: `custom.<name>` kinds have no read
   tools anyway) gives no tool. LIMIT: the old rule looked at the kinds of the events that started a run, the mode cannot: an
   automation with an event and an instant in its trigger gets the read tools of the event's kind for both.
2. **Its packs** (the mode's packs): its `packs`, the packs of the mode it had (its own, else its project's: that mode's packs
   were switched on in its runs), and, when it had a list or none, the packs that held the tools it could use (only the packs a run
   may have, `where` `both`) and the packs on by default (`web`), as `Packs.starting_with` did.
3. **Its refusals.** A tool its runs could not use before, and that they would now see (its pack is on, or it is in no pack), gets
   a line `refuse` (normal and tainted) so the effect stays the same: the tools of the packs it was not allowed to use, and the
   core tools that no pack holds (the old list hid them) when it had a list or none. An automation that listed packs only kept every
   tool of them and has no refusal, but the pack on by default (`web`) was not on for it: `web_search` and `web_fetch` are refused
   and `web` is listed so that the lines count (a line counts for a tool of a pack only while the mode lists that pack). A line
   names a tool, or a glob `prefix_*` when every tool it matches is refused or not seen. A line of the mode it had is copied first;
   a refusal replaces a line of the same tool, and so do the lines that name that very tool with a class or a target (they would
   outweigh it). LIMIT: a line without a tool (a class, a target) of that mode still outweighs a refusal of a tool it covers.
4. **Its mode.** The mode it had, when nothing is added to it; else a new mode: automations whose packs and lines are the same
   **share one**. Its name is the automation's (the first one's, in the order of their ids), cut to 30 characters, with
   the characters a name cannot hold turned into spaces and a number added (`Name 2`) when a mode of that name exists (any case) or
   is made here; a mode shared by several automations that had no list and no mode takes a generic name instead: `Notify only` (no
   kind of event in the trigger) or `Mail hook`, `GitHub hook`… (the sources of its kinds). One line is written in the audit log
   for each mode made.
5. The columns `automations.tools` and `automations.packs` are dropped.
"""

from __future__ import annotations

import fnmatch
import json
import re
import sqlite3
from collections import defaultdict

from clara.timeutil import now_iso

MAX_NAME = 30

# The tools that no pack holds (version 43, with the vault on). The vault tools and `open_second_brain` are there: a run could open it.
CORE = (
    "add_task ask_questions cancel_reminder delegate delete_task discord_forget discord_say drive_create drive_delete drive_list "
    "drive_read drive_restore drive_search drive_update folder_find folder_grep folder_list folder_read forget list_project_files "
    "list_reminders list_tasks load_pack notify open_second_brain present read_conversation_file read_project_file recall_facts "
    "remember remind search_history search_project skill_run stop unload_pack update_task vault_daily vault_daily_block vault_edit "
    "vault_list vault_move vault_read vault_search vault_write ws_delete ws_edit ws_list ws_log ws_move ws_read ws_run ws_search "
    "ws_write"
).split()

# (id, where, on by default, tools), in the registry's order (clara/packs/registry.py at version 43)
PACKS = (
    ("web", "both", True, ["web_fetch", "web_search"]),
    ("second_brain", "both", False, []),
    (
        "mail",
        "both",
        False,
        [
            "mail_attachment_read",
            "mail_attachment_save",
            "mail_draft",
            "mail_label",
            "mail_label_create",
            "mail_label_delete",
            "mail_labels",
            "mail_mark_read",
            "mail_read",
            "mail_restore",
            "mail_search",
            "mail_send",
            "mail_trash",
        ],
    ),
    ("github", "both", False, ["github_branch", "github_issue", "github_pr", "github_read", "github_write"]),
    (
        "school",
        "both",
        False,
        ["moodle_courses", "moodle_file_save", "moodle_files", "school_calendar", "school_grades"],
    ),
    ("qcm", "chat", False, ["qcm"]),
    ("day_conversations", "both", False, ["day_conversations", "read_conversation"]),
    ("day_activity", "both", False, ["day_activity"]),
    ("files_created", "both", False, ["files_created", "read_created_file"]),
    ("daily_notes", "both", False, ["daily_notes"]),
    (
        "automations",
        "chat",
        False,
        ["automation_create", "automation_delete", "automation_list", "automation_update", "feed_follow"],
    ),
    ("deferred_calls", "both", False, ["deferred_book", "deferred_cancel", "deferred_list"]),
    ("plan", "both", False, ["plan_set", "plan_update"]),
    ("ask_person", "automation", False, ["ask_person", "finish_run"]),
    ("discord_thread", "automation", False, ["discord_thread"]),
)
PACK_IDS = [pack[0] for pack in PACKS]
DEFAULT_PACKS = {pack[0] for pack in PACKS if pack[2]}
WHERE = {pack[0]: pack[1] for pack in PACKS}
PACK_OF = {tool: pack[0] for pack in PACKS for tool in pack[3]}
ALL_TOOLS = [*CORE, *PACK_OF]

# What a run read when the automation listed nothing, by kind of event (clara/automations/events.py at version 43).
MAIL = ["mail_search", "mail_read", "mail_attachment_read"]
READ_TOOLS = {
    "mail.received": MAIL,
    "github.pull_request": ["github_read"],
    "github.push": ["github_read"],
    "moodle.quiz_opens": ["school_calendar", "moodle_courses"],
    "moodle.quiz_closes": ["school_calendar", "moodle_courses"],
    "moodle.activity_added": ["moodle_files", "moodle_courses"],
    "moodle.grade_posted": ["school_grades", "moodle_courses"],
    "auriga.grade_posted": ["school_grades"],
    "auriga.planning_changed": ["school_calendar"],
    "feed.item": ["web_fetch", "web_search"],
}
SOURCES = {"github": "GitHub", "mail": "Mail"}

Line = tuple[str, str, str, str, str]  # tool, class, target, verdict, tainted


def _list(raw: str | None) -> list[str]:
    try:
        found = json.loads(raw or "[]")
    except ValueError:
        return []
    return [item for item in found if isinstance(item, str)] if isinstance(found, list) else []


def _matches(tool: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(tool, pattern) for pattern in patterns)


def _own_mode(connection: sqlite3.Connection, name: str | None) -> tuple[list[str], list[Line]]:
    """The packs and the lines of a mode that exists (none: nothing)."""
    if not name:
        return [], []
    packs = [row[0] for row in connection.execute("SELECT pack FROM mode_packs WHERE mode = ? ORDER BY rowid", (name,))]
    lines = [
        (tool, klass, target, verdict, tainted)
        for tool, klass, target, verdict, tainted in connection.execute(
            "SELECT tool, klass, target, verdict, tainted FROM mode_verdicts WHERE mode = ? ORDER BY rowid", (name,)
        )
    ]
    return [pack for pack in packs if pack in PACK_IDS], lines


def _access(row: sqlite3.Row, base: tuple[list[str], list[Line]]) -> tuple[list[str], list[Line]]:
    """The packs and the lines of the mode that keeps what the automation could do (steps 1 to 3)."""
    own_packs, tools = _list(row["packs"]), _list(row["tools"])
    kinds = [kind for kind in row["kinds"].split(",") if kind]
    if tools:
        patterns: list[str] = tools
    elif own_packs:
        patterns = []  # packs only: every tool of them, no allow-list
    else:
        patterns = ["notify", *dict.fromkeys(tool for kind in kinds for tool in READ_TOOLS.get(kind, []))]
    on = {*own_packs, *base[0]}
    if patterns:  # `Packs.starting_with`: the packs on by default and the `both` packs that hold a tool of the list
        on |= {
            pack[0]
            for pack in PACKS
            if pack[2] or (pack[1] == "both" and any(_matches(tool, patterns) for tool in pack[3]))
        }
    on &= set(PACK_IDS)

    def seen(tool: str, packs: set[str]) -> bool:
        pack = PACK_OF.get(tool)
        return pack is None or (pack in packs and WHERE[pack] != "chat")

    refused = [
        tool
        for tool in ALL_TOOLS
        if seen(tool, on | DEFAULT_PACKS) and not (seen(tool, on) and (not patterns or _matches(tool, patterns)))
    ]
    packs = {*on, *(PACK_OF[tool] for tool in refused if PACK_OF.get(tool) in DEFAULT_PACKS)}
    lines = list(base[1])
    if not base[1]:  # `prefix_*` for a family that is refused whole (a mode with lines of its own is not compressed)
        todo = set(refused)
        for prefix in sorted({tool.split("_")[0] for tool in refused if "_" in tool}):
            family = [tool for tool in ALL_TOOLS if fnmatch.fnmatchcase(tool, f"{prefix}_*")]
            if len([tool for tool in family if tool in todo]) > 1 and all(
                tool in todo or not seen(tool, on | DEFAULT_PACKS) for tool in family
            ):
                lines.append((f"{prefix}_*", "", "", "refuse", "refuse"))
                todo -= set(family)
        refused = [tool for tool in refused if tool in todo]
    for tool in refused:
        lines = [
            line
            for line in lines
            if not (line[0] == tool and (line[1] or line[2])) and (line[0], line[1], line[2]) != (tool, "", "")
        ]
        lines.append((tool, "", "", "refuse", "refuse"))
    return [pack for pack in PACK_IDS if pack in packs], lines


def _clean(name: str) -> str:
    return " ".join(re.sub(r"[\x00-\x1f/\\?#%]", " ", name).split()) or "Automation"


def _unique(name: str, taken: set[str]) -> str:
    """A name of at most 30 characters that no mode has (any case; `default` is the default mode's)."""
    candidate, number = name[:MAX_NAME].rstrip(), 1
    while candidate.lower() in taken or candidate.lower() == "default":
        number += 1
        suffix = f" {number}"
        candidate = name[: MAX_NAME - len(suffix)].rstrip() + suffix
    taken.add(candidate.lower())
    return candidate


def _generic(kinds: list[str]) -> str:
    sources = list(
        dict.fromkeys(kind.split(".")[0] for kind in kinds if kind in READ_TOOLS)
    )  # a kind with no read tools adds none
    return (
        "Notify only" if not sources else " + ".join(SOURCES.get(item, item.capitalize()) for item in sources) + " hook"
    )


def migrate(connection: sqlite3.Connection) -> None:
    """The connection returns rows by name (db/connection.py)."""
    taken = {row[0].lower() for row in connection.execute("SELECT name FROM modes")}
    rows = connection.execute(
        "SELECT a.id, a.name, a.kinds, a.packs, a.tools, a.mode, p.mode AS project_mode"
        " FROM automations a LEFT JOIN projects p ON p.id = a.project_id WHERE a.action = 'run' ORDER BY a.id"
    ).fetchall()
    groups: dict[tuple, list] = defaultdict(list)  # (packs, lines) -> the automations that get this mode
    for row in rows:
        base_name = row["mode"] or row["project_mode"]
        base = _own_mode(connection, base_name)
        packs, lines = _access(row, base)
        if (packs, lines) == base and base_name:
            continue  # nothing is added to the mode it follows: it keeps it
        if packs or lines:
            groups[(tuple(packs), tuple(sorted(lines)))].append(row)
    for (packs, lines), members in groups.items():
        first = members[0]
        kinds = [kind for kind in first["kinds"].split(",") if kind]
        no_list = all(
            not (_list(row["packs"]) or _list(row["tools"]) or row["mode"] or row["project_mode"]) for row in members
        )
        name = _unique(_generic(kinds) if len(members) > 1 and no_list else _clean(first["name"]), taken)
        now = now_iso()
        connection.execute("INSERT INTO modes (name, created_at, updated_at) VALUES (?, ?, ?)", (name, now, now))
        connection.executemany("INSERT INTO mode_packs (mode, pack) VALUES (?, ?)", [(name, pack) for pack in packs])
        connection.executemany(
            "INSERT INTO mode_verdicts (mode, tool, klass, target, verdict, tainted) VALUES (?, ?, ?, ?, ?, ?)",
            [(name, *line) for line in lines],
        )
        connection.executemany("UPDATE automations SET mode = ? WHERE id = ?", [(name, row["id"]) for row in members])
        used = ", ".join(f"{row['name']} (#{row['id']})" for row in members)
        connection.execute(
            "INSERT INTO audit_log (at, turn_id, tool, target, level, situation, args_digest, effect, outcome, detail)"
            " VALUES (?, '', 'mode', 'mode', 'write', 'interactive', '', 'allow', 'mode', ?)",
            (
                now,
                f"migration 43 made the mode {name} for {used}: they have no tools or packs of their own any more"[
                    :500
                ],
            ),
        )
    connection.execute("ALTER TABLE automations DROP COLUMN tools")
    connection.execute("ALTER TABLE automations DROP COLUMN packs")
