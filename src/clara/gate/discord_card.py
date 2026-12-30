"""A request's card in Discord's #approval, and whether it shows the request whole.

One rule for both sides: the bot posts this text, and the server refuses an « allow » from a Discord token for a request
whose card could not show it whole (DECISIONS: the approval request shows the whole call, 2026-12-01). It lives in the
server's gate, with no discord.py: the bot imports it from the server (as it imports clara.timeutil), never the other way.
"""

from __future__ import annotations

import json
import re

LIMIT = 2000  # Discord's limit for one message, counted in UTF-16 code units as Discord counts it
TOO_LONG_HERE = (
    "⚠️ Too long to show whole here, so it cannot be allowed from Discord: read it and answer on the web site."
)


def units(text: str) -> int:
    """The length Discord counts: UTF-16 code units (an emoji outside the basic plane counts two)."""
    return len(text.encode("utf-16-le")) // 2


def _cut(text: str, room: int) -> str:
    """The start of `text` within `room` units, never half a surrogate pair."""
    return text.encode("utf-16-le")[: max(room, 0) * 2].decode("utf-16-le", "ignore")


def _escape(text: str) -> str:
    """Someone's words as plain text: no markdown, no masked link, no mention."""
    text = re.sub(r"([\\`*_~|>#<\[\]-])", r"\\\1", text)
    return text.replace("@", "@\u200b")


def _block(text: str) -> str:
    """A code block that its content cannot close."""
    safe = re.sub("``(?=`)", "``\u200b", text)
    return f"```\n{safe}\n```"


def _ask_card(approval: dict) -> tuple[str, bool]:
    """A question with an action, in the web card's order. Clara's words are quoted line by line, and the call sits in
    code blocks, so neither can pass for another part of the card."""
    head = f"🔐 Clara asks (#{approval['id']})"
    quoted = "\n".join(f"> {_escape(line)}" for line in (approval.get("message") or "").splitlines())
    wrote = f"Clara wrote:\n{quoted}" if quoted else ""
    run = f"What will run: `{approval['tool']}`"
    call = f"{_block(approval['summary'])}\n{_block(json.dumps(approval['arguments'], ensure_ascii=False, indent=2))}"
    why = f"Why it asks: {_escape(approval['reason'])}" if approval.get("reason") else ""
    mark = "⚠️ read outside content" if "tainted" in approval.get("situation", "") else ""

    def joined(*parts: str) -> str:
        return "\n".join(part for part in parts if part)

    text = joined(head, wrote, run, call, why, mark)
    if units(text) <= LIMIT:
        return text, True
    # not whole: Clara's words, which authorise nothing, are left out to make room for the call
    room = LIMIT - units(joined(head, run, _block("…"), why, mark, TOO_LONG_HERE))
    start = _block(approval["summary"])[4:-4]  # already made safe: cutting it cannot close the block
    return joined(head, run, f"```\n{_cut(start, room)}…\n```", why, mark, TOO_LONG_HERE), False


def card(approval: dict) -> tuple[str, bool]:
    """(the card's text, True when it shows the whole summary). A card that cannot gives the reason first, the start of
    the summary and a pointer to the web site."""
    if approval.get("ask"):
        return _ask_card(approval)
    head = f"🔐 Clara asks (#{approval['id']}, {approval['level']})"
    reason = f"\n_{approval['reason']}_" if approval.get("reason") else ""
    text = f"{head}: {approval['summary']}{reason}"
    if units(text) <= LIMIT:
        return text, True
    tail = f"\n{TOO_LONG_HERE}"
    room = LIMIT - units(f"{head}{reason}\n…{tail}")
    return _cut(f"{head}{reason}\n{_cut(approval['summary'], room)}…{tail}", LIMIT), False
