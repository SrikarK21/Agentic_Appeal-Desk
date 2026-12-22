"""Provider-independent model client.

OllamaClient: free, local, default.
AnthropicClient: paid API, opt-in — raises if ANTHROPIC_API_KEY not set.

Both return the same ModelResponse type.
"""
from __future__ import annotations

import json
import logging
import os
import uuid
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)

import httpx

from src.harness.types import Message, ModelResponse, ToolCall, ToolDefinition, TokenUsage


class ModelClient(ABC):
    @abstractmethod
    def complete(
        self,
        messages: list[Message],
        tools: list[ToolDefinition],
        output_schema: dict | None = None,
    ) -> ModelResponse: ...


class OllamaClient(ModelClient):
    """Calls Ollama /api/chat.  Tool calling requires a model that supports it
    (gemma3:4b, gemma4:latest, llama3.1, etc.)."""

    def __init__(
        self,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.model = model or os.environ.get("OLLAMA_CHAT_MODEL", "gemma3:4b")
        self.base_url = (base_url or os.environ.get("OLLAMA_URL", "http://localhost:11434")).rstrip("/")
        self.timeout = timeout

    def complete(
        self,
        messages: list[Message],
        tools: list[ToolDefinition],
        output_schema: dict | None = None,
    ) -> ModelResponse:
        payload: dict = {
            "model": self.model,
            "messages": [_to_ollama_message(m) for m in messages],
            "stream": False,
        }

        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": _clean_schema(t.parameters),
                    },
                }
                for t in tools
            ]

        # output_schema asks the model to return JSON matching that schema
        if output_schema:
            payload["format"] = output_schema

        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(f"{self.base_url}/api/chat", json=payload)
            r.raise_for_status()

        data = r.json()
        msg = data.get("message", {})

        tool_calls: list[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            tool_calls.append(
                ToolCall(
                    id=str(uuid.uuid4()),
                    name=fn.get("name", ""),
                    arguments=fn.get("arguments") or {},
                )
            )

        usage = TokenUsage(
            input_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
        )

        return ModelResponse(
            tool_calls=tool_calls,
            content=msg.get("content") or None,
            usage=usage,
        )


class AnthropicClient(ModelClient):
    """Anthropic API client — requires ANTHROPIC_API_KEY.

    Costs money per call. Default model: claude-sonnet-4-6.
    Set ANTHROPIC_API_KEY and opt in explicitly; never called by default.
    """

    def __init__(self, model: str = "claude-sonnet-4-6") -> None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY not set — use OllamaClient for free local runs")
        import anthropic as _anthropic  # deferred — not installed by default
        self._client = _anthropic.Anthropic()
        self.model = model

    def complete(
        self,
        messages: list[Message],
        tools: list[ToolDefinition],
        output_schema: dict | None = None,
    ) -> ModelResponse:

        system, converted = _to_anthropic_messages(messages)

        kwargs: dict = {
            "model": self.model,
            "max_tokens": 4096,
            "messages": converted,
        }
        if system:
            kwargs["system"] = system
        if tools:
            kwargs["tools"] = [
                {
                    "name": t.name,
                    "description": t.description,
                    "input_schema": _clean_schema(t.parameters) or {"type": "object", "properties": {}},
                }
                for t in tools
            ]

        response = self._client.messages.create(**kwargs)

        tool_calls: list[ToolCall] = []
        content: str | None = None
        for block in response.content:
            if block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=dict(block.input)))
            elif block.type == "text":
                content = block.text or None

        usage = TokenUsage(
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )
        return ModelResponse(tool_calls=tool_calls, content=content, usage=usage)


def _to_anthropic_messages(messages: list[Message]) -> tuple[str | None, list[dict]]:
    """Convert internal Message list to Anthropic API format.

    Anthropic requires: system is a separate param, messages alternate
    user/assistant, tool calls are content blocks, tool results are
    tool_result blocks inside a user message.
    """
    system_parts: list[str] = []
    result: list[dict] = []
    i = 0

    while i < len(messages):
        m = messages[i]

        if m.role == "system":
            system_parts.append(m.content or "")
            i += 1
            continue

        if m.role == "user":
            # Merge consecutive user messages (e.g. inputs + schema instruction)
            parts = [m.content or ""]
            while i + 1 < len(messages) and messages[i + 1].role == "user":
                i += 1
                parts.append(messages[i].content or "")
            result.append({"role": "user", "content": "\n\n".join(parts)})
            i += 1
            continue

        if m.role == "assistant":
            # Try to detect JSON-encoded tool calls written by _tool_call_message()
            try:
                raw = json.loads(m.content or "")
                if isinstance(raw, list) and raw and "name" in raw[0]:
                    blocks = [
                        {"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]}
                        for tc in raw
                    ]
                    result.append({"role": "assistant", "content": blocks})
                    # Absorb the following tool result messages
                    tool_results = []
                    while i + 1 < len(messages) and messages[i + 1].role == "tool":
                        i += 1
                        tr = messages[i]
                        tool_results.append({
                            "type": "tool_result",
                            "tool_use_id": tr.tool_call_id or "",
                            "content": tr.content or "",
                        })
                    if tool_results:
                        result.append({"role": "user", "content": tool_results})
                    i += 1
                    continue
            except (json.JSONDecodeError, TypeError, KeyError):
                pass
            result.append({"role": "assistant", "content": m.content or ""})
            i += 1
            continue

        # orphan tool message with no preceding assistant block — result is lost
        logger.warning("Orphan tool message at index %d (tool_call_id=%r) has no preceding assistant block; dropping it", i, m.tool_call_id)
        i += 1

    return "\n\n".join(system_parts) if system_parts else None, result


def _clean_schema(schema: dict) -> dict:
    """Strip Pydantic/JSON Schema metadata fields that some models reject."""
    _STRIP = {"title", "$schema", "$id", "additionalProperties"}
    return {k: v for k, v in schema.items() if k not in _STRIP}


def _to_ollama_message(m: Message) -> dict:
    d: dict = {"role": m.role, "content": m.content or ""}
    if m.name:
        d["name"] = m.name
    if m.tool_call_id:
        # Ollama tool result messages use role=tool with this structure
        d["tool_call_id"] = m.tool_call_id
    return d
