"""Background work of a turn, and how Clara resumes when it ends (DECISIONS.md, « Background work », 2026-12-01).

A call that starts background work (a request for the person's permission, a sub agent's task) returns at once, and the turn keeps
what it waits for here (`TurnState.background`). One resume for every source:

    the model is busy      what ends is kept, and given to her in one resume before her next model call
    she is idle            her answer ended and something is still waited for: the turn waits, and resumes her as soon as one ends
    nothing is left        the turn ends; an item it gave up on (its deadline passed, or no round was left) ends later in a
                           follow-up turn

A resume is a user row stored `hidden` (migration 0042): Clara reads it, on this turn and the next ones, and no client shows it. Each
source says what it ended with through its `settle`, which the turn runs when it takes the item (it may run the approved action, and
send events). The `waiting` event says what she waits for each time that set changes.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

# (what the item ended with, the lines Clara is told: settle appends hers) -> events for the client
Settle = Callable[[Any, list[str]], AsyncIterator[dict]]


@dataclass
class Waited:
    kind: str  # "approval" or "sub_agent"
    id: str
    future: asyncio.Future  # done when it ended, with what it ended with
    settle: Settle
    deadline: float = (
        math.inf
    )  # loop time after which the turn stops waiting for it (it is still taken if it ends in the turn)
    title: str = ""
    position: int = 0  # a sub agent: which of the turn's sub agents it is (1 for the first started)

    def describe(self) -> dict:
        return {
            "kind": self.kind,
            "id": self.id,
            **({"title": self.title} if self.title else {}),
            **({"position": self.position} if self.position else {}),
        }


@dataclass
class Background:
    items: list[Waited] = field(default_factory=list)
    shown: list[dict] = field(default_factory=list)  # what the last `waiting` event said
    sub_agents: int = 0  # the sub agents' tasks started in the turn: the `total` of « (2 of 3) »
    _grew: asyncio.Future | None = None  # what `next_end` sleeps on besides the items: an item added meanwhile wakes it

    def add(self, item: Waited) -> None:
        if item.kind == "sub_agent":
            self.sub_agents += 1
            item.position = self.sub_agents
        self.items.append(item)
        if self._grew is not None and not self._grew.done():
            self._grew.set_result(None)

    def ended(self) -> list[Waited]:
        """What ended and was not taken yet, in the order it was started; taken now. A cancelled one (the server stops) is dropped."""
        done = [item for item in self.items if item.future.done()]
        self.items = [item for item in self.items if not item.future.done()]
        return [item for item in done if not item.future.cancelled()]

    def ended_any(self) -> bool:
        return any(item.future.done() and not item.future.cancelled() for item in self.items)

    def watched(self) -> list[Waited]:
        """What the turn still waits for: not ended, and within its deadline."""
        now = asyncio.get_running_loop().time()
        return [item for item in self.items if not item.future.done() and item.deadline > now]

    def waiting_event(self) -> dict | None:
        """A `waiting` event when what she waits for changed since the last one."""
        described = [item.describe() | ({"total": self.sub_agents} if item.position else {}) for item in self.watched()]
        if described == self.shown:
            return None
        self.shown = described
        return {"type": "waiting", "items": described}

    async def next_end(self) -> None:
        """Until one item ends or the first deadline of what is watched passes. An item added meanwhile (a `stop` card asked in
        the answer to a message written during the wait) is waited for too."""
        loop = asyncio.get_running_loop()
        while (watched := self.watched()) and not self.ended_any():
            first = min(item.deadline for item in watched)
            timeout = None if first == math.inf else max(0.0, first - loop.time())
            grew = self._grew = loop.create_future()
            try:
                done, _ = await asyncio.wait(
                    {grew, *(item.future for item in self.items)}, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
                )
            finally:
                grew.cancel()
                self._grew = None
            if done != {grew}:  # one ended, or a deadline passed
                return
