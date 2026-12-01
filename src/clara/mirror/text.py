"""What a message looks like in Discord: the text of a question, the answer with the line of tools Clara used, and the
digest that tells whether what was written still matches. The tool line reads as the web site's does (`web/src/lib/tools.ts`):
"Searched the web ×24, read a page ×6 · 31 actions". The results of tools are never shown.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from ..knowledge.attachments import DOCUMENT_BLOCK, documents_in

# tool → what she did, as the web site words it (its NOTES table, without the icons and the arguments)
LABELS: dict[str, str] = {
    "remember": "Remembered",
    "forget": "Forgot a fact",
    "recall_facts": "Looked in memory",
    "search_history": "Searched earlier conversations",
    "remind": "Set a reminder",
    "list_reminders": "Checked your reminders",
    "cancel_reminder": "Cancelled a reminder",
    "notify": "Notified you",
    "add_task": "Added a task",
    "list_tasks": "Read your tasks",
    "update_task": "Updated a task",
    "delete_task": "Deleted a task",
    "qcm": "Made a quiz",
    "ask_questions": "Asked you a question",
    "ask_person": "Asked you a question",
    "read_conversation_file": "Read the file",
    "folder_list": "Listed a folder on your computer",
    "folder_find": "Looked for files by name",
    "folder_grep": "Searched your files",
    "folder_read": "Read a file on your computer",
    "list_project_files": "Listed the project's files",
    "read_project_file": "Read",
    "search_project": "Searched the project",
    "ws_list": "Listed the workspace",
    "ws_read": "Read",
    "ws_search": "Searched the workspace",
    "ws_log": "Read the history",
    "ws_write": "Wrote",
    "ws_edit": "Edited",
    "ws_move": "Moved",
    "ws_delete": "Deleted",
    "present": "Presented",
    "ws_run": "Ran",
    "web_search": "Searched the web",
    "web_fetch": "Read a page",
    "github_read": "Looked at",
    "github_write": "Changed a file in",
    "github_branch": "Worked on a branch",
    "github_pr": "Worked on a pull request",
    "github_issue": "Worked on an issue",
    "drive_list": "Listed Drive files",
    "drive_read": "Read a Drive file",
    "drive_search": "Searched Drive",
    "drive_create": "Created on Drive",
    "drive_update": "Replaced a Drive file",
    "drive_delete": "Moved a Drive file to the trash",
    "drive_restore": "Restored a Drive file from the trash",
    "open_second_brain": "Opened the vault",
    "load_pack": "Loaded a tool pack",
    "unload_pack": "Removed a tool pack",
    "vault_search": "Searched the vault",
    "vault_read": "Read the note",
    "vault_list": "Listed the notes",
    "vault_write": "Wrote the note",
    "vault_edit": "Edited the note",
    "vault_daily": "Opened the daily note",
    "vault_move": "Moved the note",
    "vault_daily_block": "Wrote in the daily note",
    "daily_notes": "Read the daily notes",
    "day_conversations": "Read the day's conversations",
    "read_conversation": "Read a conversation",
    "day_activity": "Read the day's activity",
    "files_created": "Listed the day's files",
    "read_created_file": "Read a file of the day",
    "automation_list": "Looked at your automations",
    "automation_create": "Made an automation",
    "automation_update": "Changed an automation",
    "automation_delete": "Deleted an automation",
    "feed_follow": "Followed a feed",
    "skill_run": "Ran a skill",
    "plan_set": "Set the plan",
    "plan_update": "Updated the plan",
    "delegate": "Handed a task to a sub agent",
    "stop": "Stopped a sub agent",
    "finish_run": "Ended the run",
    "discord_say": "Wrote to you on Discord",
    "discord_thread": "Worked on a Discord thread",
    "discord_forget": "Forgot a deleted Discord thread",
    "deferred_book": "Booked a call for later",
    "deferred_list": "Looked at the booked calls",
    "deferred_cancel": "Cancelled a booked call",
    "mail_search": "Searched your mail",
    "mail_read": "Read a mail",
    "mail_attachment_read": "Read a mail attachment",
    "mail_attachment_save": "Saved a mail attachment",
    "mail_draft": "Saved a mail draft",
    "mail_send": "Sent a mail",
    "mail_labels": "Looked at your mail labels",
    "mail_label_create": "Made a mail label",
    "mail_label": "Labelled a mail",
    "mail_trash": "Moved a mail to the Trash",
    "mail_restore": "Took a mail out of the Trash",
    "mail_mark_read": "Marked a mail as read",
    "mail_label_delete": "Deleted a mail label",
    "school_calendar": "Read the school calendar",
    "school_grades": "Read your grades",
    "moodle_courses": "Listed your Moodle courses",
    "moodle_files": "Listed the files of a Moodle course",
    "moodle_file_save": "Saved a Moodle document",
}
MAX_KINDS = 3


def label(name: str) -> str:
    return LABELS.get(name, name.replace("_", " "))


def tools_line(names: list[str]) -> str:
    """ "Searched the web ×2, read a page · 3 actions" (no line when no tool was used)."""
    if not names:
        return ""
    counts: dict[str, int] = {}
    for name in names:
        kind = label(name)
        counts[kind] = counts.get(kind, 0) + 1
    kinds = []
    for index, (kind, count) in enumerate(counts.items()):
        text = kind if index == 0 else kind[:1].lower() + kind[1:]
        kinds.append(f"{text} ×{count}" if count > 1 else text)
    shown = ", ".join(kinds[:MAX_KINDS] + (["…"] if len(kinds) > MAX_KINDS else []))
    return f"🔧 {shown} · {len(names)} actions"


def question_text(text: str) -> tuple[str, list[str]]:
    """What the question shows: its words, with each attached document named (its text is not repeated: it is Clara's)."""
    names = [name for name, _ in documents_in(text)]
    body = DOCUMENT_BLOCK.sub("", text).strip()
    lines = [body] if body else []
    lines += [f"📎 {name}" for name in names]
    return "\n".join(lines), names


def question_shown(shown: str, content: str) -> str:
    """What the mirror writes for a question: the text it stored for the purpose (an automation run's origin), as it is
    (not a place for documents, so nothing in it is read as one), else the question's words as `question_text` gives them.
    The one rule for `sync` and for the live turn, whose digests must be equal."""
    return shown.strip() or question_text(content)[0]


def answer_text(names: list[str], text: str, presented: Sequence[str] = ()) -> str:
    """The answer with its tool line above it, and a line under it for each file Clara handed over (its path only: the
    file stays in the workspace)."""
    line = tools_line(names)
    files = "\n".join(f"📎 {path}" for path in presented)
    return "\n".join(part for part in (line, text.strip(), files) if part)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def clip(text: str, limit: int = 60) -> str:
    """A thread's name from a title: one line, cut where a word ends."""
    flat = re.sub(r"\s+", " ", text).strip() or "Conversation"
    if len(flat) <= limit:
        return flat
    cut = flat.rfind(" ", 0, limit)
    return flat[: cut if cut > limit // 2 else limit].rstrip() + "…"
