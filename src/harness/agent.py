"""Agent loop — the core execution engine.

run_agent() drives a single agent to completion:
  1. Build message list (or resume from saved checkpoint messages).
  2. Call model; if it returns tool calls, execute them via the registry.
  3. Repeat until model returns plain content (no tool calls) or budget is hit.
  4. Validate the final content against output_schema; return validated model.

Security:
  - Message content NEVER enters span attributes (PHI risk).
  - Audit log summaries are PHI-masked before writing.
  - The loop never catches ToolPermissionDeniedError or ToolArgumentValidationError;
    those are programming errors and must propagate to the caller.
"""
from __future__ import annotations

import json
from typing import TYPE_CHECKING, Callable

from pydantic import BaseModel, ValidationError

from src.harness import tracer
from src.harness.budget import AgentBudget
from src.harness.context import trim
from src.harness.errors import StructuredOutputValidationError
from src.harness.model import ModelClient
from src.harness.registry import ToolRegistry
from src.harness.types import Message, ModelResponse
from src.security.pii import mask, mask_dict

if TYPE_CHECKING:
    import psycopg

_DEFAULT_CTX_TOKENS = 6_000


def run_agent(
    name: str,
    system_prompt: str,
    inputs: list[Message],
    registry: ToolRegistry,
    model: ModelClient,
    output_schema: type[BaseModel],
    budget: AgentBudget,
    checkpoint_fn: Callable[[list[Message]], None] | None = None,
    audit_conn: "psycopg.Connection | None" = None,
    case_id: str | None = None,
    resume_messages: list[Message] | None = None,
    max_context_tokens: int = _DEFAULT_CTX_TOKENS,
) -> BaseModel:
    """
    Run one agent and return a validated instance of output_schema.

    Args:
        name:              Agent name — used for permission checks, tracing, audit.
        system_prompt:     System message; trusted (not from external input).
        inputs:            User / context messages. Ignored if resume_messages is set.
        registry:          Tool registry; only this agent's allowed tools are offered.
        model:             Model client (OllamaClient or AnthropicClient).
        output_schema:     Pydantic model the agent must return.
        budget:            Step + cost budget; raises AgentBudgetExceededError when hit.
        checkpoint_fn:     Called with the full message list after every tool round.
        audit_conn:        If provided, writes PHI-masked audit records after each step.
        case_id:           Used as the case_id in audit_log rows.
        resume_messages:   If set, skip initial message setup and resume from these.
                           Load via checkpoint.load(); verify HMAC before passing here.
        max_context_tokens: Trim context if estimated token count exceeds this.
    """
    if resume_messages is not None:
        # Resuming: start from checkpointed messages; schema instruction already present
        messages = list(resume_messages)
    else:
        schema_json = json.dumps(output_schema.model_json_schema(), indent=2)
        messages = (
            [Message(role="system", content=system_prompt)]
            + inputs
            + [Message(
                role="user",
                content=(
                    "When you have gathered all needed information, respond with ONLY "
                    f"valid JSON matching this schema (no prose, no markdown):\n{schema_json}"
                ),
            )]
        )

    tools = registry.tool_definitions(name)

    invalid_output_retries = 0

    while True:
        budget.check()
        messages = trim(messages, max_context_tokens)

        with tracer.span(f"{name}/model_call", agent=name, step=budget.steps_used) as s:
            try:
                response: ModelResponse = model.complete(messages=messages, tools=tools)
            except Exception:
                if checkpoint_fn:
                    checkpoint_fn(messages)
                raise
            budget.record(response.usage)
            s.set_attribute("tokens", response.usage.total)

        if response.tool_calls:
            assistant_msg = _tool_call_message(response)
            round_messages: list[Message] = []
            audit_entries: list[tuple] = []

            for tc in response.tool_calls:
                with tracer.span(
                    f"{name}/tool_call",
                    agent=name,
                    tool=tc.name,
                    input_hash=tracer._input_hash(json.dumps(tc.arguments, sort_keys=True)),
                ):
                    result = registry.call(tc.name, name, tc.arguments)

                result_str = json.dumps(result) if not isinstance(result, str) else result
                round_messages.append(Message(
                    role="tool",
                    content=result_str,
                    tool_call_id=tc.id,
                    name=tc.name,
                ))
                audit_entries.append((tc.name, tc.arguments))

            # Extend atomically: all tool results are ready, so the conversation stays valid
            messages.append(assistant_msg)
            messages.extend(round_messages)

            for tool_name, tool_args in audit_entries:
                _audit(audit_conn, case_id, name, f"tool_call:{tool_name}",
                       input_summary=json.dumps(mask_dict(tool_args)),
                       cost_tokens=response.usage.total)

            budget.step()
            if checkpoint_fn:
                checkpoint_fn(messages)

        elif response.content:
            with tracer.span(
                f"{name}/validate_output",
                agent=name,
                output_hash=tracer._input_hash(response.content),
            ):
                try:
                    result = _validate_output(response.content, output_schema)
                except StructuredOutputValidationError as exc:
                    if invalid_output_retries >= 1:
                        raise exc
                    invalid_output_retries += 1
                    schema_json = json.dumps(output_schema.model_json_schema(), indent=2)
                    messages.append(Message(role="assistant", content=response.content))
                    messages.append(Message(
                        role="user",
                        content=(
                            "Your previous response was invalid. Return ONLY a corrected valid JSON "
                            f"object matching this exact schema:\n{schema_json}\n"
                            "Do not include markdown or prose."
                        ),
                    ))
                    budget.step()
                    continue

            _audit(audit_conn, case_id, name, "output_validated",
                   output_summary=mask(response.content)[:200],
                   cost_tokens=response.usage.total)
            return result

        else:
            # Model returned nothing — nudge it to respond
            messages.append(Message(role="user", content="Please provide your response as JSON."))
            budget.step()


def _tool_call_message(response: ModelResponse) -> Message:
    return Message(
        role="assistant",
        content=json.dumps([
            {"id": tc.id, "name": tc.name, "arguments": tc.arguments}
            for tc in response.tool_calls
        ]),
    )


def _validate_output(content: str, schema: type[BaseModel]) -> BaseModel:
    text = content.strip()

    # Strip markdown code fences (```json ... ```)
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

    # Many models output prose before/after the JSON block.
    # Find the first { and last } to extract the JSON object.
    brace_start = text.find("{")
    brace_end = text.rfind("}") + 1
    if brace_start != -1 and brace_end > brace_start:
        text = text[brace_start:brace_end]

    try:
        return schema.model_validate_json(text)
    except (ValidationError, ValueError) as e:
        raise StructuredOutputValidationError(
            f"Output did not match {schema.__name__}: {e}\n\nRaw: {content[:300]}"
        ) from e


def _audit(conn, case_id, agent_name, action, input_summary=None, output_summary=None, cost_tokens=None):
    if conn is None:
        return
    from src.harness.audit import log
    log(conn, case_id=case_id, agent_name=agent_name, action=action,
        input_summary=input_summary, output_summary=output_summary,
        cost_tokens=cost_tokens)
