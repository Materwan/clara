"""Slow work runs off the event loop (clara.offload), and our own regexes over other people's text stay linear."""

from __future__ import annotations

import asyncio
import threading
import time

from clara import offload
from clara.connectors.moodle import moodle_text
from clara.knowledge.vault.vault import LINK
from clara.workspace.store import Workspace


async def test_the_loop_stays_free_while_the_work_runs():
    released = threading.Event()
    asyncio.get_running_loop().call_later(0.01, released.set)  # runs only if the loop is free
    assert await offload.run(released.wait, 5)


async def test_a_workspace_write_measures_the_tree_off_the_loop(tmp_path, monkeypatch):
    workspace = Workspace(tmp_path / "ws", 1_000_000, 1_000_000)
    workspace.ensure()
    released = threading.Event()
    waited: list[bool] = []

    def slow_size() -> int:
        waited.append(released.wait(5))
        return 0

    monkeypatch.setattr(workspace, "size_bytes", slow_size)
    asyncio.get_running_loop().call_later(0.05, released.set)
    await workspace.write("a.txt", "a", overwrite=False, message="test")
    assert waited == [True]


def test_hostile_text_does_not_take_the_servers_time():
    started = time.monotonic()
    for text in ("[[a" * 30_000, "[[a|" * 30_000, "[[a#" * 30_000):
        LINK.sub("", text)
    moodle_text("<" + " " * 5_000)
    assert time.monotonic() - started < 1
    assert LINK.sub(r"\1", "[[Note#Part [1|see [2]] [[B]]") == "Note B"
