"""What the gate decides about: an *action*, which every tool call is described as before it runs.

An action has a tool, a level (read, write, destructive), an action class (which modes give a verdict to), its
targets, and a one-line summary you read in an approval request.

Targets name what is touched, with a prefix:

    ws:<path>          a workspace path            (a line of a mode may leave the prefix out: `scratch/**`)
    github:<owner/repo>                            drive:<file id>          vault:<note path>
    mail:gmail             a mailbox (read, draft)   mail:to:<address>   one recipient of a message to send
    school:moodle          Moodle or Auriga (read)   school:auriga
    domain:<host>      a web address's host        net                      a script that asks for the network
    folder:<path>      a path in the folder you opened on your computer (a web chat; the empty path is its top)
    skill:<name>       a skill Clara runs, or whose files a script run mounts (a line of a mode may name one skill)
    memory, reminders, tasks, notify, forms        Clara's own records
    history            the conversations, tasks and files of a day, read back (the packs' tools)
    discord            a thread of your Discord server
    deferred           the calls Clara booked to run later
    subagents          the sub agents Clara hands a task to (the `delegate` tool)
    packs              the tool packs of a chat (`load_pack`, `unload_pack`)

What happens to an action is the verdict of its conversation's mode (gate/modes.py): each tool is approved, asked or
refused according to it. CLASSES lists the classes; their thresholds are what the default level 3 did, and the built-in
default mode (gate/modes.py) is made from them.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field

LEVELS = ("read", "write", "destructive")
EFFECTS = ("allow", "ask", "refuse")
STRICTNESS = {"allow": 0, "ask": 1, "refuse": 2}
MODES = ("interactive", "unattended")

# The five built-in levels of the ladder the modes replaced (2026-11-13): « no tool » to « everything ». A class is tied to them by
# key; the built-in default mode and `clara mode import-legacy` read the thresholds of CLASSES at these levels
LEVEL_KEYS = ("none", "trusted_read", "any_read", "files_vault", "mail", "all")

# class -> (the level key a tool of the class started to ask at, the level key it started to run at, what it is). Below the first it was
# refused. Only the built-in default mode and the legacy import read the first two; a mode gives verdicts to classes directly.
CLASSES: dict[str, tuple[str, str, str]] = {
    "read": ("trusted_read", "trusted_read", "Read the workspace, projects, the vault, memory, files sent"),
    "memory": ("any_read", "files_vault", "Clara's own records: facts, reminders, tasks, notifications, forms"),
    "ws_write": ("any_read", "files_vault", "Create or edit workspace files (git history)"),
    "ws_destroy": ("any_read", "files_vault", "Delete or overwrite workspace files"),
    "run": ("any_read", "files_vault", "Run a script, no network"),
    "run_network": ("mail", "all", "Run a script with network"),
    "github_read": ("any_read", "any_read", "GitHub read"),
    "github_write": ("mail", "all", "GitHub issue, branch, pull request, commit"),
    "drive_read": ("any_read", "any_read", "Drive read: any file of your Drive"),
    "drive_write": ("files_vault", "mail", "Drive create or modify: create a file, replace a file's content"),
    "drive_trash": ("mail", "all", "Drive trash: move a file to Drive's trash (never emptied)"),
    "drive_restore": ("any_read", "files_vault", "Drive restore: take a file out of Drive's trash"),
    "mail_read": ("any_read", "any_read", "Mail read: search, read a message or an attachment (Gmail)"),
    "mail_draft": ("files_vault", "mail", "Mail draft: save a draft in your mailbox (nothing is sent)"),
    "mail_send": ("mail", "all", "Mail send: an email leaves your mailbox"),
    "mail_label": (
        "files_vault",
        "mail",
        "Mail label: add or remove your labels on a message, or make one (nothing is archived)",
    ),
    "mail_trash": ("files_vault", "mail", "Mail trash: move a message to the Trash (never emptied)"),
    "mail_restore": (
        "any_read",
        "files_vault",
        "Mail restore: take a message out of the Trash and put it back in the inbox",
    ),
    "mail_mark": ("files_vault", "mail", "Mail mark: take the unread mark off a message (nothing else changes)"),
    "mail_label_delete": ("mail", "all", "Mail label delete: delete one of your labels (its messages stay)"),
    "school_read": (
        "any_read",
        "any_read",
        "Moodle and Auriga read: your courses, calendar, grades and the files of a course",
    ),
    "school_save": (
        "any_read",
        "files_vault",
        "Moodle save: a course document written to the workspace (with a text copy)",
    ),
    "vault_write": ("any_read", "files_vault", "Create or edit vault notes (git history)"),
    "vault_destroy": ("any_read", "files_vault", "Delete or move vault notes"),
    "web_search": ("any_read", "any_read", "Web search"),
    "fetch_trusted": ("trusted_read", "trusted_read", "Fetch a URL you wrote or a search returned"),
    "fetch_other": ("any_read", "any_read", "Fetch any other URL"),
    "discord": ("mail", "all", "Open, write in or remove a Discord thread"),
    "automation": ("mail", "all", "Create, change or delete an automation"),
    "deferred": (
        "any_read",
        "all",
        "Book a tool call to run later: the request shows the whole call and its date, and the call is run then, not asked again",
    ),
    "feed_follow": (
        "any_read",
        "all",
        "Follow a feed (RSS or Atom): the request shows the feed that was found and its latest titles, so a page cannot make "
        "Clara follow one you did not see",
    ),
    "discord_forget": (
        "mail",
        "all",
        "Delete a conversation, a project or an automation because its Discord thread or forum was deleted",
    ),
    "folder_read": (
        "any_read",
        "any_read",
        "Read a folder on your computer (a web chat): list, find, search, or read a file that is not hidden or ignored",
    ),
    "folder_sensitive": (
        "any_read",
        "all",
        "Read a hidden or ignored file of a folder on your computer, or search them: a card can allow it for the chat",
    ),
    "skill_run": (
        "trusted_read",
        "trusted_read",
        "Run a skill: its instructions (your own words) join the conversation as a message; the request shows the skill "
        "and every argument Clara chose",
    ),
    "skill_pack": (
        "any_read",
        "all",
        "Run a skill that needs a tool pack that is off here: the request shows the skill, the pack and every argument, "
        "and allowing it switches the pack on for the conversation",
    ),
    # approve, and approve when tainted (not in RAISED_WHEN_TAINTED): safe only because loading grants no right, each call of the
    # pack's tools is still decided by the mode (2026-12-01). If loading ever grants anything, it must ask when tainted.
    "pack_load": (
        "trusted_read",
        "trusted_read",
        "Load or remove a tool pack in a chat: only a pack the mode lists, and its tools still follow the mode's verdicts",
    ),
    "subagent_stop": (
        "any_read",
        "all",
        "Stop a sub agent that is working: the request names it, its task ends marked interrupted, and it is asked each "
        "time (no Approve all next)",
    ),
}
# Classes of a web chat only: a run nobody watches has no browser to answer them, so no mode opens them
CHAT_ONLY = frozenset({"folder_read", "folder_sensitive"})
# Classes an approval card may allow for the rest of its conversation ("Allow for this conversation")
FOR_A_CONVERSATION = frozenset({"folder_sensitive"})
# Classes whose card never offers "Approve all next": what the request shows (a feed, with its latest titles) is chosen by a page, so
# each one must be read; a grant would let a page have the next ones followed unseen. A skill that switches a pack on: a grant on
# `skill_run` (the same tool) must not carry over to the call that opens a pack, so each one is read. Stopping a sub agent is the
# owner's call each time (2026-11-26)
NOT_GRANTABLE = frozenset({"feed_follow", "skill_pack", "subagent_stop"})
# Classes whose requests are not published as events: their summary names a file of the person's computer, which must
# not reach Discord's #approval or another client; the web chat shows them on its turn
NOT_PUBLISHED = frozenset({"folder_sensitive"})
# Classes the tainted-turn rule raised to at least `ask` (a turn that read untrusted content): the built-in default mode gives
# them an `(if tainted)` verdict of at least `ask`
RAISED_WHEN_TAINTED = frozenset(
    {
        "github_write",
        "drive_write",
        "drive_trash",
        "mail_send",
        "mail_label_delete",
        "vault_write",
        "vault_destroy",
        "run_network",
        "automation",
        "deferred",
        "feed_follow",
        # Clara chose the arguments after reading outside content; the instructions are yours, but what they are told to work on is not
        "skill_run",
        "skill_pack",
        # an address neither the person wrote nor a search returned: its host and path can carry text out (2026-10-31)
        "fetch_other",
    }
)
# Classes whose content leaves the machine: content that looks like a secret, or repeats private text the conversation read
# (egress.py), raises them to `ask`
OUTSIDE = frozenset(
    {
        "github_write",
        "drive_write",
        "mail_draft",
        "mail_send",
        "vault_write",
        "run_network",
        "fetch_other",
        "fetch_trusted",
        "web_search",
    }
)
# Classes whose call sends something off the machine (a query, an address, content): refused in a local-only turn.
# The vault's are there because its changes are pushed to its remote (not when CLARA_VAULT_PUSH is off).
LEAVES_MACHINE = OUTSIDE | frozenset(
    {
        "web_search",
        "github_read",
        "drive_read",
        "drive_trash",
        "drive_restore",
        "mail_read",
        "mail_label",
        "mail_trash",
        "mail_restore",
        "mail_mark",
        "mail_label_delete",
        "school_read",
        "school_save",
        "vault_destroy",
        "discord",
        "feed_follow",  # it asks the feed's site, and a page's, for what it has
    }
)

PREFIXES = ("ws:", "github:", "drive:", "mail:", "school:", "vault:", "domain:", "folder:", "skill:")
SPECIAL_TARGETS = (
    "net",
    "search",
    "memory",
    "reminders",
    "tasks",
    "notify",
    "forms",
    "history",
    "discord",
    "automations",
    "deferred",
    "subagents",
    "packs",
)
_GLOB_CHARS = re.compile(r"[*?\[]")


@dataclass(frozen=True)
class Action:
    tool: str
    level: str
    klass: str
    targets: tuple[str, ...]
    summary: str
    # the content seems to carry secrets (secretscan.py), or repeats private text the conversation read (egress.py)
    secret_kinds: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.level not in LEVELS:
            raise ValueError(f"unknown level {self.level}")
        if self.klass not in CLASSES:
            raise ValueError(f"unknown action class {self.klass}")

    @property
    def target(self) -> str:
        return " ".join(self.targets)


@dataclass(frozen=True)
class Situation:
    mode: str  # interactive (a chat) or unattended (a schedule, a reminder, a follow-up)
    tainted: bool = False  # the turn read untrusted content (a web page, a fetched file, an issue…)
    local_only: bool = False  # a local-only conversation: nothing may leave the person's machines
    # The name of the conversation's mode (gate/modes.py). Toolbox.call fills it from the conversation at every call; a Situation
    # built by hand (the mode tester without one, a record in the audit log) leaves None: the default mode decides.
    mode_name: str | None = None
    # The conversation is a sub agent's (agent/subagents.py). It changes no decision (its mode decides, as in any conversation): it
    # names the request's card (Approvals.create) and the audit log
    sub_agent: bool = False

    def describe(self) -> str:
        return (
            f"{self.mode}{', tainted' if self.tainted else ''}{', local only' if self.local_only else ''}"
            f"{', sub agent' if self.sub_agent else ''}"
        )


def normal_target(pattern: str) -> str:
    """A rule's target as matched: a workspace path may be written without `ws:`."""
    pattern = pattern.strip()
    if not pattern or pattern in SPECIAL_TARGETS:
        return pattern
    if pattern.startswith(PREFIXES):
        return pattern
    return "ws:" + pattern.lstrip("/")


