"""A request's card in Discord's #approval, and whether it shows the request whole.

One rule for both sides: the bot posts this text, and the server refuses an « allow » from a Discord token for a request
whose card could not show it whole (DECISIONS: the approval request shows the whole call, 2026-12-01). It lives in the
server's gate, with no discord.py: the bot imports it from the server (as it imports clara.timeutil), never the other way.
"""

from __future__ import annotations

LIMIT = 2000  # Discord's limit for one message, counted in UTF-16 code units as Discord counts it
TOO_LONG_HERE = (
    "⚠️ Too long to show whole here, so it cannot be allowed from Discord: read it and answer on the web site."
)
WEB_ONLY = "\nThis one is answered on the web site or with clara-admin."


def units(text: str) -> int:
    """The length Discord counts: UTF-16 code units (an emoji outside the basic plane counts two)."""
    return len(text.encode("utf-16-le")) // 2


def _cut(text: str, room: int) -> str:
    """The start of `text` within `room` units, never half a surrogate pair."""
    return text.encode("utf-16-le")[: max(room, 0) * 2].decode("utf-16-le", "ignore")


def card(approval: dict) -> tuple[str, bool]:
    """(the card's text, True when it shows the whole summary). A card that cannot gives the reason first, the start of
    the summary and a pointer to the web site."""
    head = f"🔐 Clara asks (#{approval['id']}, {approval['level']})"
    reason = f"\n_{approval['reason']}_" if approval.get("reason") else ""
    tail = WEB_ONLY if approval["level"] == "destructive" else ""
    text = f"{head}: {approval['summary']}{reason}{tail}"
    if units(text) <= LIMIT:
        return text, True
    tail = f"\n{TOO_LONG_HERE}"
    room = LIMIT - units(f"{head}{reason}\n…{tail}")
    return _cut(f"{head}{reason}\n{_cut(approval['summary'], room)}…{tail}", LIMIT), False
