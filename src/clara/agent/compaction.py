"""Shrinking a long conversation: the transcript and the summary request.

When a conversation fills the model's window, its older messages are replaced by a summary the model writes. The
messages stay in the database (unless CLARA_PURGE_SUMMARISED); the summary stands for them from then on. Nothing is
dropped silently: a transcript too long for one request is summarised in several chunks, each continuing the summary
of the one before.
"""

from __future__ import annotations

import json

from ..llm import Choice, NoModel
from ..memory.conversations import RAN, StoredMessage
from ..skills.store import split_summary, with_skills
from .estimate import CHARS_PER_TOKEN, estimate_stored, estimate_tokens
from .turn_types import (
    NothingToCompact,
    NothingToTitle,
    ServerStopping,
    clean_title,
    log,
)

TITLE_EXCERPT = 1_500
TITLE_INSTRUCTIONS = (
    "Write a title for the conversation below: 3 to 6 words saying what it is about, in the language it is written "
    "in. Answer with the title alone: no quotes, no full stop, no comment."
)
MAX_TRANSCRIPT_CHARS = 60_000
MIN_TRANSCRIPT_CHARS = 4_000
MESSAGE_CHARS = 1_500
TOOL_RESULT_CHARS = 300
TOOL_ARGUMENT_CHARS = 200

COMPACT_PROMPT = (
    "You are summarising a conversation between a person and their AI assistant, Clara, so that Clara can continue "
    "the work without the original messages.\n"
    "Write a factual summary (at most 800 words) that keeps: the person's goals, instructions and preferences; "
    "decisions taken; files that were read, created or changed; commands that were run and what they showed; errors "
    "and how they were solved; what remains to be done.\n"
    "Copy identifiers exactly as written, never paraphrase them: file paths, commands, names, ids, numbers, URLs, "
    "error messages.\n"
    "Write it in the language the person speaks. No commentary, no greeting."
)


def transcript_budget(window: int) -> int:
    """How many characters of transcript one summary request may carry, for a model window."""
    return max(MIN_TRANSCRIPT_CHARS, min(MAX_TRANSCRIPT_CHARS, int(window * CHARS_PER_TOKEN * 0.4)))


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[:limit] + " […]"


def _call_text(call: dict) -> str:
    function = call.get("function") or {}
    arguments = json.dumps(function.get("arguments") or {}, ensure_ascii=False, default=str)
    return f"{function.get('name', '?')}({_clip(arguments, TOOL_ARGUMENT_CHARS)})"


def message_line(role: str, content: str, tool_calls: list | None = None, tool_name: str | None = None) -> str:
    """One message as a line of transcript ("" when it says nothing)."""
    if role == "tool":
        return f"[{tool_name or 'tool'} result] {_clip(content, TOOL_RESULT_CHARS)}"
    if role == "assistant":
        said = _clip(content, MESSAGE_CHARS)
        calls = [_call_text(call) for call in tool_calls or []]
        if calls:
            said = (said + " " if said else "") + f"[called: {', '.join(calls)}]"
        return f"Clara: {said}" if said else ""
    return f"Person: {_clip(content, MESSAGE_CHARS)}"


def _line(message) -> str:
    """One stored message as a line of transcript. A skill command is only the words typed (`/review-pr 12`), and a skill Clara ran
    only her call (`Clara ran /review-pr 12`, told as hers, not as the person's): the skill's own text is not kept in a summary, the
    line naming the skills that were run is (`Compaction._compact_locked`, below)."""
    shown = getattr(message, "shown", "")
    # what ended while she waited: hers to know, not said by the person
    if message.role == "user" and getattr(message, "hidden", False):
        return f"Clara was told: {_clip(message.content, MESSAGE_CHARS)}"
    if message.role == "user" and shown.startswith(RAN):
        return f"Clara: [ran the skill {_clip(shown[len(RAN) - 1 :], MESSAGE_CHARS)}]"
    said = shown if message.role == "user" and shown.startswith("/") else message.content
    return message_line(message.role, said, message.tool_calls, message.tool_name)


