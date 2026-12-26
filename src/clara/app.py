"""The server: build everything, check everything, then serve on 127.0.0.1 only.

    clara-server              run (systemd starts it through clara-launcher)
    clara-server --check      the start-up checks only (settings, permissions, database, key, default mode), then exit

Start-up, in order: settings (refused when wrong) → file permissions (refused when others can read .env, the data
folder or the key) → the instance lock (one server per data folder) → schema migration (a backup first; a database
newer than this code is refused) → database integrity → the secrets store (a wrong key is refused) → recovery of what a
crash left half done → serve.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import sys
from collections.abc import AsyncIterator

import uvicorn
from fastapi import Depends, FastAPI

from . import __version__
from .agent.goals import RESTARTED, Goals
from .agent.model import ModelRunner
from .agent.prompt import Persona
from .agent.reader import Reader
from .agent.subagents import SubAgents, delegate_tools
from .agent.turn import Agent
from .api import admin as admin_api
from .api import auth as auth_api
from .api import automations as automations_api
from .api import chat as chat_api
from .api import commands as commands_api
from .api import connections as connections_api
from .api import conversations as conversations_api
from .api import dictation as dictation_api
from .api import discord as discord_api
from .api import event_sources as event_sources_api
from .api import events as events_api
from .api import feeds as feeds_api
from .api import forms as forms_api
from .api import gate as gate_api
from .api import goals as goals_api
from .api import memory as memory_api
from .api import models as models_api
from .api import modes as modes_api
from .api import packs as packs_api
from .api import plans as plans_api
from .api import projects as projects_api
from .api import retention as retention_api
from .api import skills as skills_api
from .api import time as time_api
from .api import tools as tools_api
from .api import vault as vault_api
from .api import web as web_api
from .api import workspace as workspace_api
from .api.common import closed_by_default, install_error_handlers
from .api.middleware import AuthMiddleware, BodyLimitMiddleware, SecurityHeadersMiddleware, TrafficMiddleware
from .auth import FailureLimiter, Tokens, WebSessions
from .automations import Automations
from .automations.setup import install as automations_install
from .automations.sources import EventSources
from .connectors import setup as connectors_setup
from .connectors.mail_tools import mail_tools
from .connectors.school_tools import school_tools
from .connectors.tools import drive_tools, github_tools, web_tools
from .db import AlreadyRunning, Database, InstanceLock, SchemaTooNew, migrate
from .dictation import setup as dictation_setup
from .events import Events
from .folders.tools import FolderGrants, folder_tools
from .gate import Approvals, Audit, DefaultModeError, Gate, Grants, Modes
from .gate.allowances import Allowances
from .gate.approvals import BOOKED_TURN
from .gate.modes import load_default
from .knowledge import vault as vault_setup
from .knowledge.conversation_files import ConversationFiles
from .knowledge.github_snapshot import GitHub as GitHubSnapshots
from .knowledge.projects import Projects
from .knowledge.tools import knowledge_tools
from .knowledge.vault.tools import vault_tools
from .llm import Catalog, NoModel, Providers, Router
from .memory.conversations import Conversations
from .memory.facts import Facts
from .memory.retention import AutomationRetention
from .memory.tools import memory_tools
from .mirror.service import Mirror
from .mirror.tools import can_say, discord_tools
from .ops import setup as ops_setup
from .ops.alerts import Alerts
from .ops.door import DoorError
from .ops.lifecycle import Lifecycle
from .ops.logstream import LogHub
from .ops.private import check_private, harden_tree, private_dir
from .ops.systemd import notify
from .ops.tailscale import FunnelOn, check_funnel_now, door_of
from .ops.traffic import TrafficLog
from .ops.upkeep import Upkeep
from .ops.usage import UsageLog
from .packs import install as packs_install
from .packs.automations import automation_tools
from .packs.daily_note import seed as seed_daily_note
from .packs.deferred import deferred_tools
from .packs.feeds import feed_tools
from .packs.loader import install as loader_install
from .packs.loader import loader_tools
from .packs.plan import Plans, plan_tools
from .packs.registry import TOOLS_OF
from .packs.tools import pack_tools
from .panel.asks import Questions
from .panel.quizzes import Quizzes
from .runtime import RuntimeSettings
from .secrets import SecretError, SecretsStore, load_key_material
from .services import Services
from .settings import Settings, SettingsError, load_settings
from .skills import Skills
from .skills.tools import offered as skill_offered
from .skills.tools import skill_tools
from .timekeeping import DeferredCall, DeferredCalls, Reminders, Tasks
from .timekeeping.clara_jobs import ClaraJobs
from .timekeeping.dueloop import late_alert
from .timekeeping.tools import time_tools
from .timeutil import parse_iso, zone
from .tools.base import Tool, Toolbox, ToolContext, TurnState
from .workspace import setup as workspace_setup
from .workspace.tools import workspace_tools

log = logging.getLogger("clara")

RESTORE_DRILL = "Monthly check: run `clara restore --verify` on the newest backup (see docs/OPERATIONS.md)."


class StartError(RuntimeError):
    """Clara cannot start: the message says why and what to do."""


# ----------------------------------------------------------------------
# Building
# ----------------------------------------------------------------------
def open_database(settings: Settings) -> Database:
    try:
        before, after, backup = migrate(settings.database, settings.backups_dir)
    except SchemaTooNew as error:
        raise StartError(str(error)) from None
    if before != after:
        log.info("database migrated from schema %d to %d%s", before, after, f" (backup: {backup})" if backup else "")
    db = Database(settings.database)
    check = db.value("PRAGMA quick_check", (), "")
    if check != "ok":
        raise StartError(f"The database {settings.database} is damaged ({check}): restore a backup (clara restore).")
    return db


def static_tools() -> list[Tool]:
    """Every tool the server can have, whatever is set up (the vault's are only added with a vault): the names a mode's lines
    may use, and what `clara mode import-legacy` reads the action classes of."""
    return [
        *memory_tools(),
        *time_tools(),
        *knowledge_tools(),
        *discord_tools(),
        *folder_tools(),
        *workspace_tools(),
        *web_tools(),
        *github_tools(),
        *drive_tools(),
        *mail_tools(),
        *school_tools(),
        *vault_tools(),
        *pack_tools(True),
        *loader_tools(),
        *automation_tools(),
        *feed_tools(),
        *deferred_tools(),
        *plan_tools(),
        *delegate_tools(),
        *skill_tools(),
    ]


def build_services(settings: Settings, db: Database, *, provider_factory=None) -> Services:
    runtime = RuntimeSettings(db)
    try:
        secrets = SecretsStore(db, load_key_material(settings.secret_key_file, settings.secret_key))
    except SecretError as error:
        raise StartError(str(error)) from None
    tokens = Tokens(db)
    events = Events(db, settings.events_max_days)
    alerts = Alerts(events)
    debug_until = lambda: parse_iso(runtime.get("debug_until")) if runtime.get("debug_until") else None  # noqa: E731
    traffic = TrafficLog(settings.logs_dir, settings.traffic_log_days, debug_until)
    logs = LogHub()
    traffic.sink = logs.traffic
    providers = Providers(settings, secrets, runtime, provider_factory)
    catalog = Catalog(db, providers)
    audit = Audit(db)
    catalogue = {tool.name: tool for tool in static_tools()}
    static = frozenset(catalogue)
    try:
        default, note, from_file = load_default(settings.default_mode_file, static, TOOLS_OF)
    except DefaultModeError as error:
        raise StartError(str(error)) from None
    if (
        not from_file
    ):  # like the vault's alert at start: it is cleared with `/alerts clear default_mode_file` once the file is there
        alerts.raise_("default_mode_file", "The default mode file is missing", note)
    elif note:
        log.warning("%s", note)
    modes = Modes(db, default, lambda: s.toolbox.names | static, TOOLS_OF)
    home = settings.timezone
    automations = Automations(db, events, home)
    s = Services(
        settings=settings,
        db=db,
        runtime=runtime,
        secrets=secrets,
        tokens=tokens,
        web_sessions=WebSessions(db, tokens),
        limiter=FailureLimiter(),
        events=events,
        alerts=alerts,
        traffic=traffic,
        logs=logs,
        usage=UsageLog(db),
        facts=Facts(db),
        conversations=Conversations(db),
        mirror=Mirror(db, events, {name: tool.label for name, tool in catalogue.items()}),
        catalogue=catalogue,
        conversation_files=ConversationFiles(db),
        projects=Projects(
            db,
            settings.project_max_chars,
            settings.project_max_files,
            settings.project_inline_percent,
            settings.project_inline_tokens,
        ),
        reminders=Reminders(db, events, home),
        tasks=Tasks(db, events, home, max_reminders=settings.task_max_reminders),
        automations=automations,
        event_sources=EventSources(db, secrets, automations, audit),
        skills=Skills(db, audit),
        goals=Goals(db),
        plans=Plans(db),
        deferred=DeferredCalls(db, events, home),
        gate=Gate(modes, vault_push=settings.vault_push),
        modes=modes,
        audit=audit,
        approvals=Approvals(db, events, audit, alerts, expire_after=settings.approval_expire),
        grants=Grants(runtime, audit),
        questions=Questions(),
        quizzes=Quizzes(db),
        providers=providers,
        catalog=catalog,
        router=Router(providers, catalog, runtime),
        allowances=Allowances(db),
        folders=FolderGrants(db, runtime),
    )
    s.retention = AutomationRetention(
        db, s.conversations, runtime, answering=lambda conversation_id: s.agent.answering(conversation_id)
    )
    s.github_snapshots = GitHubSnapshots()
    tools = (
        memory_tools()
        + time_tools()
        + knowledge_tools()
        + discord_tools()
        + folder_tools()
        + skill_tools()
        + delegate_tools()
    )
    s.modes.audit = audit
    s.toolbox = Toolbox(tools, s.gate, audit)
    s.automations.projects = s.projects
    s.automations.modes = s.modes
    s.toolbox.approvals = s.approvals
    s.toolbox.grants = s.grants
    s.toolbox.allowances = s.allowances
    s.approvals.allowances = s.allowances
    runner = ModelRunner(
        providers,
        s.usage,
        traffic,
        alerts,
        chat_slots=settings.chat_slots,
        background_slots=settings.background_slots,
        first_token_timeout=settings.first_token_timeout,
        idle_timeout=settings.idle_timeout,
    )
    s.agent = Agent(s, runner, Persona(settings.persona_file))
    s.reader = Reader(s)
    s.subagents = SubAgents(s)
    s.approvals.muted = s.subagents.stopped
    s.agent.tool_conditions["delegate"] = s.subagents.offered
    # only the answer to a message sent during a wait is offered `stop` (Agent._aside)
    s.agent.tool_conditions["stop"] = lambda state: False
    s.agent.tool_conditions["discord_say"] = can_say
    s.agent.tool_conditions["discord_forget"] = lambda state: False  # only an approved request runs it
    s.agent.tool_conditions["skill_run"] = skill_offered(s)
    wire(s)
    s.lifecycle = Lifecycle(s, settings.drain_seconds)
    return s


def wire(s: Services) -> None:
    """Connect the parts that call each other: the clock services and approvals run turns through the agent."""
    jobs = ClaraJobs(s.agent, s.settings.reminder_ai_timeout)
    s.reminders.composer = jobs.announce
    s.tasks.planner = jobs.plan
    s.tasks.follower = jobs.follow
    late = late_alert(s)
    for loop in (s.reminders, s.tasks, s.deferred):
        loop.late = late
        loop.late_after = float(s.settings.late_alert_seconds)
    s.approvals.toolbox = s.toolbox
    s.approvals.followup = s.agent.followup
    s.deferred.runner = lambda call: run_deferred(s, call)
    s.deferred.approvals = s.approvals

    def approved_context(approval) -> ToolContext:
        conversation = s.conversations.get(approval.conversation_id) if approval.conversation_id else None
        state = TurnState(
            turn_id=approval.turn_id or "approval",
            conversation_id=approval.conversation_id or "",
            client="server",
            mode="unattended",
            timezone=approval.timezone or s.settings.timezone,
            project_id=conversation.project_id if conversation else None,
            incognito=bool(conversation and conversation.incognito),
            # the request itself says it came from a local-only run: a conversation that is gone does not lift that
            local_only=bool(conversation and conversation.local_only) or approval.local_only,
            # tainted when asked, or the conversation has read outside content since: the verdicts and the marks of a write say so
            tainted="tainted" in approval.situation
            or bool(conversation and s.agent.starts_tainted(conversation.id)),
        )
        return ToolContext(s, state)

    s.approvals.context_factory = approved_context


async def run_deferred(s: Services, call: DeferredCall) -> tuple[str, str, int | None]:
    """One booked call that is due: the toolbox runs it as the gate decides when nobody is there, in the conditions it was
    booked in (the conversation's time zone, local only, incognito, project). (how it ended, what it says, its request)"""
    state = TurnState(
        turn_id=f"{BOOKED_TURN}{call.id}",
        conversation_id=call.conversation_id or "",
        client="server",
        mode="unattended",
        timezone=call.timezone,
        project_id=call.project_id,
        incognito=call.incognito,
        local_only=call.local_only,
        tainted=call.tainted,
    )
    status, text, request = await s.toolbox.call_booked(call.tool, ToolContext(s, state), call.arguments, call.summary)
    return status, text, request.id if request is not None else None


def recover(s: Services) -> None:
    """What a crash (kill -9, a power cut) left half done is put straight before anything runs."""
    healed = s.conversations.heal_versions()
    paused = s.goals.pause_active(RESTARTED)  # nothing resumes by itself
    closed = s.conversations.close_unanswered()
    failed = s.approvals.recover()
    cut = s.automations.recover()
    booked = s.deferred.recover()
    stopped = s.subagents.recover()
    if paused:
        log.warning("%d goal(s) that were running are paused: the server restarted", paused)
    if healed or closed or failed or cut or booked or stopped:
        log.warning(
            "after an unclean stop: %d question(s) put back, %d unanswered question(s) closed, %d approved action(s) "
            "marked to check, %d automation run(s) put right, %d booked call(s) marked to check, %d sub agent(s) marked failed",
            healed,
            closed,
            failed,
            cut,
            booked,
            stopped,
        )
    if s.workspace is not None:
        s.workspace.recover()


# ----------------------------------------------------------------------
# The web application
# ----------------------------------------------------------------------
def create_app(s: Services) -> FastAPI:
    debug = s.settings.debug

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        s.lifecycle.loop = asyncio.get_running_loop()
        tasks = [asyncio.create_task(loop.run(), name=f"loop-{loop.name}") for loop in s.due_loops()]
        upkeep = Upkeep(s)
        upkeep.start()
        s.monitors = upkeep
        # the events door first: Tailscale publishes it only once it listens
        for part in (s.events_door, s.tailscale, s.backups, s.vault, s.sandbox, s.discord):
            starter = getattr(part, "start", None)
            if starter is not None:
                try:
                    starter()
                except Exception:
                    log.exception("could not start %s", type(part).__name__)
        tasks.append(asyncio.create_task(first_models(s), name="models"))
        s.reminders.ensure_system(RESTORE_DRILL, _first_of_next_month(s), "monthly")
        s.events.publish(
            "server", "Clara is running", f"Clara {__version__}", payload={"state": "running", "boot": s.boot_id}
        )
        write_boot_record(s)
        notify("READY=1")
        try:
            yield
        finally:
            if os.environ.get("CLARA_LAUNCHED") != "1":
                # Not under the launcher: this process is what systemd supervises. Under the launcher it may only be
                # handing over (an update, a restart, a rollback) while the launcher, the unit's main process, goes on:
                # systemd would then call the unit "deactivating" for good and kill it at TimeoutStopSec. When the unit
                # is stopped, systemd knows it already.
                notify("STOPPING=1")
            for task in tasks:
                task.cancel()
            await upkeep.stop()
            # Tailscale first: its Funnel mapping goes before the listener behind it does
            for part in (s.discord, s.tailscale, s.events_door, s.backups, s.vault, s.sandbox, s.updater):
                stopper = getattr(part, "stop", None)
                if stopper is not None:
                    with contextlib.suppress(Exception):
                        result = stopper()
                        if asyncio.iscoroutine(result):
                            await result
            await s.subagents.close()  # no follow-up of a sub agent's report starts now
            await s.agent.runs.cancel_all("the server stopped")  # saved as interrupted, before the database closes
            await s.deferred.close()
            await s.approvals.close()
            await s.agent.drain_background()
            await s.providers.aclose()
            s.traffic.flush()

    app = FastAPI(
        title="Clara",
        dependencies=[Depends(closed_by_default)],
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if debug else None,
        redoc_url=None,
        openapi_url="/openapi.json" if debug else None,
    )
    app.state.services = s
    install_error_handlers(app)
    for router in (
        auth_api.router,
        chat_api.router,
        commands_api.router,
        conversations_api.router,
        goals_api.router,
        plans_api.router,
        forms_api.router,
        forms_api.questions_router,
        memory_api.router,
        time_api.router,
        events_api.router,
        projects_api.router,
        gate_api.router,
        modes_api.router,
        models_api.router,
        admin_api.router,
        event_sources_api.router,  # after events_api: `POST /v1/events/ack` is matched first
    ):
        app.include_router(router)
    app.include_router(workspace_api.router)
    app.include_router(automations_api.router)
    app.include_router(retention_api.router)
    app.include_router(skills_api.router)
    app.include_router(connections_api.router)
    app.include_router(feeds_api.router)
    app.include_router(vault_api.router)
    app.include_router(packs_api.router)
    app.include_router(tools_api.router)
    app.include_router(discord_api.router)
    app.include_router(dictation_api.router)
    app.include_router(web_api.router)
    # outermost last: security headers → traffic log → body limit → authentication → the routes
    app.add_middleware(AuthMiddleware, services=s)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(TrafficMiddleware, services=s)
    app.add_middleware(SecurityHeadersMiddleware)
    return app


async def first_models(s: Services) -> None:
    """At start: list what the providers offer; with no default model yet, take the first one of a local host."""
    try:
        found = await s.catalog.listing(force=True)
    except Exception:
        log.exception("could not list the models")
        return
    if not s.runtime.get("default_model"):
        local = [info for info in found if info.local and info.listed]
        if local:
            s.runtime.set("default_model", local[0].ref)
            s.catalog.set_shown([local[0].ref], True)
            log.info("no default model was set: using %s (change it with /model)", local[0].ref)
    try:
        s.router.choose()
    except NoModel as error:
        log.warning("%s", error)


def _first_of_next_month(s: Services) -> str:
    from datetime import datetime

    now = datetime.now(zone(s.settings.timezone))
    year, month = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return f"{year:04d}-{month:02d}-01T10:00"


def write_boot_record(s: Services) -> None:
    """For the launcher: this boot is up (it checks the id it gave the process, then /health)."""
    record = s.settings.run_dir / "boot"
    try:
        private_dir(record.parent)
        record.write_text(os.environ.get("CLARA_BOOT_ID", s.boot_id), encoding="utf-8")
    except OSError:
        log.exception("could not write the boot record")


# ----------------------------------------------------------------------
# Running
# ----------------------------------------------------------------------
class ClaraServer(uvicorn.Server):
    """Uvicorn, with signals turned into Clara's own stop: the first SIGTERM or Ctrl+C drains (within the limit), the
    second cuts."""

    lifecycle: Lifecycle

    @contextlib.contextmanager
    def capture_signals(self):
        handled = (signal.SIGINT, signal.SIGTERM)
        original = {sig: signal.signal(sig, self.handle_exit) for sig in handled}
        try:
            yield
        finally:
            for sig, handler in original.items():
                signal.signal(sig, handler)

    def handle_exit(self, sig, frame) -> None:
        self.lifecycle.stop_threadsafe(force=self.lifecycle.stopping)


def prepare(settings: Settings) -> tuple[Database, InstanceLock]:
    if settings.check_permissions:
        problems = check_private(settings.env_file, settings.data_dir, settings.secret_key_file)
        if problems:
            raise StartError("Files that must be private are not:\n" + "\n".join(f"- {p}" for p in problems))
    if settings.tailscale == "serve":
        try:
            check_funnel_now(settings.tailscale_bin, settings.tailscale_port, door_of(settings), settings.port)
        except FunnelOn as error:
            raise StartError(str(error)) from None
    private_dir(settings.data_dir)
    harden_tree(settings.data_dir, skip=(settings.workspace_dir,))
    lock = InstanceLock(settings.lock_file)
    try:
        lock.acquire()
    except AlreadyRunning as error:
        raise StartError(str(error)) from None
    return open_database(settings), lock


def setup_logging(debug: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clara-server", description="Clara's server (listens on 127.0.0.1 only).")
    parser.add_argument("--check", action="store_true", help="run the start-up checks, then exit")
    args = parser.parse_args(argv)
    try:
        settings = load_settings()
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 2
    setup_logging(settings.debug)
    try:
        db, lock = prepare(settings)
    except StartError as error:
        log.error("%s", error)
        return 3
    try:
        services = build_services(settings, db)
    except StartError as error:
        log.error("%s", error)
        db.close()
        lock.release()
        return 3
    if args.check:
        print(f"Clara {__version__}: settings, permissions, database, secrets key and default mode are fine.")
        if "default_mode_file" in services.alerts.active:  # a missing file is not a failure: the built-in copy is used
            print(f"Warning: {services.alerts.active['default_mode_file']}")
        lock.release()
        return 0
    extend(services)
    if services.events_door is not None:
        try:
            services.events_door.bind()  # the port is taken before anything is served: a taken port is a start-up error
        except DoorError as error:
            log.error("%s", error)
            db.close()
            lock.release()
            return 3
    recover(services)
    seed_daily_note(services)
    services.logs.attach()
    app = create_app(services)
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=settings.port,
        log_level="warning",
        proxy_headers=False,
        timeout_graceful_shutdown=3,
        server_header=False,
    )
    server = ClaraServer(config)
    server.lifecycle = services.lifecycle

    def exit_now(code: int) -> None:
        server.should_exit = True

    services.lifecycle.on_exit = exit_now
    log.info("Clara %s listening on http://127.0.0.1:%d", __version__, settings.port)
    try:
        server.run()
    finally:
        if services.events_door is not None and services.events_door.sock is not None:
            services.events_door.sock.close()  # the main server never came up, or it did not stop the door
        services.logs.detach()
        services.traffic.close()
        db.close()
        lock.release()
    return services.lifecycle.exit_code


def extend(s: Services) -> None:
    """The parts that bring their own tools and services: the workspace and its script runner, the web, GitHub and
    Drive."""
    workspace_setup.install(s)
    connectors_setup.install(s)
    vault_setup.install(s)
    packs_install(s)
    loader_install(s)
    automations_install(s)
    dictation_setup.install(s)
    ops_setup.install(s)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
