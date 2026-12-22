"""_to_anthropic_messages: system split, user merge, tool call conversion."""
import json
import pytest

from src.harness.model import AnthropicClient, _to_anthropic_messages
from src.harness.types import Message


def test_anthropic_client_requires_api_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY not set"):
        AnthropicClient()


def test_system_extracted():
    msgs = [
        Message(role="system", content="Be helpful."),
        Message(role="user", content="Hello"),
    ]
    system, converted = _to_anthropic_messages(msgs)
    assert system == "Be helpful."
    assert converted == [{"role": "user", "content": "Hello"}]


def test_consecutive_user_messages_merged():
    msgs = [
        Message(role="user", content="Analyze this."),
        Message(role="user", content="Return JSON."),
    ]
    _, converted = _to_anthropic_messages(msgs)
    assert len(converted) == 1
    assert "Analyze this." in converted[0]["content"]
    assert "Return JSON." in converted[0]["content"]


def test_tool_call_converted_to_content_blocks():
    tool_calls_json = json.dumps([
        {"id": "tc-1", "name": "search", "arguments": {"q": "test"}}
    ])
    msgs = [
        Message(role="user", content="go"),
        Message(role="assistant", content=tool_calls_json),
        Message(role="tool", content='{"result": 1}', tool_call_id="tc-1", name="search"),
    ]
    _, converted = _to_anthropic_messages(msgs)
    assert converted[1]["role"] == "assistant"
    assert converted[1]["content"][0]["type"] == "tool_use"
    assert converted[1]["content"][0]["id"] == "tc-1"
    assert converted[2]["role"] == "user"
    assert converted[2]["content"][0]["type"] == "tool_result"
    assert converted[2]["content"][0]["tool_use_id"] == "tc-1"


def test_plain_assistant_message_unchanged():
    msgs = [
        Message(role="user", content="hi"),
        Message(role="assistant", content='{"answer": "yes"}'),
    ]
    _, converted = _to_anthropic_messages(msgs)
    assert converted[1] == {"role": "assistant", "content": '{"answer": "yes"}'}
