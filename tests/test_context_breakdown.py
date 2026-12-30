"""What fills the context of the last reply: the split, its rescaling to the provider's total, and the API."""

from clara.agent.estimate import split_context
from clara.skills.parse import read_skill
from conftest import parse_sse

PARTS = {"instructions", "tools", "skills", "summary", "messages"}


def test_the_parts_add_up_to_the_total_and_the_blocks_are_not_counted_twice():
    skills, summary = "## Skills you may run\n- a: b", "## Earlier in this conversation (summary)\nWe spoke."
    system = f"Persona {'x' * 700}\n\n{skills}\n\n{summary}\n"
    messages = [{"role": "system", "content": system}, {"role": "user", "content": "y" * 350}]
    schemas = [{"function": {"name": "t", "description": "z" * 200}}]
    for total in (7, 1000, 12_345):
        parts = split_context(messages, schemas, "reply", total, skills, summary)
        assert set(parts) == PARTS and sum(parts.values()) == total
    big = split_context(messages, schemas, "", 100_000, skills, summary)
    assert big["instructions"] > big["messages"] > big["tools"] > big["summary"] > 0 and big["skills"] > 0
    # a block that is not in the prompt weighs nothing; with nothing to estimate, the total is the messages
    assert split_context(messages, None, "", 100, "absent", "")["skills"] == 0
    assert split_context([], None, "", 5, "", "")["messages"] == 5


async def test_the_api_gives_the_breakdown_of_the_last_reply(client, services):
    services.skills.add(
        read_skill(skill_md="---\nname: weekly\ndescription: Weekly report.\n---\nSECRET INSTRUCTIONS"),
        scope="global", projects=[], replace=False,
    )
    done = parse_sse((await client.post("/v1/chat/stream", json={"message": "hi"})).text)[-1]
    conversation = done["conversation"]
    found = (await client.get(f"/v1/conversations/{conversation}")).json()["context"]
    breakdown = found["breakdown"]
    assert breakdown == done["context"]["breakdown"]
    assert sum(breakdown["parts"].values()) == breakdown["total"] == found["tokens"]
    assert breakdown["parts"]["skills"] > 0 and breakdown["skills"] == ["weekly"] and "skill_run" in breakdown["tools"]
    assert (breakdown["model"], breakdown["changed"]) == ("local:fake", False)
    assert "SECRET" not in str(breakdown) and "Weekly report" not in str(breakdown)

    await client.patch(f"/v1/conversations/{conversation}", json={"model": "local:other"})
    after = (await client.get(f"/v1/conversations/{conversation}")).json()["context"]["breakdown"]
    assert after["changed"] is True and after["model"] == "local:fake"


async def test_a_conversation_with_no_stored_breakdown_says_none(client, services):
    old = services.conversations.create(client="web")
    assert (await client.get(f"/v1/conversations/{old.id}")).json()["context"]["breakdown"] is None
