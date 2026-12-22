"""Typed tool registry with agent-level permission enforcement.

Permissions are checked here, in Python, before the tool function is called.
They are NOT enforced via prompt instructions.
"""
from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from src.harness.errors import (
    AgentTimeoutError,
    ToolArgumentValidationError,
    ToolPermissionDeniedError,
    ToolUnavailableError,
)
from src.harness.types import ToolCall, ToolDefinition


@dataclass
class ToolEntry:
    name: str
    description: str
    input_schema: type[BaseModel]
    fn: Callable[[BaseModel], Any]
    allowed_agents: frozenset[str]
    timeout_seconds: float = 10.0
    max_retries: int = 2


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolEntry] = {}

    def register(self, entry: ToolEntry) -> None:
        self._tools[entry.name] = entry

    def call(self, tool_name: str, agent_name: str, arguments: dict) -> Any:
        if tool_name not in self._tools:
            raise ToolPermissionDeniedError(f"Unknown tool: {tool_name!r}")

        entry = self._tools[tool_name]

        if agent_name not in entry.allowed_agents:
            raise ToolPermissionDeniedError(
                f"Agent {agent_name!r} is not permitted to call {tool_name!r}"
            )

        try:
            args = entry.input_schema(**arguments)
        except (ValidationError, TypeError) as e:
            raise ToolArgumentValidationError(str(e)) from e

        return _call_with_retry(entry, args)

    def tool_definitions(self, agent_name: str) -> list[ToolDefinition]:
        return [
            ToolDefinition(
                name=e.name,
                description=e.description,
                parameters=e.input_schema.model_json_schema(),
            )
            for e in self._tools.values()
            if agent_name in e.allowed_agents
        ]

    def make_tool_call(self, name: str, arguments: dict) -> ToolCall:
        return ToolCall(id=str(uuid.uuid4()), name=name, arguments=arguments)


def _call_with_retry(entry: ToolEntry, args: BaseModel) -> Any:
    last_exc: Exception = RuntimeError("unreachable")
    with ThreadPoolExecutor(max_workers=1) as ex:
        for attempt in range(entry.max_retries + 1):
            try:
                future = ex.submit(entry.fn, args)
                return future.result(timeout=entry.timeout_seconds)
            except FuturesTimeout as e:
                raise AgentTimeoutError(
                    f"Tool {entry.name!r} timed out after {entry.timeout_seconds}s"
                ) from e
            except (ConnectionError, OSError) as e:
                last_exc = e
                if attempt < entry.max_retries:
                    time.sleep(0.5 * (2**attempt))
            except Exception:
                raise  # non-transient: propagate immediately
    raise ToolUnavailableError(
        f"Tool {entry.name!r} failed after {entry.max_retries + 1} attempts"
    ) from last_exc
