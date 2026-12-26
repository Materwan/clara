"""Everything the server is made of, built once at start (app.build_services) and shared by the API, the agent and the
tools. The vault, Tailscale, the events door and the Discord bot are None when they are off."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .mirror.service import Mirror
from .ops.discord_report import DiscordReport
from .ops.status import StatusProbe

if TYPE_CHECKING:
    from .agent.goals import Goals
    from .agent.reader import Reader
    from .agent.subagents import SubAgents
    from .agent.turn import Agent
    from .auth import FailureLimiter, Tokens, WebSessions
    from .automations import Automations
    from .automations.sources import EventSources
    from .connectors.feeds import Feeds
    from .connectors.setup import Connectors
    from .connectors.store import Connections
    from .connectors.web import Web
    from .db import Database
    from .dictation import Dictation
    from .events import Events
    from .gate import Approvals, Audit, Gate, Grants, Modes
    from .gate.allowances import Allowances
    from .knowledge.conversation_files import ConversationFiles
    from .knowledge.github_snapshot import GitHub as GitHubSnapshots
    from .knowledge.projects import Projects
    from .knowledge.vault import Vault
    from .llm import Catalog, Providers, Router
    from .memory.conversations import Conversations
    from .memory.facts import Facts
    from .memory.retention import AutomationRetention
    from .ops.alerts import Alerts
    from .ops.backups import Backups
    from .ops.discord_bot import DiscordBot
    from .ops.door import EventsDoor
    from .ops.lifecycle import Lifecycle
    from .ops.logstream import LogHub
    from .ops.tailscale import Tailscale
    from .ops.traffic import TrafficLog
    from .ops.updater import Updater
    from .ops.upkeep import Upkeep
    from .ops.usage import UsageLog
    from .packs.plan import Plans
    from .packs.registry import Packs
    from .panel.asks import Questions
    from .panel.quizzes import Quizzes
    from .runtime import RuntimeSettings
    from .secrets import SecretsStore
    from .settings import Settings
    from .skills import Skills
    from .timekeeping import DeferredCalls, Reminders, Tasks
    from .tools.base import Tool, Toolbox
    from .tools.folder_tools import FolderGrants
    from .workspace.provenance import Provenance
    from .workspace.sandbox import Sandbox
    from .workspace.store import Workspace


@dataclass
class Services:
    settings: Settings
    db: Database
    runtime: RuntimeSettings
    secrets: SecretsStore
    tokens: Tokens
    web_sessions: WebSessions
    limiter: FailureLimiter
    events: Events
    alerts: Alerts
    traffic: TrafficLog
    logs: LogHub
    usage: UsageLog
    facts: Facts
    conversations: Conversations
    conversation_files: ConversationFiles
    projects: Projects
    reminders: Reminders
    tasks: Tasks
    automations: Automations
    event_sources: EventSources
    skills: Skills
    goals: Goals
    plans: Plans
    deferred: DeferredCalls
    gate: Gate
    modes: Modes
    audit: Audit
    approvals: Approvals
    grants: Grants
    questions: Questions
    quizzes: Quizzes
    providers: Providers
    catalog: Catalog
    router: Router
    allowances: Allowances
    folders: FolderGrants
    retention: AutomationRetention = None  # type: ignore[assignment]
    toolbox: Toolbox = None  # type: ignore[assignment]
    agent: Agent = None  # type: ignore[assignment]
    reader: Reader = None  # type: ignore[assignment]
    subagents: SubAgents = None  # type: ignore[assignment]
    lifecycle: Lifecycle = None  # type: ignore[assignment]
    # Set by app.extend before anything runs: None only between build_services and it (as toolbox and agent above).
    workspace: Workspace = None  # type: ignore[assignment]
    provenance: Provenance = None  # type: ignore[assignment]
    sandbox: Sandbox = None  # type: ignore[assignment]
    vault: Vault | None = None
    packs: Packs = None  # type: ignore[assignment]
    web: Web = None  # type: ignore[assignment]
    feeds: Feeds = None  # type: ignore[assignment]
    connectors: Connectors = None  # type: ignore[assignment]
    connections: Connections = None  # type: ignore[assignment]
    github_snapshots: GitHubSnapshots = None  # type: ignore[assignment]
    tailscale: Tailscale | None = None
    events_door: EventsDoor | None = None  # listener for events from the internet (ops/door.py): CLARA_EVENTS=on
    backups: Backups = None  # type: ignore[assignment]
    dictation: Dictation = None  # type: ignore[assignment]  # the audio transcriber (dictation/__init__.py)
    updater: Updater = None  # type: ignore[assignment]
    discord: DiscordBot | None = None
    monitors: Upkeep | None = None
    clients: dict[str, float] = field(default_factory=dict)  # client heartbeats: name -> monotonic time
    discord_report: DiscordReport = field(default_factory=DiscordReport)  # what the bot's heartbeats said
    # the vault and disk part of the status, read one at a time (ops/status.py)
    status_probe: StatusProbe = field(default_factory=StatusProbe)
    mirror: Mirror | None = None  # the conversations kept in Discord
    catalogue: dict[str, Tool] = field(default_factory=dict)  # every tool there can be, set up or not (their words)
    boot_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started: float = field(default_factory=time.monotonic)

    def due_loops(self) -> list:
        return [
            self.reminders,
            self.tasks,
            self.automations,
            self.deferred,
        ]

    def reminders_firing(self) -> bool:
        return self.reminders.busy_firing or self.tasks.busy_firing
