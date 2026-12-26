"""What a message looks like in Discord: the text of a question, the answer with the line of tools Clara used, and the
digest that tells whether what was written still matches. The tool line reads as the web site's does (`web/src/lib/tools.ts`):
"Searched the web ×24, read a page ×6 · 31 actions". The results of tools are never shown.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping, Sequence

from ..knowledge.attachments import DOCUMENT_BLOCK, documents_in

MAX_KINDS = 3


def tools_line(names: list[str], labels: Mapping[str, str]) -> str:
    """ "Searched the web ×2, read a page · 3 actions" (no line when no tool was used)."""
    if not names:
        return ""
    counts: dict[str, int] = {}
    for name in names:
        kind = labels.get(name) or name.replace("_", " ")  # an old or unknown tool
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


def answer_text(names: list[str], text: str, labels: Mapping[str, str], presented: Sequence[str] = ()) -> str:
    """The answer with its tool line above it, and a line under it for each file Clara handed over (its path only: the
    file stays in the workspace)."""
    line = tools_line(names, labels)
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
