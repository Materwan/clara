"""Events from Clara: the relay, what each one posts, and keeping the channels to what still helps."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from datetime import UTC, datetime

import discord

from clara.events.routing import category_of, channel_of
from clara.timeutil import parse_iso

from .api import ClaraError
from .mirror import temporary
from .text import split_message

log = logging.getLogger("clara_discord")

TEST_MAX_AGE = 120.0  # a test message older than this (the bot was away) is dropped: it would only confuse
STARTED_MAX_AGE = 900.0  # so is the notice that a run began, when the bot was away longer than this
STARTED_SOURCE = "automations"  # the source the server gives that notice
THREAD_WAIT = 10.0  # seconds a line for a run's forum thread waits for the thread to be made
RETRY = (2, 5, 15, 30, 60)
GIVE_UP = 3  # refusals of one event before it is dropped, so that it cannot hold back all the later ones
TIDY_EVERY = 3600.0  # seconds between two passes that clean #approval and #notification
NOTIFICATION_RECENT = 200  # messages of #notification read in a pass, after the first one that reads them all
LISTING_LIMIT = 30.0  # seconds the first reading of #alerts may take: the relay waits for it
THREAD_RECHECK = 6 * 3600.0  # seconds a forum thread found alive is not asked about again
STARTED_LINK = re.compile(r"\n🔗 https://(?:[a-z]+\.)?discord(?:app)?\.com/channels/(\d+)/(\d+)\s*$")
THREAD_ARCHIVE_MINUTES = 1440
ICONS = {"reminder": "⏰", "notification": "🔔", "task": "📋", "schedule": "🗓", "alert": "⚠️", "update": "⬆️"}
CHOICES = ("general", "notification", "alerts")  # the channels the server may send an event to (or "off")
TEST_SOURCE = "discord-test"
TAINTED_MARK = "⚠️ *Written after reading outside content.*"


def default_channel(event: dict) -> str | None:
    """The channel of an event when the server does not name one: the default of its category."""
    category = category_of(str(event.get("type")), str(event.get("source") or ""), event.get("payload") or {})
    return None if category is None else channel_of(category, {})


class Delivery:
    """The part of `ClaraBot` that receives Clara's events and tidies what they posted."""

    # ------------------------------------------------------------------
    # Events from Clara
    # ------------------------------------------------------------------
    async def relay(self) -> None:
        failures = 0
        undelivered = False  # the last stream ended on an event Discord did not take: the wait goes on growing
        await self.wait_until_ready()
        await self.listed.wait()
        while not self.is_closed():
            try:
                async for event in self.clara.stream("GET", "/v1/events/stream?ack=client", read=60.0):
                    if not undelivered:
                        failures = 0
                    if event.get("id") is None:  # the server's state: nothing to acknowledge
                        await self.deliver(event)
                        continue
                    undelivered = True
                    await self.receive(event)
                    undelivered, failures = False, 0
            except ClaraError as error:
                if error.status in (401, 403):
                    log.error("Clara refuses the bot's token (%s): no events on Discord", error)
                    return
                log.info("event stream: %s", error)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("event stream failed")
            await asyncio.sleep(RETRY[min(failures, len(RETRY) - 1)])
            failures += 1

    async def receive(self, event: dict) -> None:
        """Deliver a stored event, then acknowledge it. A failure before that brings it again: better twice than never."""
        try:
            await self.deliver(event)
        except Exception as error:
            if temporary(error):
                raise
            seen, times = self.refused
            self.refused = (event["id"], times + 1 if seen == event["id"] else 1)
            if self.refused[1] < GIVE_UP:
                raise
            log.exception("event %s is given up after %s refusals", event["id"], GIVE_UP)
        await self.clara.call("POST", "/v1/events/ack", json={"id": event["id"]})

    async def deliver(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "server":
            log.info("Clara: %s", event.get("state") or event.get("payload", {}).get("state"))
            return
        if kind == "approval":
            await self.show_approval(event["payload"]["approval"], retry=True)
            return
        if kind == "approval_resolved":
            approval = event["payload"]["approval"]
            message = self.asked.pop(approval["id"], None)
            if message is not None:  # #approval holds only what waits for you: settled or expired, it goes
                await self.delete_own(message)
            return
        if kind == "alert_resolved":
            await self.forget_alert(str((event.get("payload") or {}).get("key") or ""))
            return
        if kind == "ask":
            await self.deliver_ask(event)
            return
        if event.get("source") == TEST_SOURCE:
            await self.deliver_test(event)
            return
        if event.get("source") == STARTED_SOURCE:
            await self.deliver_started(event)
            return
        icon = ICONS.get(str(kind))
        told = event.get("channel")
        route = told if told in (*CHOICES, "off") else default_channel(event)  # the server's word, else its default
        if icon is None or route is None or route == "off":
            return
        title = event.get("title") or ""
        text = (
            f"{icon} **{title}**\n{event.get('text', '')}"
            if title and kind != "reminder"
            else f"{icon} {event.get('text', '')}"
        )
        if (event.get("payload") or {}).get("tainted"):  # before her words, so that they cannot push it away
            head, _, body = text.partition("\n")
            text = f"{head}\n{TAINTED_MARK}\n{body}" if body else f"{TAINTED_MARK}\n{head}"
        key = (event.get("payload") or {}).get("key")
        sent: list[discord.Message] = []
        try:
            for part in split_message(text):
                sent.append(await self.channels[route].send(part))
        finally:  # a part that fails must not hide the ones already posted
            if kind == "alert" and key and sent:  # `alert_resolved` finds them by the key
                self.remember_alert(str(key), sent)

    async def deliver_test(self, event: dict) -> None:
        """A test message from the web site: posted in the channel it names, whatever the routes say, then the result is
        reported at once (the page is waiting for it)."""
        channel = self.channels.get(str(event.get("channel")))
        if channel is None:
            return
        try:
            if (datetime.now(UTC) - parse_iso(str(event.get("created_at")))).total_seconds() > TEST_MAX_AGE:
                return
        except ValueError:
            return
        ok, error = True, ""
        try:
            await channel.send(f"🧪 **{event.get('title') or 'Test'}**\n{event.get('text', '')}")
        except discord.HTTPException as problem:
            ok, error = False, problem.text or f"Discord refused ({problem.status})"
        await self.beat(test={"event": int(event.get("id") or 0), "ok": ok, "error": error})

    async def deliver_started(self, event: dict) -> None:
        """A run that lives in a forum thread began: a line with the thread's link, in the channel the server names (off:
        nothing). One the bot was too late for is dropped; one whose thread is not made in time goes without the link."""
        told = event.get("channel")
        route = told if told in (*CHOICES, "off") else default_channel(event)
        if route == "off":
            return
        try:
            if (datetime.now(UTC) - parse_iso(str(event.get("created_at")))).total_seconds() > STARTED_MAX_AGE:
                return
        except ValueError:
            return
        conversation = event.get("conversation") or (event.get("payload") or {}).get("conversation")
        thread = await self.mirror.thread_of(conversation, THREAD_WAIT) if conversation else None
        link = f"\n🔗 {thread.jump_url}" if thread is not None else ""
        await self.channels[route].send(
            f"▶️ **{event.get('title') or 'Clara'}**\n{event.get('text') or 'Started.'}{link}"
        )

    async def deliver_ask(self, event: dict) -> None:
        """What a scheduled run says to you (`ask` events), by stage:

        asked, thread_open   the message in #general, with a thread under it (when the run has the thread pack, or
                             for thread_open); the thread carries your answers to the run's conversation
        said                 the message in #general (in the conversation's thread when it has one); the conversation
                             becomes the current one, so your next message goes to it
        thread_post          a message in that thread       reminder   the same, in the thread when there is one
        finished, closed     the thread is removed (after the answer being written is posted); the run's summary is
        thread_close         not said in #general

        A run that lives in a forum thread (`forum`) has every line but the answer written in that thread: nothing in
        #general, nothing removed. Without its thread (history switched off, the mirror stopped) the line goes where
        it went before, and no thread is opened in #general.
        """
        payload = event.get("payload") or {}
        conversation = payload.get("conversation") or event.get("conversation")
        stage = payload.get("stage")
        # a run that lives in a forum thread has its lines written there, and #general hears nothing
        if payload.get("forum") and conversation:
            thread = await self.mirror.thread_of(conversation, THREAD_WAIT)
            if thread is not None:
                if stage not in ("said", "thread_close"):  # the answer is already there: the mirror wrote it
                    for part in split_message(f"📓 **{event.get('title') or 'Clara'}**\n{event.get('text', '')}"):
                        await thread.send(part)
                return
        if stage in ("finished", "closed", "thread_close") and conversation:
            if conversation in self.answering:
                self.finished[conversation] = event
            else:
                await self.close_ask(event)
            return
        mirrored = self.mirror.threads.get(conversation) if conversation else None
        if mirrored is not None:  # a conversation kept in Discord: what Clara says to you goes in its thread
            thread = await self.mirror.existing_thread(mirrored)
            if thread is not None:
                for part in split_message(f"📓 **{event.get('title') or 'Clara'}**\n{event.get('text', '')}"):
                    await thread.send(part)
                return
        thread_id = self.thread_of(conversation)
        existing = None
        if thread_id is not None:
            with contextlib.suppress(discord.HTTPException):
                existing = await self.fetch_channel(thread_id)  # an archived thread comes back when written to
        target: discord.abc.Messageable = existing or self.channels["general"]
        title = event.get("title") or "Clara"
        first = None
        for part in split_message(f"📓 **{title}**\n{event.get('text', '')}"):
            sent = await target.send(part)
            first = first or sent
        wants_thread = not payload.get("forum") and (
            stage == "thread_open" or (stage == "asked" and payload.get("thread"))
        )
        if existing is not None or not conversation or first is None:
            return
        if stage in ("reminder", "thread_post"):
            return
        if wants_thread:
            try:
                thread = await first.create_thread(name=title[:100], auto_archive_duration=THREAD_ARCHIVE_MINUTES)
            except (discord.Forbidden, discord.HTTPException) as error:
                log.warning("cannot open the thread (%s): the conversation becomes the current one", error)
            else:
                self.remember_thread(thread.id, conversation)
                return
        if stage in ("asked", "thread_open", "said"):  # no thread: your next message answers it
            self.set_conversation(conversation)
            await self.channels["general"].send(
                "↩️ Réponds ici : cette conversation est maintenant la conversation courante."
            )

    async def close_ask(self, event: dict) -> None:
        """A run ended: remove its thread (archive it if the bot may not delete), and say nothing in #general. The
        conversation stays in Clara; a correction is made there."""
        payload = event.get("payload") or {}
        conversation = payload.get("conversation") or event.get("conversation")
        if self.conversation() == conversation:  # a run that had become the current chat is not any more
            self.set_conversation(None)
        thread_id = self.thread_of(conversation)
        if thread_id is not None and await self.remove_thread(thread_id):
            self.forget_thread(thread_id)

    async def remove_thread(self, thread_id: int) -> bool:
        """True when the thread is gone."""
        try:
            thread = await self.fetch_channel(thread_id)
        except discord.NotFound:
            return True
        except discord.HTTPException as error:
            log.warning("cannot find the check-in thread %s: %s", thread_id, error)
            return False
        try:
            await thread.delete()
            return True
        except discord.NotFound:
            return True
        except discord.HTTPException as error:  # Forbidden: the bot lacks "Manage Threads"
            log.warning("cannot delete the check-in thread (%s): archiving it instead", error)
            with contextlib.suppress(discord.HTTPException):
                await thread.edit(archived=True)
            return False

    # ------------------------------------------------------------------
    # Keeping the channels to what still helps: the bot deletes its own messages, never yours
    # ------------------------------------------------------------------
    async def own_messages(
        self, channel: discord.TextChannel, limit: int | None, found: list[discord.Message] | None = None
    ) -> list[discord.Message]:
        """The bot's own messages in a channel, newest first (`limit` messages looked at, all of them for None). With
        `found`, they are added to that list as they come, so a reading that is cancelled leaves what it had read."""
        found = [] if found is None else found
        async for message in channel.history(limit=limit):
            if message.author.id == self.user.id:
                found.append(message)
        return found

    async def tidy(self) -> None:
        """At start, then every hour: #approval keeps the requests that wait, #notification loses the lines about a
        thread that is gone. #alerts is cleaned as problems end (`alert_resolved`), and once, here, of its backlog. A
        pass that fails deletes nothing and is tried again at the next one."""
        await self.wait_until_ready()
        backlog: list[discord.Message] | None = None
        complete = False
        try:
            if not self._state().get("alerts_swept") and self.can_read_history("alerts"):  # else at a later start
                backlog = []
                try:  # the relay waits for this: a huge channel or a rate limit must not hold every event back
                    await asyncio.wait_for(self.own_messages(self.channels["alerts"], None, backlog), LISTING_LIMIT)
                    complete = True
                except TimeoutError:
                    log.warning(
                        "reading #alerts takes more than %s s: its newest messages are cleaned now, the rest "
                        "at the next start",
                        LISTING_LIMIT,
                    )
        except Exception:
            log.exception("cannot read #alerts")
            backlog = None
        finally:
            self.listed.set()  # from now on what the relay posts is not part of the list
        if backlog is not None:
            await self.attempt("the #alerts backlog", self.empty_alerts, backlog, complete)
        while not self.is_closed():
            await self.attempt("the alerts that ended", self.delete_undeleted_alerts)
            await self.attempt("#approval", self.sweep_approvals)
            await self.attempt("#notification", self.sweep_notification)
            await asyncio.sleep(TIDY_EVERY)

    async def attempt(self, what: str, work, *args) -> None:
        try:
            removed = await work(*args)
        except asyncio.CancelledError:
            raise
        except (ClaraError, discord.HTTPException) as error:
            log.warning("cleaning %s: %s", what, error)
        except Exception:
            log.exception("cleaning %s failed", what)
        else:
            if removed:
                log.info("cleaned %s: %s message(s) deleted", what, removed)

    async def empty_alerts(self, backlog: list[discord.Message], complete: bool = True) -> int:
        """Once: every alert already in #alerts goes, but the ones remembered by key (their problem lasts, and the key
        is what finds them later). The Admin page keeps the list of the alerts that last. A `backlog` that is only the
        newest part of the channel (`complete` False) is cleaned, and the job is done again at the next start."""
        kept = {message_id for messages in self.alert_messages().values() for _, message_id in messages}
        removed, failed = 0, False
        for message in backlog:
            if message.id in kept:
                continue
            if await self.delete_own(message):
                removed += 1
            else:
                failed = True
        if complete and not failed:  # else it is done again at the next start
            self._save(alerts_swept=True)
        return removed

    async def thread_exists(self, thread_id: int) -> bool | None:
        """True or False when Discord says so; None when it could not (an outage or a refusal: not an answer)."""
        if self.get_channel(thread_id) is not None:
            return True
        seen = self.alive.get(thread_id)
        if seen is not None and time.monotonic() - seen < THREAD_RECHECK:  # not asked about over the network every hour
            return True
        try:
            await self.fetch_channel(thread_id)
        except discord.NotFound:
            self.alive.pop(thread_id, None)
            return False
        except discord.HTTPException as error:
            log.info("cannot tell whether %s exists: %s", thread_id, error)
            return None
        self.alive[thread_id] = time.monotonic()
        return True

    async def sweep_notification(self) -> int:
        """The lines that say a run started, with the link of its forum thread, lose their reason once the thread is
        gone (retention, a deleted conversation or forum). Only a thread Discord says does not exist deletes its line.
        The first pass reads the whole channel, the later ones the newest messages."""
        if not self.can_read_history("notification"):  # the list would be empty, and the first pass would count as done
            return 0
        self.alive = {key: seen for key, seen in self.alive.items() if time.monotonic() - seen < THREAD_RECHECK}
        everything = not self._state().get("notification_swept")
        history = await self.own_messages(self.channels["notification"], None if everything else NOTIFICATION_RECENT)
        known: dict[int, bool | None] = {}
        removed, unsure = 0, False
        for message in history:
            link = STARTED_LINK.search(message.content or "")
            if not (message.content or "").startswith("▶️") or link is None or int(link[1]) != self.guild_id:
                continue
            thread_id = int(link[2])
            if thread_id not in known:
                known[thread_id] = await self.thread_exists(thread_id)
            if known[thread_id] is None:
                unsure = True
            elif known[thread_id] is False and await self.delete_own(message):
                removed += 1
        if everything and not unsure:
            self._save(notification_swept=True)
        return removed
