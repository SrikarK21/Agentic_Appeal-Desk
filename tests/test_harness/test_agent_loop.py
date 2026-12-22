"""Agent loop: tool calling, structured output, budget enforcement, PII in traces."""
import json
import pytest
from pydantic import BaseModel

from src.harness.agent import run_agent
from src.harness.budget import AgentBudget
from src.harness.errors import AgentBudgetExceededError, StructuredOutputValidationError
from src.harness.model import ModelClient
from src.harness.registry import ToolEntry, ToolRegistry
from src.harness.types import Message, ModelResponse, ToolCall, TokenUsage


class FakeOutput(BaseModel):
    answer: str
    confidence: float


class MockModel(ModelClient):
    """Replays a scripted sequence of ModelResponse objects."""

    def __init__(self, responses: list[ModelResponse]) -> None:
        self._responses = iter(responses)

    def complete(self, messages, tools, output_schema=None) -> ModelResponse:
        return next(self._responses)


class EchoArgs(BaseModel):
    text: str


def _echo(args: EchoArgs) -> str:
    return f"echo:{args.text}"


def _make_registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(ToolEntry(
        name="echo",
        description="echo",
        input_schema=EchoArgs,
        fn=_echo,
        allowed_agents=frozenset(["test_agent"]),
    ))
    return reg


def _budget(steps: int = 10) -> AgentBudget:
    return AgentBudget(max_steps=steps, max_tokens=50_000)


def test_direct_output_no_tools():
    """Model returns JSON output immediately — no tool calls."""
    output_json = json.dumps({"answer": "yes", "confidence": 0.9})
    model = MockModel([
        ModelResponse(content=output_json, usage=TokenUsage(input_tokens=10, output_tokens=5))
    ])
    result = run_agent(
        name="test_agent",
        system_prompt="Answer the question.",
        inputs=[Message(role="user", content="Is it raining?")],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
    )
    assert isinstance(result, FakeOutput)
    assert result.answer == "yes"
    assert result.confidence == pytest.approx(0.9)


def test_tool_call_then_output():
    """Model calls a tool, gets result, then returns structured output."""
    output_json = json.dumps({"answer": "echo:hello", "confidence": 1.0})
    model = MockModel([
        ModelResponse(
            tool_calls=[ToolCall(id="tc1", name="echo", arguments={"text": "hello"})],
            usage=TokenUsage(input_tokens=20, output_tokens=10),
        ),
        ModelResponse(
            content=output_json,
            usage=TokenUsage(input_tokens=30, output_tokens=10),
        ),
    ])
    result = run_agent(
        name="test_agent",
        system_prompt="Use the echo tool.",
        inputs=[Message(role="user", content="Echo hello.")],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
    )
    assert result.answer == "echo:hello"


def test_budget_exceeded_on_steps():
    """Loop raises AgentBudgetExceededError when step budget is exhausted."""
    # Every call is a tool call → loop never terminates naturally
    infinite = [
        ModelResponse(
            tool_calls=[ToolCall(id="tc1", name="echo", arguments={"text": "x"})],
            usage=TokenUsage(input_tokens=10, output_tokens=5),
        )
    ] * 20
    model = MockModel(infinite)
    with pytest.raises(AgentBudgetExceededError):
        run_agent(
            name="test_agent",
            system_prompt="Loop.",
            inputs=[],
            registry=_make_registry(),
            model=model,
            output_schema=FakeOutput,
            budget=_budget(steps=3),
        )


def test_invalid_output_raises():
    """StructuredOutputValidationError when model returns malformed JSON."""
    model = MockModel([
        ModelResponse(content="not valid json at all", usage=TokenUsage()),
        ModelResponse(content="still not valid json", usage=TokenUsage()),
    ])
    with pytest.raises(StructuredOutputValidationError):
        run_agent(
            name="test_agent",
            system_prompt="Return JSON.",
            inputs=[],
            registry=_make_registry(),
            model=model,
            output_schema=FakeOutput,
            budget=_budget(),
        )


def test_invalid_output_retries_then_succeeds():
    model = MockModel([
        ModelResponse(content="not valid json", usage=TokenUsage()),
        ModelResponse(content=json.dumps({"answer": "fixed", "confidence": 0.8}), usage=TokenUsage()),
    ])
    result = run_agent(
        name="test_agent",
        system_prompt="Return JSON.",
        inputs=[],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
    )
    assert result.answer == "fixed"


def test_checkpoint_called_after_tool():
    """Checkpoint function is called once per tool execution round."""
    called: list[int] = []
    output_json = json.dumps({"answer": "done", "confidence": 1.0})
    model = MockModel([
        ModelResponse(
            tool_calls=[ToolCall(id="tc1", name="echo", arguments={"text": "a"})],
            usage=TokenUsage(input_tokens=10, output_tokens=5),
        ),
        ModelResponse(content=output_json, usage=TokenUsage()),
    ])
    run_agent(
        name="test_agent",
        system_prompt="Use echo.",
        inputs=[],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
        checkpoint_fn=lambda msgs: called.append(len(msgs)),
    )
    assert len(called) == 1  # checkpoint called once after the tool round


def test_resume_from_checkpoint():
    """run_agent resumes from saved messages without re-issuing schema instruction."""
    output_json = json.dumps({"answer": "resumed", "confidence": 1.0})
    model = MockModel([
        ModelResponse(content=output_json, usage=TokenUsage())
    ])
    # Simulate a mid-run checkpoint: messages already contain a tool result
    saved_messages = [
        Message(role="system", content="You are a test agent."),
        Message(role="user", content="Do the task."),
        Message(role="assistant", content="[tool call]"),
        Message(role="tool", content="result", name="echo", tool_call_id="tc1"),
        Message(role="user", content="Please respond as JSON."),
    ]
    result = run_agent(
        name="test_agent",
        system_prompt="ignored when resuming",
        inputs=[],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
        resume_messages=saved_messages,
    )
    assert result.answer == "resumed"


def test_markdown_stripped_from_output():
    """Agent loop strips ```json ... ``` fences before validation."""
    output_json = "```json\n" + json.dumps({"answer": "ok", "confidence": 0.5}) + "\n```"
    model = MockModel([
        ModelResponse(content=output_json, usage=TokenUsage())
    ])
    result = run_agent(
        name="test_agent",
        system_prompt="",
        inputs=[],
        registry=_make_registry(),
        model=model,
        output_schema=FakeOutput,
        budget=_budget(),
    )
    assert result.answer == "ok"
