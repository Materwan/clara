"""Tables written twice (in the server and in a client, or in two places of the server): each test keeps one pair in step,
as the island's shortcut and `sendsTokenInClear` twins are kept (coucou, tests/shortcuts.test.mjs)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import get_args

import pytest

from clara.api.admin import NewToken
from clara.auth.tokens import CLIENTS
from clara.connectors.forms import CLIENTS as FORM_CLIENTS
from clara.events.store import TARGETS
from clara.gate.approvals import ANSWERS
from clara.mirror.text import LABELS

ROOT = Path(__file__).resolve().parent.parent
COUCOU = Path.home() / "coucou"  # the island and phone repository, when it is checked out beside Clara (not in CI)


def web_notes() -> set[str]:
    source = (ROOT / "web" / "src" / "lib" / "tools.ts").read_text(encoding="utf-8")
    table = source.split("const NOTES", 1)[1].split("\n};", 1)[0]
    return set(re.findall(r"^  (\w+): \[", table, re.M))


def test_the_mirror_labels_name_every_tool_and_only_tools(everything):
    names = set(everything.toolbox.names)
    assert sorted(names - LABELS.keys()) == [], "mirror/text.py LABELS lacks these tools"
    assert sorted(LABELS.keys() - names) == [], "mirror/text.py LABELS names tools that do not exist"


def test_the_web_notes_name_every_tool_and_only_tools(everything):
    names, notes = set(everything.toolbox.names), web_notes()
    assert len(notes) > 50  # the table was found and read
    assert sorted(names - notes) == [], "web/src/lib/tools.ts NOTES lacks these tools"
    assert sorted(notes - names) == [], "web/src/lib/tools.ts NOTES names tools that do not exist"


def test_the_client_names_follow_the_tokens():
    assert TARGETS == CLIENTS  # events/store.py: who an event is for
    assert get_args(NewToken.model_fields["client"].annotation) == CLIENTS  # api/admin.py: a new token's client
    assert set(FORM_CLIENTS) <= set(CLIENTS)  # connectors/forms.py: the clients that show a form
    # dictation/clients.py is a different set on purpose (the island and the phone dictate; the console does not)


@pytest.mark.skipif(not COUCOU.is_dir(), reason="the coucou repository (island) is not checked out here")
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="ITS-2: the island still sends allow_always / refuse_always, left for a coucou session")
def test_the_island_sends_only_answers_the_server_accepts():
    ts = (COUCOU / "src" / "source" / "clara-map.ts").read_text(encoding="utf-8")
    rust = (COUCOU / "src-tauri" / "src" / "link.rs").read_text(encoding="utf-8")
    sent = set(re.findall(r'"(\w+)"', re.search(r"export const ANSWERS = \{(.*?)\}", ts).group(1)))
    allowed = set(re.findall(r'"(\w+)"', re.search(r"const ANSWERS: \[&str; \d+\] = \[(.*?)\];", rust).group(1)))
    assert sent and allowed  # both tables were found and read
    assert sent <= set(ANSWERS), f"clara-map.ts ANSWERS sends {sorted(sent - set(ANSWERS))}"
    assert allowed <= set(ANSWERS), f"link.rs ANSWERS lets through {sorted(allowed - set(ANSWERS))}"
