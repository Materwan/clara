"""Slash commands (and what they read from Clara), in your server only, for you only."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Literal

import discord
from discord import app_commands

from .api import ClaraError
from .text import due_text, skill_choices, split_message

log = logging.getLogger("clara_discord")

SKILLS_KEPT = 30.0  # seconds the skills of a conversation are remembered: autocomplete asks at every key
ARGUMENTS_MAX = 4000  # characters of what follows a skill name: more is refused before anything is sent
AUTOCOMPLETE_WAIT = 2.5  # seconds: Discord drops an autocomplete that takes more than 3


class Commands:
    """The part of `ClaraBot` that holds the command tree's handlers."""

    async def skills_of(self, conversation: str, fresh: bool = False) -> list[dict]:
        """The skills a conversation can run (its project decides), kept `SKILLS_KEPT` seconds unless `fresh`."""
        now = time.monotonic()
        kept = self.skills_seen.get(conversation)
        if kept and not fresh and now - kept[0] < SKILLS_KEPT:
            return kept[1]
        project = (await self.clara.call("GET", f"/v1/conversations/{conversation}")).get("project")
        found = (
            await self.clara.call("GET", "/v1/skills", params={"project": "none" if project is None else project})
        )["skills"]
        self.skills_seen = {key: seen for key, seen in self.skills_seen.items() if now - seen[0] < SKILLS_KEPT}
        self.skills_seen[conversation] = (now, found)
        return found

    async def tools_text(self, pack: str | None, state: str | None, current: str | None = None) -> str:
        """The packs of the current conversation (a new one starts with web search), after switching one if asked. The
        conversation decides: what is on here is on wherever it is continued."""
        listing = (await self.clara.call("GET", "/v1/packs", params={"where": "chat"}))["packs"]
        current = current or self.conversation()
        active = (await self.clara.call("GET", f"/v1/conversations/{current}"))["packs"] if current else ["web"]
        note = ""
        if pack:
            wanted = pack.strip().lower()
            match = next((item for item in listing if wanted in (item["id"], item["label"].lower())), None)
            if match is None:
                return f"No tool called {pack!r}: " + ", ".join(item["id"] for item in listing) + "."
            on = (match["id"] not in active) if state is None else state == "on"
            active = [item for item in active if item != match["id"]] + ([match["id"]] if on else [])
            if current:
                await self.clara.call("PATCH", f"/v1/conversations/{current}", json={"packs": active})
            else:
                made = await self.clara.call("POST", "/v1/conversations", json={"packs": active})
                self.set_conversation(made["id"])
                note = "\n(A new conversation was started for it.)"
        lines = [
            f"{'✅' if item['id'] in active else '▫️'} `{item['id']}` — {item['label']}"
            + ("" if item["available"] else f" ({item['reason']})")
            for item in listing
        ]
        return "\n".join(lines) + note + "\n`/tools pack:<id> state:on|off` switches one."

    # ------------------------------------------------------------------
    # Slash commands, in your server only, for you only
    # ------------------------------------------------------------------
    def _register_commands(self) -> None:
        tree = self.tree
        here = app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)

        async def only_you(interaction: discord.Interaction) -> bool:
            if not self.is_you(interaction):
                await interaction.response.send_message("Not for you.", ephemeral=True)
                return False
            return True

        @tree.command(name="new", description="Start a new conversation with Clara")
        @here
        async def new(interaction: discord.Interaction) -> None:
            if not await only_you(interaction):
                return
            forum = self.bot_forum("main")
            if forum is None:
                await interaction.response.send_message("The Conversations forum is not made yet.", ephemeral=True)
                return
            made = await forum.create_thread(
                name="New conversation", content="Write here: a new conversation with Clara."
            )
            await interaction.response.send_message(f"New conversation: <#{made.thread.id}>.", ephemeral=True)

        @tree.command(name="status", description="Clara's state")
        @here
        async def status(interaction: discord.Interaction) -> None:
            if not await only_you(interaction):
                return
            try:
                info = await self.clara.call("GET", "/v1/admin/status")
                lines = [
                    f"Clara {info['version']}, {info['state']}; model {info['models']['default'] or '(none)'}",
                    f"pending approvals: {info['approvals_pending']}",
                ]
                lines += [f"⚠️ {text}" for text in info["alerts"].values()]
                await interaction.response.send_message("\n".join(lines), ephemeral=True)
            except ClaraError as error:
                await interaction.response.send_message(f"⚠️ {error}")

        @tree.command(name="tasks", description="Your open tasks")
        @here
        async def tasks(interaction: discord.Interaction) -> None:
            if not await only_you(interaction):
                return
            try:
                found = (await self.clara.call("GET", "/v1/tasks"))["tasks"]
                text = (
                    "\n".join(
                        f"[{t['id']}] {t['title']}"
                        + (f" — due {due_text(t, self.settings.timezone)}" if t["due_at"] else "")
                        for t in found
                    )
                    or "No open task."
                )
                await interaction.response.send_message(split_message(text)[0], ephemeral=True)
            except ClaraError as error:
                await interaction.response.send_message(f"⚠️ {error}")

        @tree.command(name="reminders", description="Reminders to come")
        @here
        async def reminders(interaction: discord.Interaction) -> None:
            if not await only_you(interaction):
                return
            try:
                found = (await self.clara.call("GET", "/v1/reminders"))["reminders"]
                text = "\n".join(f"[{r['id']}] {r['local']} {r['text']}" for r in found if not r["system"]) or "None."
                await interaction.response.send_message(split_message(text)[0], ephemeral=True)
            except ClaraError as error:
                await interaction.response.send_message(f"⚠️ {error}")

        @tree.command(name="tools", description="The special tools of the current conversation (switch one on or off)")
        @app_commands.describe(
            pack="The tool to switch (its id, as listed)", state="on or off (default: the other one)"
        )
        @here
        async def tools(
            interaction: discord.Interaction, pack: str | None = None, state: Literal["on", "off"] | None = None
        ) -> None:
            if not await only_you(interaction):
                return
            try:
                current = self.mirror.conversation_of(interaction.channel_id)  # a thread: its conversation
                await interaction.response.send_message(await self.tools_text(pack, state, current), ephemeral=True)
            except ClaraError as error:
                await interaction.response.send_message(f"⚠️ {error}")

        @tree.command(name="skill", description="Run one of your skills in this conversation")
        @app_commands.describe(name="The skill to run", arguments="What follows its name, if the skill takes any")
        @here
        async def skill(interaction: discord.Interaction, name: str, arguments: str | None = None) -> None:
            if not await only_you(interaction):
                return
            place = self.chat_place(interaction.channel)
            if place is None:
                await interaction.response.send_message(
                    "Use it in a conversation's thread: that is where a message to Clara goes.", ephemeral=True
                )
                return
            if arguments and len(arguments) > ARGUMENTS_MAX:
                await interaction.response.send_message(
                    f"The arguments are {len(arguments):,} characters: at most {ARGUMENTS_MAX:,}.", ephemeral=True
                )
                return
            conversation, mirrored = place
            await interaction.response.defer(ephemeral=True)  # Clara may take longer than Discord's 3 seconds to answer
            word = name.strip().lstrip("/").lower()
            try:
                known = {item["name"] for item in await self.skills_of(conversation, fresh=True)}
            except ClaraError as error:
                await interaction.followup.send(f"⚠️ {error}", ephemeral=True)
                return
            if word not in known:  # unchecked, a typo would go to the model as a plain message
                await interaction.followup.send(f"No skill called `{word}` in this conversation.", ephemeral=True)
                return
            text = f"/{word} {arguments.strip()}" if arguments and arguments.strip() else f"/{word}"
            channel = interaction.channel
            if mirrored and channel.archived and not await self.reopen(conversation, channel):
                await interaction.followup.send("Not sent.", ephemeral=True)
                return
            await interaction.followup.send(f"Running `{word}`…", ephemeral=True)
            # the server expands the text; no `ref`, so the mirror writes the question in the thread (nothing was typed there)
            body = {
                "message": text,
                "attachments": [],
                "timezone": self.settings.timezone,
                "conversation": conversation,
            }
            await self.ask(channel, body, remember=False, mirrored=mirrored)

        @skill.autocomplete("name")
        async def skill_names(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
            """Read live, never registered: a skill added later shows here at once, with no `tree.sync()`."""
            place = self.chat_place(interaction.channel)
            if place is None or not self.is_you(interaction):
                return []
            try:
                async with asyncio.timeout(AUTOCOMPLETE_WAIT):
                    return skill_choices(await self.skills_of(place[0]), current)
            except Exception as error:  # a failure is no choices: never an error shown while the owner types
                log.info("skill names: %s", error)
                return []

        @tree.command(name="approvals", description="Requests waiting for your answer")
        @here
        async def approvals(interaction: discord.Interaction) -> None:
            if not await only_you(interaction):
                return
            try:
                found = (await self.clara.call("GET", "/v1/approvals", params={"status": "pending"}))["approvals"]
            except ClaraError as error:
                await interaction.response.send_message(f"⚠️ {error}")
                return
            await interaction.response.send_message(
                f"{len(found)} waiting." if found else "Nothing waits.", ephemeral=True
            )
            for approval in found:
                earlier = self.asked.pop(approval["id"], None)
                if earlier is not None:  # asked again lower down: two messages for one request would leave one behind
                    await self.delete_own(earlier)
                await self.show_approval(approval)
