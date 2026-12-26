"""Clara loads a tool pack into a chat, and removes one. See DECISIONS.md, « Clara loads the tool packs herself » (2026-12-01).

load_pack, unload_pack   write   class pack_load   target packs

In a chat and in a sub agent's conversation the packs of the conversation's mode are the ones Clara may load, and nothing switches
them on by itself (`Packs.with_mode` does that only in an automation's conversation, which does not have these tools). A sub agent
starts with the packs its parent has on, and cannot know in advance which others its task needs: it loads them as a chat does. A loaded pack is stored with the
conversation, where the « + » menu reads it, and stays on until she or you switch it off. Its tools are offered from the next round of
the turn (`TurnState.packs_on`, as `skill_run` does). The mode's list is checked when the tool is called, not only in what is offered.

Loading asks nothing, even after outside content was read: `pack_load` is approve, and approve when tainted. That is safe only because a
loaded pack grants no permission: each call of its tools is still decided by the mode's verdicts. If loading ever grants anything, the
class must ask when tainted.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..tools.base import Tool, ToolContext, ToolError, TurnState, fixed
from .registry import BY_ID, Pack

if TYPE_CHECKING:
    from ..memory.conversations import Conversation
    from ..services import Services

TARGET = "packs"


def _pack(name: str) -> Pack:
    found = BY_ID.get(str(name or "").strip())
    if found is None:
        raise ToolError(f"No tool pack {name!r}: give the id of a pack your mode lists (in this tool's description).")
    return found


def _conversation(context: ToolContext) -> Conversation:
    if context.services.packs is None or not context.turn.conversation_id:
        raise ToolError("A tool pack is loaded in a conversation only.")
    return context.services.conversations.require(context.turn.conversation_id)


def _switch(context: ToolContext, conversation: Conversation, packs: list[str], pack: Pack) -> None:
    context.services.conversations.update(conversation.id, packs=packs)
    context.turn.packs_on.append(pack.id)  # the turn works out the tools offered again before its next round


def _load(context: ToolContext, pack: str = "") -> str:
    s = context.services
    conversation = _conversation(context)
    found = _pack(pack)
    if found.id not in s.packs.mode_packs(conversation) or found.where == "automation":
        raise ToolError(
            f"Your mode does not let you load {found.label} ({found.id}): only the person can switch it on."
        )
    if found.id in s.packs.active(conversation):
        return f"{found.label} is already on."
    why = s.packs.unavailable(found)
    if why:
        raise ToolError(f"{found.label} cannot be used now: {why}")
    _switch(context, conversation, [*conversation.active_packs(), found.id], found)
    return f"Loaded {found.label}: its tools are offered now, and each call still follows the mode."


def _unload(context: ToolContext, pack: str = "") -> str:
    s = context.services
    conversation = _conversation(context)
    found = _pack(pack)
    if found.id not in s.packs.active(conversation):
        return f"{found.label} is not on."
    _switch(context, conversation, [item for item in conversation.active_packs() if item != found.id], found)
    return f"Removed {found.label}: its tools are no longer offered."


def loadable(s: Services, conversation: Conversation) -> list[Pack]:
    """The packs of the conversation's mode that are off in it and may be on in a chat."""
    on = set(s.packs.active(conversation))
    return [
        BY_ID[pack] for pack in s.packs.mode_packs(conversation) if pack not in on and BY_ID[pack].where != "automation"
    ]


def _chat(s: Services, state: TurnState) -> Conversation | None:
    """The conversation, when the turn is a chat or a sub agent's: not a run nobody watches or an automation's conversation."""
    if s.packs is None or state.mode != "interactive" or not state.conversation_id:
        return None
    conversation = s.conversations.get(state.conversation_id)
    return conversation if conversation is not None and not s.packs.by_mode(conversation) else None


def install(s: Services) -> None:
    for tool in loader_tools():
        s.toolbox.add(tool)

    def can_load(state: TurnState) -> bool:
        conversation = _chat(s, state)
        return conversation is not None and bool(loadable(s, conversation))

    def note(state: TurnState) -> str:
        conversation = _chat(s, state)
        packs = loadable(s, conversation) if conversation is not None else []
        listed = ", ".join(
            f"{pack.id} ({pack.label}{', cannot be used now' if s.packs.unavailable(pack) else ''})" for pack in packs
        )
        return f" You may load: {listed}." if listed else ""

    conditions: dict[str, Callable[[TurnState], bool]] = {
        "load_pack": can_load,
        "unload_pack": lambda state: _chat(s, state) is not None,
    }
    s.agent.tool_conditions.update(conditions)
    s.agent.tool_notes["load_pack"] = note


def loader_tools() -> list[Tool]:
    parameter = {"pack": {"type": "string", "description": "The pack's id (mail)."}}
    return [
        Tool(
            "load_pack",
            "Load a tool pack into this conversation: its tools are offered to you from your next step and stay on until it is "
            "removed. Load one when the person's request needs its tools; a pack gives no permission, each call still follows the "
            "mode.",
            _load,
            fixed("pack_load", "write", TARGET, lambda arguments: f"Load the tool pack {arguments.get('pack')}."),
            parameter,
            ("pack",),
            label="Loaded a tool pack",
            note=("plug", "Loaded the tool pack", "pack"),
        ),
        Tool(
            "unload_pack",
            "Remove a tool pack from this conversation when its tools are no longer needed: they are no longer offered.",
            _unload,
            fixed("pack_load", "write", TARGET, lambda arguments: f"Remove the tool pack {arguments.get('pack')}."),
            parameter,
            ("pack",),
            label="Removed a tool pack",
            note=("plug", "Removed the tool pack", "pack"),
        ),
    ]
