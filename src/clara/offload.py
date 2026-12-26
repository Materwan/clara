"""Slow work (parsing a file or a page, walking a tree) run off the event loop, on a few threads of its own.

A thread cannot be stopped: cancelling the awaiting coroutine leaves `fn` running to its end. Give it work that only reads,
or protect the writes it makes (Vault.move). `fn` may read the database (one connection behind a lock, db/connection.py),
with `all`, `one` and `value`, never a bare `execute`. It does not help a single long C call that keeps the GIL (a
backtracking `re`): such a regex is fixed, or run on RE2.
"""

from __future__ import annotations

import asyncio
import contextvars
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Any

WORKERS = 4
_POOL = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="clara-offload")


async def run[T](fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """`fn(*args, **kwargs)` on the pool, with the caller's context variables."""
    call = partial(contextvars.copy_context().run, fn, *args, **kwargs)
    return await asyncio.get_running_loop().run_in_executor(_POOL, call)
