"""The API contract of the web site, the island and the phone: web/sandbox/fixtures/*.json, recorded from the real server by
scripts/sandbox_record.py. The server is recorded again here and the shape of every answer (its keys and the types of its values,
not the values) must be the committed one (web/sandbox/README.md)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from sandbox_record import FIXTURES, SCENARIOS, recording

TYPES = {dict: "object", list: "array", str: "string", int: "number", float: "number", bool: "boolean", type(None): "null"}


def shape(value, path: str = "", found: set[str] | None = None) -> set[str]:
    """`path: type` for everything in an answer. The items of a list share a path; an object that says its `type` (an event)
    keeps its own, so that one kind of event cannot hide another's missing key."""
    found = set() if found is None else found
    if isinstance(value, dict) and isinstance(value.get("type"), str):
        path += f"<{value['type']}>"
    found.add(f"{path}: {TYPES[type(value)]}")
    if isinstance(value, dict):
        for key, item in value.items():
            shape(item, f"{path}.{key}", found)
    elif isinstance(value, list):
        for item in value:
            shape(item, f"{path}[]", found)
    return found


@pytest.mark.parametrize("scenario", SCENARIOS)
async def test_the_answers_keep_their_shape(scenario):
    committed = json.loads((FIXTURES / f"{scenario}.json").read_text(encoding="utf-8"))
    old, new = shape(committed), shape(await recording(scenario))
    if old != new:
        gone = "".join(f"\n  - {line}" for line in sorted(old - new))
        added = "".join(f"\n  + {line}" for line in sorted(new - old))
        pytest.fail(
            f"The server no longer answers as web/sandbox/fixtures/{scenario}.json says (- recorded, + now):{gone}{added}\n"
            "If the change is meant, check that the web site, the island and the phone can read it, then record again with\n"
            f"  uv run python scripts/sandbox_record.py {scenario}\nand check the diff of the fixtures.",
            pytrace=False,
        )


def test_a_changed_answer_is_seen():
    before = shape({"events": [{"type": "token", "text": "a"}]})
    assert shape({"events": [{"type": "token", "text": "b"}]}) == before
    assert shape({"events": [{"type": "token", "text": 1}]}) != before
    assert shape({"events": [{"type": "token"}]}) != before