def build_transcript(messages: list) -> str:
    """Stored messages (anything with role, content, tool_calls, tool_name) as plain text for the summariser."""
    return "\n".join(line for line in map(_line, messages) if line)


def chunk_messages(messages: list, budget: int = MAX_TRANSCRIPT_CHARS) -> list[list]:
    """The messages in consecutive groups whose transcripts each fit in `budget` characters."""
    chunks: list[list] = []
    current: list = []
    used = 0
    for message in messages:
        size = len(_line(message))
        size = size + 1 if size else 0
        if current and used + size > budget:
            chunks.append(current)
            current, used = [], 0
        current.append(message)
        used += size
    if current:
        chunks.append(current)
    return chunks


def summary_request(transcript: str, previous_summary: str = "", focus: str = "") -> list[dict]:
    request = ""
    if previous_summary:
        request += f"Summary of the conversation before these messages:\n{previous_summary}\n\n"
    request += f"Conversation:\n{transcript}"
    if focus:
        request += f"\n\nPay particular attention to: {focus}"
    return [{"role": "system", "content": COMPACT_PROMPT}, {"role": "user", "content": request}]


class Compaction:
    """Compaction and titles, part of `Agent` (turn.py)."""

    def _history_overflows(self, conversation_id: str, without_turn: str = "") -> bool:
        conversation = self.s.conversations.get(conversation_id)
        if conversation is None or not self.settings.compact_percent:
            return False
        return (
            self.s.conversations.turns_after(conversation_id, conversation.summary_upto, without_turn)
            > self.settings.history_turns
        )

    # ------------------------------------------------------------------
    # Compaction and titles
    # ------------------------------------------------------------------
    def context_info(self, conversation_id: str) -> dict:
        conversation = self.s.conversations.require(conversation_id)
        breakdown = self.s.conversations.context_breakdown(conversation_id)
        try:
            choice = self.s.router.choose(conversation.model, conversation.local_only)
            window, assumed = choice.window, self.s.catalog.assumed(choice.ref)
            if breakdown:
                breakdown["changed"] = choice.ref != breakdown["chosen"]
        except NoModel:
            window, assumed = self.settings.ollama_context, False
        return {
            "conversation": conversation_id,
            "summary": conversation.summary,
            "messages": self.s.conversations.message_count(conversation_id, conversation.summary_upto),
            "tokens": conversation.context_tokens,
            "window": window,
            "assumed": assumed,
            "percent": round(100 * conversation.context_tokens / window, 1),
            "breakdown": breakdown,
        }

    async def compact(self, conversation_id: str, focus: str = "") -> tuple[float, float]:
        if not self.accepting:
            raise ServerStopping("The server is stopping and takes no new request.")
        conversation = self.s.conversations.require(conversation_id)
        self._side_jobs += 1
        try:
            async with self._lock(conversation_id):
                choice = self.s.router.choose(conversation.model, conversation.local_only)
                return await self._compact_locked(conversation_id, focus, choice=choice)
        finally:
            self._side_jobs -= 1

    @staticmethod
    def _split_recent(rows: list[StoredMessage], keep: int) -> tuple[list[StoredMessage], list[StoredMessage]]:
        user_rows = [index for index, row in enumerate(rows) if row.role == "user" and not row.shown.startswith(RAN)]
        if keep <= 0 or len(user_rows) <= keep:
            return rows, []
        boundary = user_rows[-keep]
        return rows[:boundary], rows[boundary:]

    async def _compact_locked(
        self,
        conversation_id: str,
        focus: str = "",
        keep: int | None = None,
        choice: Choice | None = None,
        without_turn: str = "",
    ) -> tuple[float, float]:
        """Summarise the older turns. `without_turn`: the turn in flight, whose stored question is no older turn: it is neither
        summarised away nor counted."""
        conversation = self.s.conversations.require(conversation_id)
        choice = choice or self.s.router.choose(conversation.model, conversation.local_only)
        window = choice.window
        summariser = self.s.router.upkeep(choice, conversation.local_only)
        keep = self.settings.keep_recent_turns if keep is None else keep
        rows = self.s.conversations.messages_after(conversation_id, conversation.summary_upto, without_turn)
        if not rows:
            raise NothingToCompact("the conversation is empty: nothing to compact")
        old, kept = self._split_recent(rows, keep)
        if not old:
            raise NothingToCompact("nothing older than the turns kept")
        summary, carried = split_summary(
            conversation.summary
        )  # the summariser gets the text; the skills line is made again below
        skills = self.s.skills.run_in(conversation_id, conversation.project_id, carried)
        for chunk in chunk_messages(old, transcript_budget(summariser.window)):
            transcript = build_transcript(chunk)
            if transcript:
                messages = summary_request(transcript, summary, focus)
                try:
                    text = await self.runner.complete(
                        messages, summariser, kind="summary", conversation_id=conversation_id
                    )
                except Exception:
                    if summariser.ref == choice.ref:
                        raise
                    summariser = choice
                    text = await self.runner.complete(
                        messages, summariser, kind="summary", conversation_id=conversation_id
                    )
                if not text.strip():
                    raise RuntimeError("the model returned an empty summary")
                summary = text.strip()
            self.s.conversations.set_summary(
                conversation_id, with_skills(summary, skills), chunk[-1].id, conversation.context_tokens
            )
        measured = estimate_tokens(conversation.summary) + sum(
            estimate_stored(row.content, row.prefix, row.tool_calls) for row in rows
        )
        fixed = max(0, conversation.context_tokens - measured)
        summary = with_skills(summary, skills)
        after_tokens = (
            fixed + estimate_tokens(summary) + sum(estimate_stored(r.content, r.prefix, r.tool_calls) for r in kept)
        )
        self.s.conversations.set_summary(conversation_id, summary, old[-1].id, after_tokens)
        if self.settings.purge_summarised:
            if self._read_untrusted(conversation_id):  # the tool rows that say so are about to go: the taint stays
                self.s.conversations.taint(conversation_id, "summarised")
            self.s.conversations.purge_summarised(conversation_id, old[-1].id)
        return 100 * conversation.context_tokens / window, 100 * after_tokens / window

    async def title(self, conversation_id: str) -> str:
        conversation = self.s.conversations.get(conversation_id)
        if conversation is None:
            raise NothingToTitle("No such conversation")
        if conversation.title:
            return conversation.title
        question, answer = self.s.conversations.first_exchange(conversation_id)
        if question:
            excerpt = f"Question: {question[:TITLE_EXCERPT]}" + (
                f"\n\nAnswer: {answer[:TITLE_EXCERPT]}" if answer else ""
            )
        else:
            excerpt = conversation.summary[: 2 * TITLE_EXCERPT]
        if not excerpt.strip():
            raise NothingToTitle("The conversation has nothing to title yet")
        choice = self.s.router.upkeep(
            self.s.router.choose(conversation.model, conversation.local_only), conversation.local_only
        )
        messages = [{"role": "system", "content": TITLE_INSTRUCTIONS}, {"role": "user", "content": excerpt}]
        self._side_jobs += 1
        try:
            text = await self.runner.complete(messages, choice, kind="title", conversation_id=conversation_id)
        finally:
            self._side_jobs -= 1
        title = clean_title(text)
        if not title:
            raise RuntimeError("the model returned an empty title")
        return self.s.conversations.title_if_untitled(conversation_id, title)

    async def _title_quietly(self, conversation_id: str) -> None:
        try:
            await self.title(conversation_id)
        except Exception as error:  # a title is a nicety: its failure is a log line
            log.info("no title for %s: %s", conversation_id, error)
