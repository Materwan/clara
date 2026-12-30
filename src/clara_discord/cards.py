"""Approval requests in #approval: the card, its buttons, posting it and clearing the ones that no longer wait."""

from __future__ import annotations

import contextlib
import logging
import re
from typing import TYPE_CHECKING

import discord

from clara.gate.discord_card import card

from .api import ClaraError
from .mirror import temporary

if TYPE_CHECKING:
    from .bot import ClaraBot

log = logging.getLogger("clara_discord")

ANSWERS = (
    ("allow_once", "Allow once", discord.ButtonStyle.success),
    ("refuse_once", "Refuse once", discord.ButtonStyle.secondary),
)
ASK_ANSWERS = (  # a question with an action: the web card's words and order
    ("refuse_once", "Refuse", discord.ButtonStyle.secondary),
    ("allow_once", "Yes, run it", discord.ButtonStyle.success),
)
PENDING_MAX = 500  # the most requests `GET /v1/approvals` returns
APPROVAL_CARD = re.compile(
    r"^🔐 (?:Clara asks \(#|#)(\d+)"
)  # a request's message in #approval, as show_approval writes it


class ApprovalButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"clara:approval:(?P<id>[0-9]+):(?P<answer>allow_once|refuse_once)",
):
    def __init__(self, approval_id: int, answer: str, ask: bool = False):
        label, style = next((label, style) for key, label, style in (ASK_ANSWERS if ask else ANSWERS) if key == answer)
        super().__init__(
            discord.ui.Button(label=label, style=style, custom_id=f"clara:approval:{approval_id}:{answer}")
        )
        self.approval_id = approval_id
        self.answer = answer

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item, match: re.Match[str], /):
        return cls(int(match["id"]), match["answer"])

    async def callback(self, interaction: discord.Interaction) -> None:
        bot: ClaraBot = interaction.client  # type: ignore[assignment]
        if interaction.user.id != bot.settings.owner_id:
            await interaction.response.send_message("This is not yours to answer.", ephemeral=True)
            return
        await interaction.response.defer()
        try:
            await bot.clara.call("POST", f"/v1/approvals/{self.approval_id}/decide", json={"answer": self.answer})
        except ClaraError as error:
            with contextlib.suppress(discord.HTTPException):
                await interaction.message.edit(content=f"🔐 #{self.approval_id}: {error}", view=None)
            return
        bot.asked.pop(self.approval_id, None)
        # #approval holds what waits, and this does not any more; if it cannot go now (the hourly pass will), no buttons
        if not await bot.delete_own(interaction.message):
            with contextlib.suppress(discord.HTTPException):
                await interaction.message.edit(view=None)


def approval_view(approval_id: int, allow: bool = True, ask: bool = False) -> discord.ui.View:
    """The buttons of a request; `allow=False` for one the card could not show whole: only Refuse can be pressed."""
    view = discord.ui.View(timeout=None)
    for answer, _, _ in ASK_ANSWERS if ask else ANSWERS:
        button = ApprovalButton(approval_id, answer, ask)
        button.item.disabled = not allow and answer != "refuse_once"
        view.add_item(button)
    return view


class ApprovalCards:
    """The part of `ClaraBot` that posts and sweeps the cards."""

    async def show_approval(self, approval: dict, *, retry: bool = False) -> bool:
        """Post a request in #approval, once. True when it was posted now. With `retry`, a passing failure is raised."""
        if approval["id"] in self.asked or approval.get("status", "pending") != "pending":
            return False
        text, whole = card(approval)  # one too long to show whole cannot be allowed here: Refuse only
        view = approval_view(approval["id"], allow=whole, ask=bool(approval.get("ask")))
        try:  # the server sends only the requests this token may answer; nothing written in a card pings anybody
            self.asked[approval["id"]] = await self.channels["approval"].send(
                text, view=view, allowed_mentions=discord.AllowedMentions.none()
            )
        except discord.HTTPException as error:  # a card that cannot be posted must not stop the stream that brought it
            if retry and temporary(error):
                raise
            log.warning("cannot post request #%s in #approval: %s", approval["id"], error)
            return False
        return True

    async def sweep_approvals(self) -> int:
        """#approval holds the requests that wait. Every card of the bot whose request is not pending goes (settled
        while the bot was away, or expired), and a second card of a pending one; a pending card found here is the one
        the next answer will delete. If Clara cannot say what is pending, nothing is deleted."""
        cards = [
            (message, int(found[1]))
            for message in await self.own_messages(self.channels["approval"], None)
            if (found := APPROVAL_CARD.match(message.content or ""))
        ]  # listed before the pending requests are asked: a card posted meanwhile is in the answer
        waiting = await self.clara.call("GET", "/v1/approvals", params={"status": "pending", "limit": PENDING_MAX})
        pending = {a["id"] for a in waiting["approvals"]}  # the default page is 100: more would lose cards that wait
        kept: set[int] = set()
        removed = 0
        for message, approval_id in cards:  # newest first: the newest card of a pending request stays
            tracked = self.asked.get(approval_id)
            if approval_id in pending and approval_id not in kept and (tracked is None or tracked.id == message.id):
                kept.add(approval_id)
                self.asked.setdefault(approval_id, message)
            elif await self.delete_own(message):
                removed += 1
        return removed
