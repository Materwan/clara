"""Chat: one question, streamed as server-sent events or answered as one JSON object.

POST /v1/chat/stream                  the events of the turn, as they come (`keep_running`: it goes on if you leave)
POST /v1/chat                         the `done` event only (approvals are not waited for: they are pushed)
GET /v1/conversations/{id}/run        follow the answer a conversation is giving, from its first event (`turn`: that one)
DELETE /v1/conversations/{id}/run     stop that answer (what was said is kept, marked interrupted)
POST /v1/conversations/{id}/run/messages   a message for Clara while that answer waits (web only; 409 when it does not wait)
POST /v1/turns/{id}/tool-results      a client's answers to `tool_requests` (only the token that opened the turn)
POST /v1/documents/extract            the text of a PDF or Word file, for a client that puts documents in messages
"""

from __future__ import annotations

import base64
import binascii
import contextlib
from collections.abc import AsyncIterator

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from .. import offload
from ..agent.runs import AlreadyRunning, Run
from ..agent.turn import ChatRequest
from ..folders.tools import FolderRequest
from ..knowledge import ingest
from ..knowledge.attachments import MAX_ATTACHMENTS, Attached, FileError, prepare, shown_name
from ..knowledge.ingest import IngestError
from ..skills import SkillError
from .common import (
    ApiError,
    caller,
    error_event,
    event_stream,
    failure,
    for_token,
    needs,
    refuse_when_stopping,
    services,
    sse,
    with_keepalive,
)
from .modes import settable

router = APIRouter(prefix="/v1", tags=["chat"])

MAX_MESSAGE = 2_000_000
MAX_ATTACHMENT_CHARS = 42_000_000


class Attachment(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: str = Field(max_length=MAX_ATTACHMENT_CHARS, description="The file's bytes, base64")


class FolderBody(BaseModel):
    id: str = Field(
        pattern=r"^[0-9a-zA-Z-]{8,64}$", description="The browser's id for this grant: a new one per folder picked"
    )
    name: str = Field(min_length=1, max_length=200, description="The folder's name, as the browser shows it")
    budget_bytes: int | None = Field(
        default=None,
        ge=0,
        le=100_000_000,
        description="Bytes of file content Clara may read (None: the runtime setting)",
    )


class ChatBody(BaseModel):
    message: str = Field(default="", max_length=MAX_MESSAGE)
    conversation: str | None = Field(default=None, pattern=r"^c[0-9a-f]{16}$")
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_ATTACHMENTS)
    project: int | None = None
    model: str | None = Field(default=None, max_length=200)
    fork_of: int | None = None
    timezone: str | None = Field(default=None, max_length=64)
    tools: list[dict] = Field(default_factory=list, max_length=64)
    instructions: str = Field(default="", max_length=20_000)
    incognito: bool = False
    local_only: bool = False
    mode: str | None = Field(
        default=None, max_length=30, description="The mode's name of a new conversation (null: it follows its project)"
    )
    ref: str = Field(default="", max_length=40, description="The message's id on Discord, when the bot sends it")
    mirror_thread: str = Field(
        default="", max_length=40, description="A new conversation started in a Discord forum post: its thread"
    )
    keep_running: bool = Field(
        default=False,
        description="The answer goes on if the stream is closed (follow it again with GET /v1/conversations/{id}/run)",
    )
    folder: FolderBody | None = Field(
        default=None, description="A folder on the person's computer, opened in this web conversation (folder tools)"
    )


def _files(body: ChatBody) -> tuple[Attached, ...]:
    files = []
    for item in body.attachments:
        try:
            files.append(Attached(item.name, base64.b64decode(item.data, validate=True)))
        except (binascii.Error, ValueError):
            raise ApiError(422, f"{item.name}: the file is not base64.") from None
    return tuple(files)


def _skill_command(body: ChatBody, request: Request, files: tuple[Attached, ...]) -> tuple[str, str]:
    """The message the model gets and the text the conversation shows for it. A message that starts with `/<skill>`, a skill of the
    conversation's project, is the skill's instructions with the arguments put in (and shows what was typed); any other message,
    an unknown or reserved word and a skill reserved for another project included, is plain text and stays as it is."""
    s = services(request)
    conversation = s.conversations.get(body.conversation) if body.conversation else None
    try:
        found = s.skills.expand(body.message, conversation.project_id if conversation else body.project)
    except SkillError as error:
        raise ApiError(error.status, str(error)) from None
    if found is None:
        return body.message, ""
    attached = f"\n\n(Attached: {', '.join(shown_name(item.name) for item in files)})" if files else ""
    return found.text, found.shown + attached


