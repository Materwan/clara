"""What the bot writes, shaped for Discord: pure helpers shared by its modules."""

from __future__ import annotations

from discord import app_commands

from clara.gate.discord_card import LIMIT
from clara.timeutil import ZoneError, human, parse_iso, zone

CHOICES_MAX, CHOICE_NAME_MAX = 25, 100  # Discord's limits on the choices of an autocomplete


def due_text(task: dict, fallback_zone: str) -> str:
    """A task's deadline on the clock of its own time zone. The server sends it in UTC: cut as it came, it would read
    as local time, hours off."""
    try:
        tz = zone(task.get("timezone") or fallback_zone)
    except ZoneError:
        tz = zone(fallback_zone)
    return human(parse_iso(task["due_at"]), tz)


def skill_choices(skills: list[dict], typed: str) -> list[app_commands.Choice[str]]:
    """What `/skill` suggests: the names that start with what was typed, then those that have it in their name or their
    description; `name — description` cut to what Discord shows (the description may hold line breaks)."""
    typed = typed.strip().lstrip("/").lower()
    first = [item for item in skills if item["name"].startswith(typed)]
    then = [item for item in skills if item not in first and typed in f"{item['name']} {item['description']}".lower()]
    return [
        app_commands.Choice(
            name=" ".join(f"{item['name']} — {item['description']}".split())[:CHOICE_NAME_MAX], value=item["name"]
        )
        for item in (first + then)[:CHOICES_MAX]
    ]


def split_message(text: str, limit: int = LIMIT) -> list[str]:
    """Discord's 2,000 characters: cut at paragraph, then line, then word boundaries."""
    text = text.strip() or "(empty)"
    parts: list[str] = []
    while len(text) > limit:
        cut = max(text.rfind("\n\n", 0, limit), text.rfind("\n", 0, limit), text.rfind(" ", 0, limit))
        cut = cut if cut > limit // 2 else limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts
