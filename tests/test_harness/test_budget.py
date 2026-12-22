"""Budget: step and token limits raise AgentBudgetExceededError."""
import pytest

from src.harness.budget import AgentBudget
from src.harness.errors import AgentBudgetExceededError
from src.harness.types import TokenUsage


def test_step_budget_exceeded():
    b = AgentBudget(max_steps=2, max_tokens=10_000)
    b.step()
    b.step()
    with pytest.raises(AgentBudgetExceededError, match="Step"):
        b.check()


def test_token_budget_exceeded():
    b = AgentBudget(max_steps=100, max_tokens=100)
    b.record(TokenUsage(input_tokens=60, output_tokens=50))
    with pytest.raises(AgentBudgetExceededError, match="Token"):
        b.check()


def test_budget_ok_until_limit():
    b = AgentBudget(max_steps=3, max_tokens=1000)
    for _ in range(3):
        b.check()
        b.step()
    with pytest.raises(AgentBudgetExceededError):
        b.check()


def test_summary_keys():
    b = AgentBudget(max_steps=5, max_tokens=500)
    b.step()
    b.record(TokenUsage(input_tokens=10, output_tokens=5))
    s = b.summary()
    assert s["steps"] == 1
    assert s["tokens"] == 15