def glob_regex(pattern: str) -> re.Pattern[str]:
    """A glob as a regex: `**` crosses folders, `*` and `?` stay within one path segment."""
    out = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if pattern.startswith("**", index):
            out.append(".*")
            index += 2
            if index < len(pattern) and pattern[index] == "/":
                out[-1] = "(?:.*/)?"
                index += 1
            continue
        if char == "*":
            out.append("[^/]*")
        elif char == "?":
            out.append("[^/]")
        elif char == "[":
            end = pattern.find("]", index)
            if end == -1:
                out.append(re.escape(char))
            else:
                out.append(fnmatch.translate(pattern[index : end + 1])[4:-3])
                index = end
        else:
            out.append(re.escape(char))
        index += 1
    return re.compile("^" + "".join(out) + "$")


def literal_length(pattern: str) -> int:
    """How many literal characters a pattern has (wildcards left out): the more, the more specific. `scratch/*.txt`
    (12) is more specific than `scratch/**` (8)."""
    without_brackets = re.sub(r"\[[^\]]*\]", "", pattern)
    return len(_GLOB_CHARS.sub("", without_brackets))


@dataclass(frozen=True)
class Decision:
    effect: str
    reason: str
    floor: bool = False
    raised: tuple[str, ...] = field(default=())  # why it was raised to ask (secret-looking content)
    by_mode: bool = False  # the mode of the conversation refused it: nothing opens it but another mode
