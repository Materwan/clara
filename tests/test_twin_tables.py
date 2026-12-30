"""Tables written twice (in the server and in a client, or in two places of the server): each test keeps one pair in step,
as the island's shortcut and `sendsTokenInClear` twins are kept (clara-companion, tests/shortcuts.test.mjs)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from clara.api.admin import NewToken
from clara.auth.tokens import CLIENTS
from clara.events.store import NAMED_TARGETS, TARGETS
from clara.gate.approvals import ANSWERS
from clara.panel.forms import CLIENTS as FORM_CLIENTS

ROOT = Path(__file__).resolve().parent.parent
COMPANION = Path.home() / "clara-companion"  # the island and phone repository, when it is checked out beside Clara (not in CI)


def test_every_tool_declares_its_words(everything):
    tools = {name: everything.toolbox.get(name) for name in everything.toolbox.names}
    assert sorted(set(tools) - set(everything.catalogue)) == [], "app.static_tools() lacks these, so GET /v1/tools does"
    every = {**everything.catalogue, **tools}
    assert sorted(name for name, tool in every.items() if not tool.label) == [], "these tools have no Discord label"
    bare = sorted(name for name, tool in every.items() if len(tool.note) not in (2, 3) or not all(tool.note))
    assert bare == [], "these tools have no web note"


def test_the_client_names_follow_the_tokens():
    assert TARGETS == (*CLIENTS, *NAMED_TARGETS)  # events/store.py: who an event is for, plus tokens named
    assert get_args(NewToken.model_fields["client"].annotation) == CLIENTS  # api/admin.py: a new token's client
    assert set(FORM_CLIENTS) <= set(CLIENTS)  # panel/forms.py: the clients that show a form
    # dictation/clients.py is a different set on purpose (the island and the phone dictate; the console does not)


@pytest.mark.skipif(not COMPANION.is_dir(), reason="the clara-companion repository (island) is not checked out here")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ITS-2: the island still sends allow_always / refuse_always, left for a clara-companion session")
def test_the_island_sends_only_answers_the_server_accepts():
    ts = (COMPANION / "src" / "source" / "clara-map.ts").read_text(encoding="utf-8")
    rust = (COMPANION / "src-tauri" / "src" / "link.rs").read_text(encoding="utf-8")
    sent = set(re.findall(r'"(\w+)"', re.search(r"export const ANSWERS = \{(.*?)\}", ts).group(1)))
    allowed = set(re.findall(r'"(\w+)"', re.search(r"const ANSWERS: \[&str; \d+\] = \[(.*?)\];", rust).group(1)))
    assert sent and allowed  # both tables were found and read
    assert sent <= set(ANSWERS), f"clara-map.ts ANSWERS sends {sorted(sent - set(ANSWERS))}"
    assert allowed <= set(ANSWERS), f"link.rs ANSWERS lets through {sorted(allowed - set(ANSWERS))}"