async def chat_request(body: ChatBody, request: Request, wait: bool) -> ChatRequest:
    who = caller(request)
    files = await offload.run(_files, body) if body.attachments else ()
    if not body.message.strip() and not files:
        raise ApiError(422, "The message is empty.")
    message, shown = _skill_command(body, request, files)
    try:
        prepared = await offload.run(prepare, message, files) if files else prepare(message, files)
    except FileError as error:
        raise ApiError(422, str(error)) from None
    if body.project is not None and services(request).projects.get(body.project) is None:
        raise ApiError(404, f"No project {body.project}.")
    conversation_mode = None if body.conversation else settable(request, body.mode)  # only for a new conversation
    if body.conversation and services(request).mirror.is_archived(body.conversation):
        raise ApiError(409, "This conversation is archived: unarchive it to write in it.")
    return ChatRequest(
        message=prepared.message,
        client=who.client,
        token_id=who.token.id,
        conversation=body.conversation,
        tools=tuple(body.tools),
        instructions=body.instructions,
        timezone=body.timezone,
        images=prepared.images,
        files=files,
        project=body.project,
        model=body.model,
        fork_of=body.fork_of,
        incognito=body.incognito,
        local_only=body.local_only,
        conversation_mode=conversation_mode,
        wait_for_approvals=wait,
        ref=body.ref,
        shown=shown,
        mirror_thread=body.mirror_thread,
        can_answer_questions=who.may_answer_questions,
        folder=FolderRequest(body.folder.id, body.folder.name, body.folder.budget_bytes) if body.folder else None,
    )


def _followed(events: AsyncIterator[dict], request: Request, run: Run | None = None) -> AsyncIterator[str]:
    token, s = caller(request).token, services(request)

    def queued_behind() -> str:
        """The turn that holds a request this token may not answer and waits, with `run` queued behind it."""
        ahead = s.agent.runs.followable(run.conversation) if run is not None and run.conversation else None
        if ahead is None or ahead is run or ahead.state.waits <= 0:
            return ""
        held = (s.approvals.get(approval_id) for approval_id in s.approvals.held(ahead.turn_id))
        return ahead.turn_id if any(item and not token.may_answer(item.level) for item in held) else ""

    async def lines() -> AsyncIterator[str]:
        async with contextlib.aclosing(with_keepalive(events)) as stream:
            async for event in for_token(stream, token, s.approvals, queued_behind):
                yield ": keepalive\n\n" if event is None else sse(event)

    return lines()


@router.post("/chat/stream", dependencies=[needs("any")])
async def chat_stream(body: ChatBody, request: Request):
    refuse_when_stopping(request)
    agent = services(request).agent
    if body.keep_running and body.tools:
        raise ApiError(422, "keep_running cannot carry client tools: they need the client to stay.")
    # the bot's messages wait their turn, as they did when its turns were not runs
    queue = caller(request).client == "discord"
    if body.keep_running and not queue and body.conversation and agent.runs.of(body.conversation) is not None:
        raise ApiError(409, "Clara is already answering in this conversation: follow it, or stop it.")
    chat = await chat_request(body, request, wait=True)
    try:
        plan = agent.plan(chat)  # what fails before streaming is a plain HTTP error
    except Exception as error:
        raise failure(error, "chat") from None

    if body.keep_running:
        try:
            run = agent.runs.start(chat, plan, lambda error: error_event(error, "chat"), queue=queue)
        except AlreadyRunning:
            raise ApiError(409, "Clara is already answering in this conversation: follow it, or stop it.") from None
        return event_stream(_followed(run.follow(), request, run))

    async def lines() -> AsyncIterator[str]:
        try:
            async with contextlib.aclosing(_followed(agent.turn(chat, plan), request)) as stream:
                async for line in stream:
                    yield line
        except Exception as error:  # once streaming, a failure is the last event
            yield sse(error_event(error, "chat"))

    return event_stream(lines())


def _running(request: Request, conversation_id: str) -> Run:
    run = services(request).agent.runs.of(conversation_id)
    if run is None:
        raise ApiError(404, "Clara is not answering in this conversation.")
    return run


