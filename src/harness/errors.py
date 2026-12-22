"""Typed exceptions for the harness.  Callers catch specific types; never swallow broadly."""


class AgentBudgetExceededError(Exception):
    """Step or token budget exhausted."""


class AgentTimeoutError(Exception):
    """Wall-clock timeout for a single tool call."""


class ToolPermissionDeniedError(Exception):
    """Agent is not in the tool's allowed_agents set."""


class ToolArgumentValidationError(Exception):
    """Tool arguments failed Pydantic validation."""


class ToolUnavailableError(Exception):
    """Tool raised a transient error that survived all retries."""


class StructuredOutputValidationError(Exception):
    """Model output did not match the declared output schema."""


class CheckpointIntegrityError(Exception):
    """Checkpoint HMAC verification failed — do not resume from this state."""


class HumanGateBypassError(Exception):
    """Code attempted to submit output without passing the human approval gate."""
