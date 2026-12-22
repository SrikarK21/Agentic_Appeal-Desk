"""Context trimming: stays under budget, always preserves system prompt and tail."""
from src.harness.context import estimated_tokens, trim
from src.harness.types import Message


def _msg(role: str, content: str) -> Message:
    return Message(role=role, content=content)


def _system() -> Message:
    return _msg("system", "You are a helpful agent.")


def test_no_trim_when_under_budget():
    msgs = [_system(), _msg("user", "hello"), _msg("assistant", "hi")]
    assert trim(msgs, max_tokens=10_000) == msgs


def test_trims_to_under_budget():
    # Build a list that is definitely over budget
    system = _system()
    big_middle = [_msg("user", "x" * 400), _msg("assistant", "y" * 400)] * 5
    tail = [_msg("user", "final question"), _msg("assistant", "final answer")]
    msgs = [system] + big_middle + tail
    result = trim(msgs, max_tokens=500, keep_last=2)
    assert estimated_tokens(result) <= 500 or len(result) <= len([system] + tail)


def test_system_always_preserved():
    system = _system()
    big = [_msg("user", "x" * 1000)] * 10
    result = trim([system] + big, max_tokens=200, keep_last=2)
    assert result[0].role == "system"
    assert result[0].content == system.content


def test_tail_always_preserved():
    system = _system()
    big_middle = [_msg("user", "x" * 500)] * 10
    tail = [_msg("user", "last"), _msg("assistant", "done")]
    msgs = [system] + big_middle + tail
    result = trim(msgs, max_tokens=300, keep_last=2)
    assert result[-2].content == "last"
    assert result[-1].content == "done"


def test_estimated_tokens_proportional():
    msgs = [_msg("user", "a" * 400)]  # 400 chars ≈ 100 tokens
    assert 90 <= estimated_tokens(msgs) <= 110