@router.get("/conversations/{conversation_id}/run")
async def follow_run(conversation_id: str, request: Request, turn: str = ""):
    """The answer in progress, from its start: `resume` (your question, or `hidden` for a follow-up), what was said so
    far, then what comes. `turn`: the run of that turn, for a client that started one that may wait behind another."""
    runs = services(request).agent.runs
    run = runs.turn(turn) if turn else runs.followable(conversation_id)
    if run is None or run.conversation != conversation_id:
        raise ApiError(404, "Clara is not answering in this conversation.")
    approvals = services(request).approvals

    async def events() -> AsyncIterator[dict]:
        first = {"type": "resume", "message": run.question, "attachments": run.attachments}
        yield {**first, "hidden": True} if run.hidden else first
        async with contextlib.aclosing(run.follow()) as followed:
            async for event in followed:
                if event["type"] == "approval":  # answered since it was said: the card shows how it ended
                    current = approvals.get(event["approval"]["id"])
                    if current is not None:
                        event = {**event, "approval": current.describe()}
                yield event

    return event_stream(_followed(events(), request, run))


@router.delete("/conversations/{conversation_id}/run", dependencies=[needs("any")])
async def stop_run(conversation_id: str, request: Request, turn: str = "") -> dict:
    runs = services(request).agent.runs
    run = runs.turn(turn) if turn else None  # the one the page follows; a goal's later turns are not runs of their own
    if run is None or run.conversation != conversation_id:
        run = runs.of(conversation_id) or runs.followable(conversation_id)
    if run is None:
        raise ApiError(404, "Clara is not answering in this conversation.")
    await services(request).agent.runs.stop(run, "you stopped it")
    return {"ok": True}


class WaitMessage(BaseModel):
    message: str = Field(max_length=MAX_MESSAGE)
    ref: str = Field(
        default="",
        max_length=40,
        description="The page's own id for the message: the `interjection` event brings it back",
    )


@router.post("/conversations/{conversation_id}/run/messages", dependencies=[needs("any")])
async def message_during_wait(conversation_id: str, body: WaitMessage, request: Request) -> dict:
    """The one way to write to a conversation that is answering, and only while its answer waits (for a sub agent's report, an
    approval, the answers to `ask`): Clara reads the message at the wait point and answers it, and the wait goes on. It is
    not an answer to a request or to questions. Only the web site's tokens may (the Discord bot and scripts keep the 409 of
    `POST /v1/chat/stream`); text only."""
    refuse_when_stopping(request)
    if caller(request).token.client != "web":
        raise ApiError(409, "Only the web site may write to Clara while she waits.")
    run = _running(request, conversation_id)
    if not body.message.strip():
        raise ApiError(422, "The message is empty.")
    if not run.tell(body.ref, body.message):
        raise ApiError(
            409, "Clara is not waiting for a report, a request or an answer: wait for the end of her answer."
        )
    return {"ok": True}


@router.post("/chat", dependencies=[needs("any")])
async def chat_once(body: ChatBody, request: Request) -> dict:
    refuse_when_stopping(request)
    agent = services(request).agent
    chat = await chat_request(body, request, wait=False)
    done: dict = {}
    approvals: list[dict] = []
    try:
        async with contextlib.aclosing(agent.turn(chat)) as events:
            async for event in events:
                if event["type"] == "tool_requests":
                    raise ApiError(422, "POST /v1/chat cannot carry client tools: use /v1/chat/stream.")
                if event["type"] == "approval" and caller(request).token.may_answer(event["approval"]["level"]):
                    approvals.append(event["approval"])
                if event["type"] == "done":
                    done = event
    except ApiError:
        raise
    except Exception as error:
        raise failure(error, "chat") from None
    return {**done, "approvals": approvals}


class ToolResult(BaseModel):
    id: str = Field(max_length=64)
    content: str = Field(max_length=60_000_000)


class ToolResults(BaseModel):
    results: list[ToolResult] = Field(max_length=64)


@router.post("/turns/{turn_id}/tool-results", dependencies=[needs("any")])
def tool_results(turn_id: str, body: ToolResults, request: Request) -> dict:
    who = caller(request)
    try:
        services(request).agent.submit_results(turn_id, who.token.id, {item.id: item.content for item in body.results})
    except KeyError:
        raise ApiError(404, "No turn of yours is waiting for these results.") from None
    except ValueError as error:
        raise ApiError(422, str(error)) from None
    return {"ok": True}


class Document(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    data: str = Field(max_length=MAX_ATTACHMENT_CHARS)


@router.post("/documents/extract", dependencies=[needs("any")])
def extract(body: Document) -> dict:
    try:
        raw = base64.b64decode(body.data, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(422, "The file is not base64.") from None
    if len(raw) > 30_000_000:
        raise ApiError(413, "A document may be 30 MB at most.")
    try:
        found = ingest.extract(body.name, raw)
    except IngestError as error:
        raise ApiError(422, f"{body.name}: {error}") from None
    return {"name": found.path, "kind": found.kind, "text": found.text, "chars": len(found.text)}
