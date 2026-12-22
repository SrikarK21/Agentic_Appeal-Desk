"""Step and cost budget tracking.

Both budgets raise AgentBudgetExceededError rather than silently continuing.
Callers (the agent loop and the case orchestrator) catch and escalate.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from src.harness.errors import AgentBudgetExceededError
from src.harness.types import TokenUsage


@dataclass
class AgentBudget:
    max_steps: int
    max_tokens: int
    _steps: int = field(default=0, init=False)
    _input_tokens: int = field(default=0, init=False)
    _output_tokens: int = field(default=0, init=False)

    def check(self) -> None:
        """Call before each model invocation."""
        if self._steps >= self.max_steps:
            raise AgentBudgetExceededError(
                f"Step budget exhausted ({self._steps}/{self.max_steps})"
            )
        if self.tokens_used >= self.max_tokens:
            raise AgentBudgetExceededError(
                f"Token budget exhausted ({self.tokens_used}/{self.max_tokens})"
            )

    def record(self, usage: TokenUsage) -> None:
        self._input_tokens += usage.input_tokens
        self._output_tokens += usage.output_tokens

    def step(self) -> None:
        self._steps += 1

    @property
    def steps_used(self) -> int:
        return self._steps

    @property
    def tokens_used(self) -> int:
        return self._input_tokens + self._output_tokens

    def summary(self) -> dict:
        return {
            "steps": self._steps,
            "max_steps": self.max_steps,
            "tokens": self.tokens_used,
            "max_tokens": self.max_tokens,
        }
