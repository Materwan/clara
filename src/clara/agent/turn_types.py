"""What a turn is made of, shared by `turn.py` and the modules it is split into: requests, plans, errors."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field

from ..knowledge.attachments import Attached, Image
from ..llm import Choice
from ..memory.conversations import Conversation, TurnRow
from ..tools.base import TurnState
from ..tools.folder_tools import FolderRequest

log = logging.getLogger("clara.agent.turn")  # one logger for the turn, whichever file logs

IN_TURN_RESULT_KEEP = 2_000
CUT_IN_TURN = "\n[… cut to save context: run the tool again for the rest]"
ROUND_SEPARATOR = "\n\n"
TITLE_LENGTH = 60
# (the page's ref for a message, its text) -> the events of Clara's answer
Aside = Callable[[str, str], AsyncIterator[dict]]


class ServerStopping(Exception):
    """The server is stopping: it finishes what runs and takes nothing new."""


class PromptTooLarge(Exception):
    pass


class ClientToolTimeout(Exception):
    pass


class NothingToCompact(Exception):
    pass


class NothingToTitle(Exception):
    pass


class NoSuchConversation(LookupError):
    pass


class Instructions(dict):
    """A user message of the prompt that is no question: the instructions of a skill Clara ran. Cutting an overlong prompt keeps it
    with the turn it belongs to, and never takes it for the question of the turn."""


def _asks(message: dict) -> bool:
    return message["role"] == "user" and not isinstance(message, Instructions)


def clean_title(text: str) -> str:
    line = next((line for line in text.splitlines() if line.strip()), "")
    line = re.sub(r"^\s*#*\s*", "", line)
    line = re.sub(r"^(?:\*\*)?(?:title|titre)\s*:\s*", "", line, flags=re.IGNORECASE)
    line = " ".join(line.strip().strip("*_`\"'«»“”‘’").split()).rstrip(" .:;!")
    if len(line) > TITLE_LENGTH:
        line = line[:TITLE_LENGTH].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"
    return line


URL_RE = re.compile(r"https?://[^\s<>\"'`\])}]+", re.IGNORECASE)


def normal_url(url: str) -> str:
    return url.strip().rstrip(".,;:!?)").split("#", 1)[0].rstrip("/")


def urls_in(text: str) -> set[str]:
    return {normal_url(found) for found in URL_RE.findall(text or "")}


@dataclass(frozen=True)
class ChatRequest:
    message: str
    client: str
    token_id: int | None = None  # the token that opened the turn: only it may post client tool results
    conversation: str | None = None  # None: a new conversation
    tools: tuple[dict, ...] = ()  # client tools, as function schemas
    instructions: str = ""
    prefix: str = ""  # shown to the model before the message, never in summaries
    timezone: str | None = None
    images: tuple[Image, ...] = ()
    files: tuple[Attached, ...] = ()
    project: int | None = None  # for a new conversation
    model: str | None = None  # for this turn only
    fork_of: int | None = None  # the question asked again or edited (its id)
    incognito: bool = False  # for a new conversation
    local_only: bool = False  # for a new conversation
    conversation_mode: str | None = None  # for a new conversation: its own mode (None: it follows its project)
    title: str = ""  # for a new conversation
    conversation_kind: str = "chat"
    mode: str = "interactive"
    kind: str = "chat"  # what the usage log calls it
    no_tools: bool = False
    ephemeral: bool = False  # no persona, no memory, nothing stored (Clara's planning jobs)
    store: bool = True  # False: persona and memory, but nothing stored (an announcement with no conversation left)
    quiet: bool = False  # never notify that this turn ended
    wait_for_approvals: bool = True  # a chat waits for your answer to an approval request (False: it is pushed)
    tainted: bool = False  # the turn starts as if it had read untrusted content (a run an outside event started)
    # The part of the message that the person wrote (None: all of it). Only the addresses in it are ones the person wrote, which
    # `web_fetch` reads without asking, and what is in it may be searched for. An automation run gives its own prompt: what an
    # event carries (a link, a summary, a mail's gist, a GitHub text) was written by someone else.
    trusted_text: str | None = None
    ref: str = ""  # the question's id on Discord, when it came from there (the mirror does not post it again)
    # What a client shows in place of the message: an automation run's origin, or the `/skill arguments` the person typed (the skill
    # command is expanded by api/chat.py). The model is given, and the conversation stores, the whole message: this changes what
    # is displayed, not what Clara reads.
    shown: str = ""
    mirror_thread: str = ""  # a new conversation started in a Discord forum post: its thread
    folder: FolderRequest | None = None  # a folder on the person's computer, opened in this web chat (folder tools)
    can_answer_questions: bool = False  # not the web site, but a client that shows Clara's questions (island, phone)
    goal: bool = False  # a turn of the conversation's goal (agent/goals.py)
    hidden: bool = False  # the message is a resume's context (a follow-up turn): stored hidden, shown by no client, not the person's words


@dataclass
class _Said:
    """What the answers to messages sent during a wait added to the turn: messages for the prompt, rows for the conversation."""

    messages: list[dict] = field(default_factory=list)
    rows: list[TurnRow] = field(default_factory=list)

    def add(self, message: dict, row: TurnRow) -> None:
        self.messages.append(message)
        self.rows.append(row)


@dataclass
class _Pending:
    token_id: int | None
    expected: frozenset[str]
    future: asyncio.Future


@dataclass
class TurnPlan:
    """What a turn resolved before it started: its conversation, model, state and tools."""

    conversation: Conversation | None
    choice: Choice
    state: TurnState
    hidden: set[str] = field(default_factory=set)
