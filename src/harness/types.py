"""Core Pydantic types shared across the harness.

Nothing in here imports from other harness modules to avoid circular imports.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | None = None
    # tool_call_id links an assistant tool_call to its result message
    tool_call_id: str | None = None
    # name identifies which tool produced a result
    name: str | None = None


class ToolDefinition(BaseModel):
    name: str
    description: str
    # JSON Schema dict passed to the model
    parameters: dict = Field(default_factory=dict)


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


class ModelResponse(BaseModel):
    tool_calls: list[ToolCall] = Field(default_factory=list)
    content: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
