"""Registry: permission enforcement, argument validation, retry behaviour."""
import pytest
from pydantic import BaseModel

from src.harness.errors import (
    AgentTimeoutError,
    ToolArgumentValidationError,
    ToolPermissionDeniedError,
)
from src.harness.registry import ToolEntry, ToolRegistry


class EchoArgs(BaseModel):
    text: str


def _echo(args: EchoArgs) -> str:
    return args.text


def _make_registry(*allowed: str) -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(ToolEntry(
        name="echo",
        description="echo text",
        input_schema=EchoArgs,
        fn=_echo,
        allowed_agents=frozenset(allowed),
    ))
    return reg


def test_permitted_call_succeeds():
    reg = _make_registry("agent_a")
    assert reg.call("echo", "agent_a", {"text": "hello"}) == "hello"


def test_forbidden_agent_raises():
    reg = _make_registry("agent_a")
    with pytest.raises(ToolPermissionDeniedError):
        reg.call("echo", "agent_b", {"text": "hello"})


def test_unknown_tool_raises():
    reg = _make_registry("agent_a")
    with pytest.raises(ToolPermissionDeniedError, match="Unknown tool"):
        reg.call("nonexistent", "agent_a", {})


def test_bad_arguments_raise():
    reg = _make_registry("agent_a")
    with pytest.raises(ToolArgumentValidationError):
        reg.call("echo", "agent_a", {"wrong_field": 123})


def test_tool_definitions_filtered_by_agent():
    reg = _make_registry("agent_a")
    defs_a = reg.tool_definitions("agent_a")
    defs_b = reg.tool_definitions("agent_b")
    assert len(defs_a) == 1
    assert len(defs_b) == 0


def test_timeout_raises():
    import time

    class SlowArgs(BaseModel):
        pass

    def _slow(_: SlowArgs) -> str:
        time.sleep(5)
        return "done"

    reg = ToolRegistry()
    reg.register(ToolEntry(
        name="slow",
        description="slow",
        input_schema=SlowArgs,
        fn=_slow,
        allowed_agents=frozenset(["agent_a"]),
        timeout_seconds=0.1,
        max_retries=0,
    ))
    with pytest.raises(AgentTimeoutError):
        reg.call("slow", "agent_a", {})
