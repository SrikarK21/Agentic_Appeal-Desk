# ADR 0004 — Agent loop: synchronous, text-based structured output, no special submit tool

**Status:** Accepted
**Phase:** 2

## Context

Three design questions came up building the agent loop:

1. Synchronous vs. asynchronous
2. How to get structured output (special tool vs. format parameter vs. text parsing)
3. Where to enforce security invariants (loop vs. registry vs. prompts)

## Decisions

### Synchronous

The loop is synchronous. Async would allow parallel tool calls within one agent step,
but no agent in Phase 1–4 needs that — each agent runs one task at a time. Making the
loop async adds `asyncio` machinery, complicates tests, and gains nothing here.

Revisit when Evidence Gatherer needs parallel criterion searches in Phase 4.

### Structured output via text, not a forced tool

Three options:
1. **Forced tool** (`_respond`): model is told to call a hidden tool with the structured
   output as its argument. Anthropic supports `tool_choice` to enforce this. Cleaner but
   requires the model to understand it should stop calling other tools.
2. **Format parameter** (Ollama `format` field / Anthropic JSON mode): pass the JSON
   schema as a format constraint. Output is always JSON but loses tool-call interleaving.
3. **Text with schema instruction**: append the schema to the system prompt, let the model
   produce JSON as its final message, strip fences, validate.

We use option 3. It is model-agnostic, works with any Ollama model regardless of
tool-call vs. format support, and is simplest to test with mock clients. The main risk —
the model ignores the instruction — is caught by `_validate_output` which raises
`StructuredOutputValidationError`.

### Security invariants in code, not prompts

Permission checks are in `ToolRegistry.call()`. Argument validation is in Pydantic
(registry calls `input_schema(**arguments)` before the tool function). The agent loop
itself does not re-check permissions. Removing the registry call → error. Removing the
prompt instruction → silent degradation. We use the former.

## Trade-offs

Option 1 (forced tool) would be more reliable at preventing the model from returning
plain text instead of JSON. If models in Phase 3 baseline tests frequently produce
invalid JSON, switch to forced-tool approach at that point.
