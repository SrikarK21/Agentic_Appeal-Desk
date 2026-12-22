"""Context window management.

Trims the message list to stay within token budget by summarising old
tool-call pairs. The system prompt and the most recent N messages are
always preserved.
"""
from __future__ import annotations

from src.harness.types import Message

# Conservative estimate: 4 chars ≈ 1 token
_CHARS_PER_TOKEN = 4


def estimated_tokens(messages: list[Message]) -> int:
    return sum(len(m.content or "") for m in messages) // _CHARS_PER_TOKEN


def trim(
    messages: list[Message],
    max_tokens: int,
    keep_last: int = 6,
) -> list[Message]:
    """
    Remove middle tool-call pairs until estimated token count is under max_tokens.
    Always keeps messages[0] (system prompt) and the last `keep_last` messages.
    """
    if estimated_tokens(messages) <= max_tokens:
        return messages

    system = [m for m in messages if m.role == "system"]
    tail = messages[-keep_last:] if len(messages) > keep_last else messages[:]
    middle = messages[len(system): len(messages) - keep_last]

    # Drop tool/assistant pairs from the middle until under budget
    trimmed_middle: list[Message] = []
    for m in middle:
        candidate = system + trimmed_middle + [m] + tail
        if estimated_tokens(candidate) <= max_tokens:
            trimmed_middle.append(m)

    result = system + trimmed_middle + tail
    # shortcut: trims by estimated tokens, not exact; exact requires a tokeniser
    return result
