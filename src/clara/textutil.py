"""Small text rules that several parts of Clara share. No I/O, no dependency on the rest of the package."""

from __future__ import annotations

import json
import re

# Invisible to a reader, fully visible to a model: zero-width characters, direction marks and overrides, the Arabic letter
# mark, the fillers that draw as blanks (Hangul, Khmer inherent vowels), the Mongolian variation selectors, the soft hyphen,
# the invisible operators and deprecated format characters, the variation selectors (a channel to hide bytes in; FE0F stays,
# emoji need it), the byte order mark and the Unicode "tag" block, which can spell ASCII text that no screen shows. The
# variation selectors of plane 14 go too: they only pick a glyph (an ideographic variant), the base character stays.
# ZWNJ, ZWJ and CGJ are kept: scripts and emoji sequences need them.
INVISIBLE = re.compile(
    r"[\u00ad\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b\u200e\u200f\u202a-\u202e\u2060-\u206f\u3164"
    r"\ufe00-\ufe0e\ufeff\uffa0\ufff0-\ufff8\U000e0000-\U000e0fff]"
)


def cut(text: str, limit: int, *, trim: bool = False) -> str:
    """`text` in at most `limit` characters, the last one "…" when something is left out. `trim` also drops the spaces
    just before the "…"."""
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    return (head.rstrip() if trim else head) + "…"


def relative_parts(path: str, *, strip: bool = False) -> list[str] | None:
    """The names of a path, `\\` read as `/`, without the empty and `.` ones; None if one of them is `..`. A leading `/`
    is dropped, so a caller that refuses absolute paths checks that first. `strip` strips each name before it is judged."""
    names = path.replace("\\", "/").split("/")
    if strip:
        names = [name.strip() for name in names]
    names = [name for name in names if name not in ("", ".")]
    return None if ".." in names else names


def json_object(text: str) -> dict:
    """The first JSON object in a model's answer (it may have put words or a code fence around it)."""
    decoder = json.JSONDecoder()
    for found in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text[found.start() :])
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("no JSON object")
