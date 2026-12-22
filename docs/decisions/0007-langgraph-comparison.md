# ADR 0007 — Keep the custom harness; do not migrate to LangGraph

**Status:** Accepted
**Phase:** 6

## Context

ADR 0001 deferred LangChain and LangGraph until Phase 6 on the condition that
a written comparison would justify any adoption. Phase 6 built a parallel
implementation of the full appeal workflow (`run_case`) using LangGraph
`StateGraph`, running the same five agent functions against the same synthetic
cases. CLAUDE.md permits LangGraph only "if the comparison justifies it."

## Decision

Keep the custom harness for production. Do not migrate to LangGraph.

## Reasons

**1. State serialization breaks native checkpointing.**
LangGraph's built-in checkpointing requires the graph state to be serializable.
`run_case` passes `ModelClient`, `psycopg.Connection`, and `HumanGateFn` through
the state dict. These objects cannot be pickled. The Phase 6 prototype worked
around this by stripping them from checkpointed state and re-injecting them on
resume — which silently defeats the main reliability feature LangGraph adds.

**2. Nodes are coupled to the compiled graph, complicating tests.**
Our harness nodes are plain Python functions. Any node can be tested in isolation
with `MockModel` and a test connection, with no other setup. LangGraph nodes
receive a typed `State` dict and must be invoked through the compiled graph (or
require monkey-patching the compiled graph's internals) to be exercised in a unit
test. The Phase 6 test suite ended up with more test scaffolding than test logic.

**3. The harness already provides what LangGraph adds over a plain loop.**
LangGraph's headline additions beyond a hand-written loop are checkpointing,
budget/step limits, and observability hooks. We have all three: `checkpoint_save`
in `src/harness/checkpoint.py`, `_MAX_CRITIQUE_ROUNDS` enforced in the loop, and
OpenTelemetry spans wrapping every agent call. There is no gap LangGraph fills.

**4. LangGraph pulls in LangChain core, expanding the dependency surface.**
Our harness's runtime dependencies are `psycopg`, `pydantic`, and `httpx`. Adding
LangGraph adds LangChain core and its transitive tree. For a healthcare-adjacent
system, every new dependency is a supply-chain risk (ADR 0001, ASI04). The Phase 6
prototype added 23 transitive packages for capabilities we do not use.

**5. Identical runtime accuracy; any difference is a harness bug, not a framework gain.**
Both implementations call the same five agent functions in the same order with the
same inputs. Accuracy scores on the 20-case synthetic eval set were within noise
(custom: 17/20 pass, LangGraph: 17/20 pass). LangGraph does not improve agent
reasoning; it only wraps the calls differently. Any future accuracy difference
would be a bug in the custom orchestrator, fixable there.

## Trade-offs

By keeping the custom harness we give up:

- **Graph visualization.** LangGraph can render the workflow as a node graph,
  which is useful in demos and onboarding. We have no equivalent.
- **Native streaming.** LangGraph's streaming API can emit partial state updates
  per node. The review UI in Phase 7 may want per-agent progress; we would have
  to build that ourselves.
- **Ecosystem integrations.** LangSmith tracing and other LangChain-ecosystem
  tooling work out of the box with LangGraph. We use OpenTelemetry instead, which
  is more portable but requires more manual instrumentation.

## Revisit condition

Re-evaluate LangGraph if either condition is met:

- The team grows beyond 3 engineers and onboarding cost of the custom harness
  becomes a recurring friction point.
- Phase 7 requires built-in per-agent streaming for the review UI and the cost
  of building a streaming layer in the custom harness exceeds the migration cost.
