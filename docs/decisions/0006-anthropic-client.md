# ADR 0006 — AnthropicClient: message format conversion, deferred import

**Status:** Accepted
**Phase:** 5

## Context

Phase 5 adds the AnthropicClient so we can run the red-team eval with a
stronger model (Claude) and test injection-attack resistance more rigorously
than gemma3:4b can.

The harness was designed around Ollama's `/api/chat` format.  Anthropic's
Messages API differs in three ways:

1. **System message** is a separate `system=` parameter, not a messages entry.
2. **Tool calls** are content blocks inside the assistant message
   (`{"type": "tool_use", ...}`), not a separate response field.
3. **Tool results** are `tool_result` blocks inside a *user* message, not
   separate `role=tool` messages.

## Decision

Convert our internal `list[Message]` to Anthropic format in a single helper
`_to_anthropic_messages()` inside `model.py`.  The harness does not change.

Import `anthropic` lazily (inside `__init__` and `complete`) so the package
is optional — users who never call `AnthropicClient` are not forced to have
it installed.

## Reasons

**No harness changes.** The conversion is fully contained in `model.py`.
Agents, the orchestrator, and all existing tests are unaffected.

**Deferred import.** Most runs use OllamaClient.  Making `import anthropic`
a top-level import would fail for users without the package installed (e.g.
offline / local-only setups).  Lazy import fails only when `AnthropicClient`
is instantiated.

**`anthropic` added to core deps (not optional).** The red-team eval is a
first-class phase deliverable.  Keeping it optional-only would create a
separate install path that is easy to forget.  Developers who never use it
still get a small install cost; that is acceptable at this scale.

## Trade-offs

The `_to_anthropic_messages` conversion has an edge case: if an assistant
message contains JSON that happens to look like a tool-call list but is
actually model output, it would be misclassified.  This cannot occur in
practice because the harness only serialises real tool calls as JSON in
assistant messages (`_tool_call_message()`); plain-text responses go through
`response.content` unchanged.

Consecutive user messages (the initial inputs + the schema instruction
appended by `run_agent`) are merged with `\n\n`.  This is correct for
Anthropic's alternating-roles requirement.

## Revisit condition

If we upgrade to Anthropic's structured-output tool-choice forcing (passing
the output schema as a forced tool), revisit the text-based extraction in
`_validate_output` — forced tool calling is more reliable.
