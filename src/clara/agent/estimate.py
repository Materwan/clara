"""Token estimates, made locally so they work when a provider reports nothing (or less than it read, when cached)."""

from __future__ import annotations

import json
import math

CHARS_PER_TOKEN = 3.5  # a rough average for mixed prose and code
IMAGE_TOKENS = 1_200  # what a picture counts in a prompt (providers do not say beforehand)


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN) if text else 0


def estimate_stored(content: str, prefix: str = "", tool_calls: list | None = None) -> int:
    calls = json.dumps(tool_calls, ensure_ascii=False, default=str) if tool_calls else ""
    return estimate_tokens(content) + estimate_tokens(prefix) + estimate_tokens(calls)


def estimate_prompt_tokens(messages: list[dict], schemas: list[dict] | None = None) -> int:
    """What a prompt weighs: the text of its messages, their tool calls, their pictures and the tool schemas."""
    total = 0
    for message in messages:
        total += estimate_tokens(message.get("content") or "")
        if message.get("tool_calls"):
            total += estimate_tokens(json.dumps(message["tool_calls"], ensure_ascii=False, default=str))
        total += IMAGE_TOKENS * len(message.get("images") or ())
    if schemas:
        total += estimate_tokens(json.dumps(schemas, ensure_ascii=False, default=str))
    return total


def split_context(
    messages: list[dict], schemas: list[dict] | None, reply: str, total: int, skills: str, summary: str
) -> dict[str, int]:
    """What fills a context of `total` tokens, in five parts that add up to it exactly: each is estimated, then
    rescaled to the total (the provider's count, which gives no parts). `skills` and `summary` are the blocks of the
    system prompt they stand for; the rest of it is the instructions."""
    system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
    counted = {name: block if block and block in system else "" for name, block in (("skills", skills), ("summary", summary))}
    parts = {name: estimate_tokens(block) for name, block in counted.items()}
    parts["tools"] = estimate_prompt_tokens([], schemas)
    parts["instructions"] = max(0, estimate_tokens(system) - parts["skills"] - parts["summary"])
    parts["messages"] = estimate_prompt_tokens(messages[1:] if system else messages) + estimate_tokens(reply)
    estimated = sum(parts.values())
    if not estimated:
        return parts | {"messages": total}
    exact = {name: size * total / estimated for name, size in parts.items()}
    scaled = {name: int(value) for name, value in exact.items()}
    # the tokens lost by rounding down go to the parts that lost the most
    for name in sorted(exact, key=lambda n: exact[n] - scaled[n], reverse=True)[: total - sum(scaled.values())]:
        scaled[name] += 1
    return scaled
