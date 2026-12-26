"""Things you change while Clara runs, kept in the database (`settings` table) as JSON.

These are not `.env` settings: there is one source for each value, and the console and the Admin page change it
live. Unknown keys are refused, so a typo cannot create a setting nobody reads.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .db import Database
from .events.routing import check_routes
from .timeutil import now_iso

# The most an automation's retention limits may be (memory/retention.py).
MAX_DAYS = 3650
MAX_HOURS = 8760
MAX_LAST = 10_000


@dataclass(frozen=True)
class Knob:
    default: Any
    check: Callable[[Any], Any]
    description: str


def _ref_or_empty(value: Any) -> str:
    """A model, written provider:model with both parts filled, or empty. It is checked here, the one place the Admin page, the
    API and the console share: a list or `null` used to be saved as text, and a half-written model failed every call later."""
    if isinstance(value, str):
        text = value.strip()
        provider, _, model = text.partition(":")
        if not text or (
            re.fullmatch(r"[A-Za-z0-9._-]+", provider)
            and re.fullmatch(r"[^\s\[\]{}()'\"`][^\s]*", model.strip())
            and model == model.strip()
        ):
            return text
    raise ValueError("a text written provider:model with both parts filled, for example opencode-go:glm-5, or empty")


def _refs(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("a list of provider:model names")
    return [_ref_or_empty(item) for item in value if item.strip()]


def _names(value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError("a list of names")
    return sorted({item.strip() for item in value if item.strip()})


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("true or false")
    return value


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("a text")
    return value


def _whole(low: int, high: int, example: int | None = None) -> Callable[[Any], int]:
    def check(value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise ValueError(f"a whole number from {low} to {high}" + (f", for example {example}" if example else ""))
        return value

    return check


def _model_name(value: Any) -> str:
    if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,40}", value):
        return value
    raise ValueError("a model name such as small (letters, digits, dots, dashes and underscores)")


def parse_windows(text: str) -> dict[str, int]:
    """`model=tokens` pairs separated by commas (`deepseek-v4-pro=1000000`) as {model: tokens}. A pair that is not a model
    name and a positive whole number, or a model named twice, is refused by naming it."""
    found: dict[str, int] = {}
    for pair in filter(None, (part.strip() for part in text.split(","))):
        name, _, tokens = (part.strip() for part in pair.partition("="))
        if not re.fullmatch(r"[^\s=,]+", name) or not re.fullmatch(r"[0-9]{1,12}", tokens) or not int(tokens):
            raise ValueError(
                f"{pair!r} is not a model name, an equals sign and a positive whole number of tokens, "
                "such as deepseek-v4-pro=1000000"
            )
        if name in found:
            raise ValueError(f"{name!r} is named twice")
        found[name] = int(tokens)
    return found


def _windows(value: Any) -> str:
    text = _text(value).strip()
    parse_windows(text)
    return text


def _language(value: Any) -> str:
    if isinstance(value, str) and re.fullmatch(r"([a-z]{2,3})?", value):
        return value
    raise ValueError("a language code of two or three lowercase letters such as fr or en, or empty to detect it")


KNOBS: dict[str, Knob] = {
    "default_model": Knob("", _ref_or_empty, "The model that answers when a conversation has none of its own."),
    "upkeep_model": Knob("", _ref_or_empty, "The model for titles and summaries ('': the default model)."),
    "fallbacks": Knob([], _refs, "Models asked in turn when the one answering is busy or unreachable."),
    "providers_enabled": Knob(None, _names, "Providers that may be used (local Ollama hosts are enabled at first)."),
    "reader": Knob(
        True,
        _bool,
        "Read web pages, search results, mail and untrusted files with a quarantined model (no tools, no memory): "
        "the conversation gets only its typed report, never the raw text.",
    ),
    "reader_model": Knob(
        "",
        _ref_or_empty,
        "The model of the quarantined reader, written provider:model, for example opencode-go:glm-5 "
        "('': the model of titles and summaries). A wrong one makes every read fail.",
    ),
    "reader_max_chars": Knob(
        40_000,
        _whole(1_000, 400_000, 40_000),
        "Characters of a page, mail or file the quarantined reader reads, from 1,000 to 400,000, 40,000 unless you "
        "change it (the rest is cut and the report says so).",
    ),
    "approve_all_minutes": Knob(
        30, _whole(1, 1440), "Minutes an Approve all next button stays on after it is pressed (at most 1,440)."
    ),
    "folder_budget": Knob(
        1_000_000,
        _whole(0, 100_000_000),
        "Bytes of file content Clara may read from a folder opened in a web chat, per grant (1 MB; the folder's size "
        "has no limit).",
    ),
    "folder_budget_max": Knob(
        16_000_000,
        _whole(1, 100_000_000),
        "The most a folder grant's budget may be raised to, in bytes (16 MB).",
    ),
    "automation_keep_days": Knob(
        0,
        _whole(0, MAX_DAYS),
        "Days after its last message a conversation made by a run of an automation with a conversation for each run is deleted, added to "
        "automation_keep_hours (0 and 0: no age limit; an automation may set its own).",
    ),
    "automation_keep_hours": Knob(
        0,
        _whole(0, MAX_HOURS),
        "Hours added to automation_keep_days: the age after which such a conversation is deleted.",
    ),
    "automation_keep_last": Knob(
        0,
        _whole(0, MAX_LAST),
        "How many conversations of each automation's runs are kept, the latest ones; the others are deleted "
        "(0: no count limit; an automation may set its own).",
    ),
    "goal_turns": Knob(
        10,
        _whole(1, 100),
        "Turns a /goal may take before it pauses, from 1 to 100 (a turn is one turn of the conversation, which may use many tool "
        "rounds, and costs two model calls: the judge's too; it is not a spending cap). A goal may set its own with --turns.",
    ),
    "goal_minutes": Knob(
        15,
        _whole(1, 240),
        "Minutes of model time (the turns' and the judge's, not a wait for an approval) a /goal may use before it pauses, from 1 to "
        "240. A goal may set its own with --minutes.",
    ),
    "sub_agents_max": Knob(
        5,
        _whole(1, 20, 5),
        "Sub agents of one conversation that may work at the same time, from 1 to 20 (5 unless you change it). How deep sub agents "
        "may go inside sub agents is fixed in the code at 3 levels: no setting changes it.",
    ),
    "opencode_go_windows": Knob(
        "",
        _windows,
        "The context window of OpenCode Go models, as model=tokens pairs separated by commas, for example "
        "deepseek-v4-pro=1000000. It beats models.dev and the default of 131,072 tokens; empty: no override.",
    ),
    "debug_until": Knob("", _text, "Full prompts and answers go to the debug log until this instant ('': off)."),
    "sandbox_image": Knob("", _text, "The sandbox image pinned by the last release ('': CLARA_SANDBOX_IMAGE)."),
    "hidden_tools": Knob(
        {},
        lambda value: {str(k): _names(v) for k, v in dict(value).items()},
        "Tools not offered to some clients: {client: [tool, ...]}.",
    ),
    "discord_routes": Knob(
        {},
        check_routes,
        "Where Discord posts each kind of message: {category: notification|general|alerts|off}; "
        "a category not named keeps its default.",
    ),
    "dictation_model": Knob(
        "small",
        _model_name,
        "The speech model of dictation, a faster-whisper name such as tiny, base, small or medium. A model other than the one "
        "fetched must be fetched with /dictation fetch-model first.",
    ),
    "dictation_language": Knob(
        "fr",
        _language,
        "The language spoken in a dictation, two or three letters such as fr or en ('': detect it; a request may say its own).",
    ),
    "dictation_max_seconds": Knob(
        300,
        _whole(5, 3600, 300),
        "The longest dictation, in seconds of audio, as decoded (5 to 3,600; 300 is five minutes).",
    ),
    "dictation_max_bytes": Knob(
        30_000_000,
        _whole(100_000, 100_000_000, 30_000_000),
        "The biggest audio a dictation may send, in bytes (30 MB; counted as it arrives, at most 100 MB).",
    ),
    "dictation_timeout": Knob(
        300,
        _whole(10, 3600, 300),
        "Seconds a transcription may take before it is stopped (the model loads in each one).",
    ),
    "dictation_memory_mb": Knob(
        4096,
        _whole(2048, 65536, 4096),
        "The address space, in MB, the transcribing process may use (the model needs about 1 GB of memory; the limit counts "
        "mapped libraries too).",
    ),
    "mail_notify": Knob(False, _bool, "Notify you of new mail in the inbox of a connected Gmail mailbox."),
    "mail_notify_senders": Knob(
        [], _names, "Only for senders whose name or address contains one of these words ([]: all)."
    ),
}


class RuntimeSettings:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str) -> Any:
        knob = KNOBS[key]
        row = self.db.one("SELECT value FROM settings WHERE key = ?", (key,))
        if row is None:
            return knob.default
        try:
            return json.loads(row["value"])
        except ValueError:
            return knob.default

    def set(self, key: str, value: Any) -> Any:
        knob = KNOBS.get(key)
        if knob is None:
            raise KeyError(f"Unknown setting {key!r}: {', '.join(KNOBS)}.")
        try:
            value = knob.check(value)
        except (TypeError, ValueError) as error:
            raise ValueError(f"{key}: {error}") from None
        self.db.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, json.dumps(value), now_iso()),
        )
        return value

    def reset(self, key: str) -> None:
        if key not in KNOBS:
            raise KeyError(key)
        self.db.execute("DELETE FROM settings WHERE key = ?", (key,))

    def describe(self) -> list[dict]:
        return [{"key": key, "value": self.get(key), "description": knob.description} for key, knob in KNOBS.items()]
