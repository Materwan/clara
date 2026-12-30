"""`clara-discord`: the Discord bot, a separate process and a client of Clara like any other. It lives in your private
Discord server (you and the bot, nobody else) and uses four text channels, given by id; it has no direct-message
function: DMs are ignored.

* It connects with the guild and message-content intents, no member list. It answers **one** Discord user id
  (yours), in **one** channel (#general) and in commands, and ignores every other user and channel.
* What you write in #general goes to Clara in the current conversation (`/new` starts another), with its files (PDF,
  Word, text, pictures); Clara's answer, and notes she writes in `notes/`, come back there.
* Approval requests go to #approval with buttons: allow once and refuse once (#general
  says where to answer). The bot's token may answer every level but *destructive* (deletions, overwrites, merges):
  the server tells the bot nothing about those (no card, no line), and they are answered on the web or with clara-admin.
* The event stream posts what the server routes (you choose each kind's channel on the web site, or switch it off; by
  default only Clara's `notify` calls in #notification, hook failures and alerts in #alerts). What was missed while the
  bot was away arrives when it reconnects. With a server that names no channel, the category's default applies.
* The channels keep what still helps (`tidy`): #approval only the requests that wait (a request that is settled or
  expires is deleted), #alerts only the alerts whose problem lasts (`alert_resolved` deletes the message), and
  #notification loses the lines about a run whose forum thread is gone. The bot deletes only its own messages.
* A **voice message** from you in a conversation's thread is transcribed by Clara's server (`POST /v1/dictation`, client
  `discord`) into that conversation, which becomes tainted for good. With the `discord` client's automatic sending on,
  the server sends it as a message at once and the thread shows it like any question; off, the bot only replies with the
  transcript for you to copy, edit and post, and nothing is sent. Its size and length are checked before the download;
  voice never approves a request; the audio is dropped after the call.
* An automation with « Show in history » ticked lives in one forum thread (its conversation, in its automation's forum) and
  puts nothing in #general: when a run starts the bot posts its link in the channel the server names (#notification
  by default), the run's questions, reminder and end are written in the thread, and you answer there. The answer itself
  is already in the thread (the mirror writes it), so the `said` message is not posted a second time.
* When any other scheduled run asks you something (an `ask` event) the question is posted in #general, with a thread under
  it when the run has the Discord thread pack: what you write in that thread goes to the run's conversation, whatever the
  current conversation is. If the bot may not create threads, or the run has no thread, the run's conversation becomes
  the current one instead. When the run ends (or is closed without your answer) the bot says so in #general and
  deletes the thread (it archives it when it may not delete); the conversation stays in Clara. A run can also open,
  write in and remove a thread by itself.
* An automation that delivers to Discord, or Clara herself (`discord_say`), puts a message in #general (`ask` event,
  stage `said`): its conversation becomes the current one, so what you write next goes to it.
* `/skill name:<skill> arguments:<text>` sends `/<skill> <text>` to the conversation of the thread you are in, as if you had
  typed it there: the server expands it (the bot expands nothing), and the answer comes in the thread. The names are
  suggested as you type, read from Clara each time (a skill added later needs no `tree.sync()`).
* A heartbeat every minute lets the server alert you when the bot is gone. It also tells the channels the bot found and
  the rights it lacks in them, for the Discord page of the web site, which can have a test message posted in each.

The code is split by role: this module (the client, your messages, its state, start-up), `cards.py` (approval
cards), `delivery.py` (events, tidying), `commands.py` (slash commands), `text.py` (shared helpers).

Exit codes: 0 stopped, 2 a setting, the token, the channels or an intent is wrong (starting again will not help),
3 another bot already runs with the same state file.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import fcntl
import io
import json
import logging
import signal
import sys

import discord
import httpx
from discord import app_commands

from clara.gate.discord_card import LIMIT

from .api import Clara, ClaraError
from .cards import ApprovalButton, ApprovalCards
from .commands import ARGUMENTS_MAX, Commands
from .delivery import GIVE_UP, ICONS, THREAD_RECHECK, Delivery
from .mirror import Mirror
from .settings import Settings, SettingsError
from .text import split_message

# names other modules and the tests import from here
__all__ = [
    "ARGUMENTS_MAX",
    "GIVE_UP",
    "ICONS",
    "LIMIT",
    "THREAD_RECHECK",
    "ApprovalButton",
    "ChannelError",
    "ClaraBot",
    "ClaraError",
    "main",
    "split_message",
    "voice_of",
]

log = logging.getLogger("clara_discord")

MAX_FILES = 4
WAITING_ELSEWHERE = "⏳ Waiting for your answer on the web or another app."
MAX_FILE_BYTES = 25_000_000
MAX_TOTAL_BYTES = 34_000_000  # what Clara takes for one message in all
VOICE_BYTES, VOICE_SECONDS = (
    30_000_000,
    300,
)  # the server's defaults of `dictation_max_bytes` and `dictation_max_seconds`
VOICE_WAIT = 330.0  # seconds a transcription may take: the server stops it at `dictation_timeout` (300 by default)
HEARTBEAT = 60.0
EXIT_SETTINGS = 2
EXIT_RUNNING = 3
THREADS_KEPT = 30
ALERTS_KEPT = 100  # alert keys whose messages are remembered (an alert never cleared would otherwise stay forever)
ALERT_MESSAGES_KEPT = 10  # messages remembered per key (an alert repeats every 6 hours while it lasts)
UNDELETED_KEPT = 100  # messages of ended alerts that Discord refused to delete, remembered to be tried again


class ChannelError(RuntimeError):
    """A configured channel is missing, is not a text channel, or the four are not in one server."""


def voice_of(message: discord.Message) -> discord.Attachment | None:
    """The attachment of a voice message (Discord's voice-message flag, one Ogg opus file), else None."""
    found = message.attachments
    return found[0] if len(found) == 1 and found[0].is_voice_message() else None


class ClaraBot(Commands, Delivery, ApprovalCards, discord.Client):
    def __init__(self, settings: Settings):
        intents = discord.Intents.none()
        intents.guilds = True  # the channels of your server
        intents.guild_messages = True
        intents.message_content = True  # privileged: switched on in the developer portal; no members, no DMs
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.settings = settings
        self.clara = Clara(settings.clara_url, settings.clara_token)
        self.mirror = Mirror(self, self.clara)  # the conversations kept in forums, in your server
        self.tree = app_commands.CommandTree(self)
        self.channels: dict[str, discord.TextChannel] = {}  # general, notification, approval, alerts
        self.guild_id: int | None = None
        self.asked: dict[int, discord.Message] = {}  # approval id -> its message in #approval
        self.elsewhere: set[int] = set()  # channels that say Clara waits for an answer given elsewhere
        self.answering: set[str] = set()  # conversations an answer is being written in
        self.finished: dict[
            str, dict
        ] = {}  # conversation -> its "recap written" event, held until that answer is posted
        self.refused = (0, 0)  # the event Discord last refused, and how many times
        self.listed = asyncio.Event()  # set once #alerts is listed at start: what the relay posts after is not backlog
        self.alive: dict[int, float] = {}  # forum thread id -> when Discord last said it exists (`thread_exists`)
        self.skills_seen: dict[str, tuple[float, list[dict]]] = {}  # conversation -> (when read, its skills)
        self._tasks: list[asyncio.Task] = []
        self._register_commands()

    # ------------------------------------------------------------------
    # State: the current conversation
    # ------------------------------------------------------------------
    def _state(self) -> dict:
        try:
            data = json.loads(self.settings.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, **changes) -> None:
        self.settings.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.settings.state_file.write_text(json.dumps({**self._state(), **changes}), encoding="utf-8")

    def conversation(self) -> str | None:
        return self._state().get("conversation")

    def set_conversation(self, conversation: str | None) -> None:
        self._save(conversation=conversation)

    def threads(self) -> dict[str, str]:
        """The threads of scheduled runs: Discord thread id -> Clara conversation."""
        found = self._state().get("threads")
        return found if isinstance(found, dict) else {}

    def remember_thread(self, thread_id: int, conversation: str) -> None:
        kept = {key: value for key, value in self.threads().items() if value != conversation}
        kept[str(thread_id)] = conversation
        self._save(threads=dict(list(kept.items())[-THREADS_KEPT:]))

    def forget_thread(self, thread_id: int) -> None:
        self._save(threads={key: value for key, value in self.threads().items() if key != str(thread_id)})

    def thread_of(self, conversation: str | None) -> int | None:
        return (
            next((int(key) for key, value in self.threads().items() if value == conversation), None)
            if conversation
            else None
        )

    def alert_messages(self) -> dict[str, list[list[int]]]:
        """The messages posted for the alerts that last: alert key -> [[channel id, message id], ...]."""
        found = self._state().get("alerts")
        return found if isinstance(found, dict) else {}

    def remember_alert(self, key: str, messages: list[discord.Message]) -> None:
        kept = self.alert_messages()
        ours = [[message.channel.id, message.id] for message in messages]
        kept[key] = [*kept.pop(key, []), *ours][-ALERT_MESSAGES_KEPT:]  # popped first: a repeated key is the newest
        self._save(alerts=dict(list(kept.items())[-ALERTS_KEPT:]))

    def channel_by_id(self, channel_id: int) -> discord.TextChannel | None:
        return next((channel for channel in self.channels.values() if channel.id == channel_id), None)

    def undeleted_alerts(self) -> list[list[int]]:
        """The messages of ended alerts that Discord has not let the bot delete yet: [[channel id, message id], ...]."""
        found = self._state().get("alerts_undeleted")
        return found if isinstance(found, list) else []

    async def forget_alert(self, key: str) -> None:
        """The problem is over: its messages leave #alerts (or wherever the routes put them). Clara says it once, so
        they are written down as "to delete" before the first try, and each pass of `tidy` tries again the ones Discord
        refused (an outage, a rate limit)."""
        kept = self.alert_messages()
        messages = kept.pop(key, None)
        if messages is None:
            return
        self._save(alerts=kept, alerts_undeleted=[*self.undeleted_alerts(), *messages][-UNDELETED_KEPT:])
        await self.delete_undeleted_alerts()

    async def delete_undeleted_alerts(self) -> int:
        """Delete the messages of ended alerts that are still there. A channel the bot no longer knows (the routes
        changed) counts as done. Returns how many are gone."""
        gone: list[list[int]] = []
        for pair in self.undeleted_alerts():
            channel = self.channel_by_id(pair[0])
            if channel is None or await self.delete_own(channel.get_partial_message(pair[1])):
                gone.append(pair)
        if gone:  # read again: another alert may have ended while the deletes were awaited
            self._save(alerts_undeleted=[pair for pair in self.undeleted_alerts() if pair not in gone])
        return len(gone)

    async def delete_own(self, message: discord.Message | discord.PartialMessage) -> bool:
        """Delete one of the bot's own messages (no right needed). True when it is gone, also when it was already."""
        try:
            await message.delete()
        except discord.NotFound:
            return True
        except discord.HTTPException as error:
            log.warning("cannot delete message %s: %s", message.id, error)
            return False
        return True

    def bot_forum(self, key: str) -> discord.ForumChannel | None:
        place = self.mirror.places.get(key)
        channel = self.get_channel(place["forum"]) if place else None
        return channel if isinstance(channel, discord.ForumChannel) else None

    async def resolve_channels(self) -> None:
        """Find the four channels by id. A missing one is refused: there is no direct-message fallback."""
        wrong = []
        for name, channel_id in self.settings.channels.items():
            try:
                channel = await self.fetch_channel(channel_id)
            except (discord.NotFound, discord.Forbidden):
                wrong.append(f"#{name} ({channel_id}) does not exist, or the bot cannot see it")
                continue
            if not isinstance(channel, discord.TextChannel):
                wrong.append(f"#{name} ({channel_id}) is not a text channel")
                continue
            self.channels[name] = channel
        if wrong:
            raise ChannelError(
                "; ".join(wrong) + ". Check the CLARA_DISCORD_CHANNEL_* ids and that the bot is in the server."
            )
        guilds = {channel.guild.id for channel in self.channels.values()}
        if len(guilds) != 1:
            raise ChannelError("The four channels must all be in one server.")
        self.guild_id = guilds.pop()

    def lacking_rights(self) -> dict[str, tuple[str, list[str]]]:
        """For each channel the bot can look at: its name in Discord and the rights it lacks there."""
        guild = self.get_guild(self.guild_id) if self.guild_id else None
        if guild is None:
            return {}
        found: dict[str, tuple[str, list[str]]] = {}
        for name, channel in self.channels.items():
            live = self.get_channel(channel.id)
            if live is None:
                continue
            allowed = live.permissions_for(guild.me)
            wanted = ("view_channel", "send_messages", "attach_files")
            if name != "general":  # tidy reads these channels' history to delete what no longer helps
                wanted += ("read_message_history",)
            if name == "general":  # a run's thread, opened and then removed
                wanted += ("create_public_threads", "send_messages_in_threads", "manage_threads")
            found[name] = (live.name, [right for right in wanted if not getattr(allowed, right)])
        return found

    def can_read_history(self, name: str) -> bool:
        """False when the bot lacks Read Message History in a channel: Discord then answers with no message at all, not
        with an error, so a list that comes back empty would be taken for a channel with nothing to clean."""
        return "read_message_history" not in self.lacking_rights().get(name, ("", []))[1]

    def check_permissions(self) -> None:
        for name, (_, lacking) in self.lacking_rights().items():
            if lacking:
                log.warning("in #%s the bot lacks: %s", name, ", ".join(lacking))

    # ------------------------------------------------------------------
    # Life
    # ------------------------------------------------------------------
    async def setup_hook(self) -> None:
        await self.resolve_channels()
        with contextlib.suppress(NotImplementedError, RuntimeError):  # SIGTERM (the server stopping us) closes cleanly
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(self.close()))
        self.add_dynamic_items(ApprovalButton)
        await self.tree.sync()  # the commands are registered here, once: a skill is no command (`/skill` finds it live)
        self._tasks.append(asyncio.create_task(self.relay(), name="relay"))
        self._tasks.append(asyncio.create_task(self.tidy(), name="tidy"))
        self._tasks.append(asyncio.create_task(self.heartbeat(), name="heartbeat"))
        self._tasks.append(asyncio.create_task(self.mirror.run(), name="mirror"))
        self._tasks.append(asyncio.create_task(self.mirror.live(), name="mirror-live"))

    async def close(self) -> None:
        if self.is_closed():  # discord.py and the SIGTERM handler may both close: the second one has nothing left to do
            return
        for task in self._tasks:
            task.cancel()
        with contextlib.suppress(ClaraError):
            await self.clara.call("POST", "/v1/clients/heartbeat", json={"state": "disconnected"})
        await self.clara.close()
        await super().close()

    async def on_ready(self) -> None:
        log.info(
            "connected as %s; answering only Discord user %s, in #general (%s) of server %s",
            self.user,
            self.settings.owner_id,
            self.settings.channels["general"],
            self.guild_id,
        )
        self.check_permissions()

    async def beat(self, test: dict | None = None) -> None:
        """One heartbeat. Connected, it says who the bot is and what it sees in each channel; `test` tells how a test
        message went."""
        ready = self.is_ready() and not self.is_closed()
        body: dict = {"state": "connected" if ready else "disconnected"}
        if ready:
            body["bot"] = str(self.user)
            body["channels"] = {
                name: {"name": found, "missing": lacking} for name, (found, lacking) in self.lacking_rights().items()
            }
            if test is not None:
                body["test"] = test
        try:
            await self.clara.call("POST", "/v1/clients/heartbeat", json=body)
        except ClaraError as error:
            log.warning("heartbeat: %s", error)

    async def heartbeat(self) -> None:
        while True:
            await self.beat()
            await asyncio.sleep(HEARTBEAT)

    # ------------------------------------------------------------------
    # Your messages (#general only)
    # ------------------------------------------------------------------
    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.author.id != self.settings.owner_id:
            return  # every other id is ignored, without a word
        channel = message.channel
        general = self.settings.channels["general"]
        voice = voice_of(message)
        if voice is not None and await self.voice_message(message, voice):
            return
        if isinstance(channel, discord.Thread) and channel.parent_id in self.mirror.forums:
            await self.mirror_message(message)
            return
        if channel.id == general:  # #general is not a chat any more: the conversations are threads in their forums
            await channel.send(
                "Write in the Conversations forum (each conversation is a thread there), or `/new` to start one."
            )
            return
        if isinstance(channel, discord.Thread) and channel.parent_id == general:
            conversation = self.threads().get(str(channel.id))  # a thread of a scheduled run
            if conversation is None:
                return
            files = await self.attachments_of(message)
            if files is None:
                return
            if not message.content.strip() and not files:
                return
            await self.ask(
                channel,
                {
                    "message": message.content,
                    "attachments": files,
                    "timezone": self.settings.timezone,
                    "conversation": conversation,
                },
                remember=False,
            )
        else:
            return  # the other channels, other servers and DMs are not for chatting

    async def voice_limits(self) -> tuple[int, int]:
        """The server's longest audio (bytes, seconds): its runtime settings when the bot's token may read them."""
        try:
            found = {
                item["key"]: item["value"] for item in (await self.clara.call("GET", "/v1/admin/settings"))["settings"]
            }
            return int(found["dictation_max_bytes"]), int(found["dictation_max_seconds"])
        except (ClaraError, KeyError, TypeError, ValueError):
            return VOICE_BYTES, VOICE_SECONDS

    async def voice_message(self, message: discord.Message, voice: discord.Attachment) -> bool:
        """Your voice message in a conversation's thread, dictated into that conversation. False: not a place for it (the
        message is handled as any other). Only you reach this (`on_message` checked), and the audio is never kept."""
        channel = message.channel
        place = self.chat_place(channel)
        if place is None:
            if not (isinstance(channel, discord.Thread) and channel.parent_id in self.mirror.forums):
                return False
            await channel.send("Start the conversation with a written message: voice messages go into one that exists.")
            return True
        conversation, mirrored = place
        max_bytes, max_seconds = await self.voice_limits()
        max_bytes = min(max_bytes, MAX_FILE_BYTES)  # Discord's own limit on what a bot downloads here
        if voice.size > max_bytes or (voice.duration or 0) > max_seconds:
            await channel.send(
                f"⚠️ This voice message is too big or too long ({voice.size // 1000} KB, {voice.duration or 0:.0f} s): "
                f"at most {max_bytes // 1_000_000} MB and {max_seconds} s."
            )
            return True
        try:
            async with channel.typing():
                data = await voice.read()
                answer = await self.clara.call(
                    "POST",
                    "/v1/dictation",
                    params={"client": "discord", "conversation": conversation},
                    content=data,
                    headers={"Content-Type": "audio/ogg"},
                    timeout=httpx.Timeout(10.0, read=VOICE_WAIT),
                )
                del data
        except (ClaraError, discord.HTTPException) as error:
            await channel.send(f"⚠️ {error}"[:LIMIT])
            return True
        text = answer.get("text") or ""
        if not text:
            await channel.send("I heard nothing in that voice message.")
        elif not answer.get("sent"):  # automatic sending is off for this client: nothing goes to Clara
            for part in split_message(f"Transcript, nothing sent: {text}"):
                await channel.send(part)
        else:
            if not mirrored:  # the mirror writes the question in its threads; a run's thread has no mirror
                await channel.send(split_message(f"🎙 {text}")[0])
            turn = str(answer.get("turn") or "") or True
            await self.ask(channel, {"conversation": conversation}, remember=False, mirrored=mirrored, follow=turn)
        return True

    async def attachments_of(self, message: discord.Message) -> list[dict] | None:
        """The files of a message, read, or None when one of them is refused (the refusal is said in the channel)."""
        if len(message.attachments) > MAX_FILES:
            await message.channel.send(f"{MAX_FILES} files at most per message: send the others in another one.")
            return None
        if sum(attachment.size for attachment in message.attachments) > MAX_TOTAL_BYTES:
            await message.channel.send(f"The files of one message may weigh {MAX_TOTAL_BYTES // 1_000_000} MB in all.")
            return None
        files = []
        for attachment in message.attachments:
            if attachment.size > MAX_FILE_BYTES:
                await message.channel.send(f"{attachment.filename} is too big (25 MB at most).")
                return None
            files.append({"name": attachment.filename, "data": base64.b64encode(await attachment.read()).decode()})
        return files

    async def mirror_message(self, message: discord.Message) -> None:
        """What you write in a conversation's thread (or start as a new post of a forum) goes to Clara, in that
        conversation, as the web site would send it. Its answer is written in the thread by the mirror as it comes."""
        channel = message.channel
        key = self.mirror.forums[channel.parent_id]
        conversation = self.mirror.conversation_of(channel.id)
        files = await self.attachments_of(message)
        if files is None or (not message.content.strip() and not files):
            return
        body: dict = {
            "message": message.content,
            "attachments": files,
            "timezone": self.settings.timezone,
            "ref": str(message.id),
        }
        if conversation is None:
            if channel.id != message.id:
                return  # a thread the server does not know: not a conversation
            if key.startswith("project:"):
                body["project"] = int(key.split(":", 1)[1])
            elif key == "incognito":
                body["incognito"] = True
            elif key != "main":
                await channel.send("Automations are Clara's: a new post starts a conversation in Conversations.")
                return
            body["mirror_thread"] = str(channel.id)
        else:
            body["conversation"] = conversation
            if channel.archived and not await self.reopen(conversation, channel):
                return
        await self.ask(channel, body, remember=False, mirrored=True)

    async def reopen(self, conversation: str, thread: discord.Thread) -> bool:
        """A message in an archived thread: Discord reopened the thread, so Clara follows when the archive came from
        Discord (its idle week); one the web site made stays archived, and the message is said to be refused."""
        try:
            info = await self.clara.call("GET", f"/v1/conversations/{conversation}")
        except ClaraError as error:
            await thread.send(f"⚠️ {error}")
            return False
        if not info.get("archived"):  # Clara does not have it archived: Discord's state is the one that was wrong
            return True
        if info.get("archived_by") == "discord":
            await self.clara.call("PATCH", f"/v1/conversations/{conversation}", json={"archived": False})
            return True
        await thread.edit(archived=True)
        await thread.send("This conversation is archived: unarchive it on the web site to write in it.")
        return False

    async def ask(
        self,
        channel: discord.abc.Messageable,
        body: dict,
        remember: bool = True,
        mirrored: bool = False,
        follow: bool | str = False,
    ) -> None:
        """Send a message to Clara. `remember`: the conversation becomes the current one (not for a check-in thread, which
        has its own). `mirrored`: the answer is written by the mirror as it comes (text and files), so only approvals and
        failures are said here. `follow`: the run of `body["conversation"]` is already going (a dictation started it): follow it
        instead of sending `body` (a string: the id of its turn, which may wait behind another)."""
        reply = ""
        done: dict = {}
        presented: list[str] = []  # the files Clara handed over: a line each under her answer
        conversation = body.get("conversation")
        if conversation:
            self.answering.add(conversation)
        notice: discord.Message | None = None  # the line this answer put in the channel, gone when its wait is over
        try:
            async with channel.typing():
                stream = (
                    self.clara.stream("GET", f"/v1/conversations/{conversation}/run" + (f"?turn={follow}" if isinstance(follow, str) else ""))
                    if follow
                    # keep_running: the turn is a run, which the web page follows while the mirror writes it here
                    else self.clara.stream("POST", "/v1/chat/stream", {**body, "keep_running": True})
                )
                async for event in stream:
                    kind = event["type"]
                    if kind == "turn" and event.get("conversation") and remember:
                        self.set_conversation(event["conversation"])
                    elif kind == "approval":
                        if await self.show_approval(event["approval"]):
                            await channel.send(
                                f"🔐 Waiting for your answer in <#{self.settings.channels['approval']}>."
                            )
                    elif kind == "waiting_elsewhere":
                        if event["on"] and channel.id not in self.elsewhere:  # one line, however many messages wait
                            self.elsewhere.add(channel.id)
                            notice = await channel.send(WAITING_ELSEWHERE)
                        elif not event["on"] and notice is not None:
                            await self.delete_own(notice)
                            self.elsewhere.discard(channel.id)
                            notice = None
                    elif kind == "present":
                        ref = event.get("ref") or event.get("path")
                        if ref and ref not in presented:
                            presented.append(ref)
                    elif kind == "done":
                        done = event
                        reply = event.get("reply") or ""
                    elif kind == "error":
                        reply = f"⚠️ {event['message']}"
        except ClaraError as error:
            if error.status == 404 and "conversation" in str(error).lower() and remember:
                self.set_conversation(None)
            reply = f"⚠️ {error}"
            if follow and error.status == 404:  # the run ended before the bot came: the mirror has written its answer
                reply = "" if mirrored else "⚠️ The answer was finished before I could follow it: read it in Clara."
        finally:
            self.answering.discard(conversation)
            if notice is not None:
                self.elsewhere.discard(channel.id)
                await self.delete_own(notice)
        if mirrored and reply.startswith("⚠️"):
            await channel.send(reply[:LIMIT])
        elif not mirrored:
            lines = "".join(f"\n📎 {path}" for path in presented)
            for part in split_message((reply or ("" if presented else "(no answer)")) + lines):
                await channel.send(part)
            for card in done.get("files", []):
                try:
                    data = await self.clara.file(card["path"])
                    await channel.send(file=discord.File(io.BytesIO(data), filename=card["path"].rsplit("/", 1)[-1]))
                except (ClaraError, discord.HTTPException) as error:
                    log.warning("cannot send %s: %s", card.get("path"), error)
        if conversation in self.finished:  # the recap was written during this answer: now the thread can go
            await self.close_ask(self.finished.pop(conversation))

    # ------------------------------------------------------------------
    # What Discord changes by itself: archived, edited, deleted
    # ------------------------------------------------------------------
    async def on_thread_update(self, before: discord.Thread, after: discord.Thread) -> None:
        await self.mirror.thread_changed(before, after)

    async def on_thread_delete(self, thread: discord.Thread) -> None:
        await self.mirror.thread_deleted(thread)

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        await self.mirror.forum_deleted(channel)

    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        """Your message in a conversation's thread was edited: the server asks Clara again, when it is your last question."""
        data = payload.data
        if str(data.get("author", {}).get("id", "")) != str(self.settings.owner_id) or "content" not in data:
            return
        channel = self.get_channel(payload.channel_id)
        if not isinstance(channel, discord.Thread) or channel.parent_id not in self.mirror.forums:
            return
        try:
            await self.clara.call(
                "POST",
                "/v1/discord/event",
                json={"kind": "edit", "message": str(payload.message_id), "text": data["content"][:2000]},
            )
        except ClaraError as error:
            await channel.send(f"⚠️ {error}")

    def is_you(self, interaction: discord.Interaction) -> bool:
        """You, in your server: the one check of every command and of the autocomplete."""
        return interaction.user.id == self.settings.owner_id and interaction.guild_id == self.guild_id

    def chat_place(self, channel) -> tuple[str, bool] | None:
        """Where a message to Clara is taken from this channel, as `on_message` decides it: (the conversation, whether
        the mirror writes the answer in the thread), or None when a message there would not be taken."""
        if not isinstance(channel, discord.Thread):
            return None
        if channel.parent_id in self.mirror.forums:
            found = self.mirror.conversation_of(channel.id)
            return (found, True) if found else None
        found = self.threads().get(str(channel.id)) if channel.parent_id == self.settings.channels["general"] else None
        return (found, False) if found else None


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s", stream=sys.stderr)
    try:
        settings = Settings.load()
    except (SettingsError, ValueError) as error:
        log.error("%s", error)
        return EXIT_SETTINGS
    settings.state_file.parent.mkdir(parents=True, exist_ok=True)
    lock = open(settings.state_file.with_suffix(".lock"), "w")  # held until the process ends
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        log.error(
            "another clara-discord already runs with the state file %s: two bots would answer twice",
            settings.state_file,
        )
        return EXIT_RUNNING
    bot = ClaraBot(settings)
    try:
        bot.run(settings.discord_token, log_handler=None)
    except ChannelError as error:
        log.error("%s", error)
        return EXIT_SETTINGS
    except discord.LoginFailure:
        log.error("Discord refused the bot token (discord-token).")
        return EXIT_SETTINGS
    except discord.PrivilegedIntentsRequired:
        log.error("Turn on 'Message Content Intent' for the bot in the Discord developer portal (Bot page).")
        return EXIT_SETTINGS
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
