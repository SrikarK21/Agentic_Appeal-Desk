# ADR 0001 — Build the harness ourselves before adopting a framework

**Status:** Accepted
**Phase:** 0

## Context

LangChain, LangGraph, and CrewAI are mature frameworks for building agentic systems.
They handle agent loops, tool calling, memory, and multi-agent orchestration out of
the box. Using one would reduce initial setup time.

## Decision

We will build the harness from scratch in plain Python for Phases 1–5. We will not
introduce LangChain, LangGraph, or CrewAI until Phase 6, and only after a written
comparison.

## Reasons

**Learning goal.** The stated objective is to understand and defend every design
decision in an interview. Adopting a framework in Phase 1 would obscure the agent
loop, the tool registry, structured output handling, context management, and cost
budgeting behind library internals. We would own the interface, not the mechanism.

**Security.** Frameworks introduce large dependency trees with their own upgrade
cadences. For a healthcare-adjacent system, every dependency is a supply chain
risk (ASI04). Starting with minimal dependencies reduces that surface during the
phases where we are building security properties.

**Comparison validity.** Phase 6 requires a written comparison of our harness versus
LangGraph on the same workflow. That comparison is only meaningful if we built the
harness ourselves and understand what LangGraph is replacing or replicating.

**Framework overhead for this scope.** Appeal Desk has five agents and two MCP
servers. The routing logic is straightforward. A framework's abstractions (graphs,
chains, callbacks) add complexity that is not justified at this scale.

## Trade-offs

We will write more boilerplate in Phase 2 (the harness itself) than we would with
a framework. The harness will be less battle-tested than LangGraph on edge cases.
We accept this cost because the learning and security goals outweigh the setup cost.

## Revisit condition

If the harness proves to have correctness bugs in context management or tool calling
that take more than one phase to fix, we will revisit this decision early.
