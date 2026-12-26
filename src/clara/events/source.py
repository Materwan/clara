"""What a source of events (mail, GitHub, a feed, a school site) hands to the automations. Neutral, so that neither side
imports the other."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

STALE_AFTER = timedelta(minutes=15)  # an event found later than this after it happened is a backlog


@dataclass(frozen=True)
class SourceEvent:
    source: str  # mail, github, moodle, auriga, feed
    kind: str  # mail.received, github.pull_request
    key: str  # stable inside the source: gmail:<message id>, owner/repo#12:opened:<time>
    occurred_at: str  # when it happened, ISO UTC (the time a mail was received)
    actor: str = ""  # who caused it (a sender's address, a GitHub login)
    self_caused: bool = False  # caused by Clara's own account: an automation sees it only if it asks to (mail only)
    title: str = ""
    data: dict = field(default_factory=dict)
