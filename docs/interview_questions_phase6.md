# Interview Questions — Phase 6: LangGraph Comparison

## Question 1

**Q:** What is a LangGraph `StateGraph` and how does it differ from the custom `run_case` orchestrator in `orchestrator.py`?

**Model Answer:** A LangGraph `StateGraph` is a directed graph where nodes are Python functions and edges are routing rules; the framework drives execution by passing a shared typed state dict between nodes automatically. The Appeal Desk `run_case` function is an imperative Python loop — it calls each agent in sequence, holds intermediate results as local variables, and routes with ordinary `if` statements and a `for` loop. In a `StateGraph` you declare the topology once and LangGraph handles dispatch, whereas `run_case` owns the full execution path explicitly. The main practical difference is that in `run_case` you can read the code top-to-bottom to understand the flow, while in a `StateGraph` the flow lives in the graph definition and routing functions.

---

## Question 2

**Q:** What constraint does LangGraph put on state that our `run_case` harness violates — and why does it matter for a healthcare system?

**Model Answer:** LangGraph requires all inter-node data to live in a single, explicitly typed state object (a `TypedDict` or Pydantic model) that every node reads from and writes to; nodes cannot share state through any other channel. The `run_case` harness passes each result as a plain Python argument to the next function, which means the data shape is enforced only by function signatures, not by a schema the graph owns. This matters in healthcare because a typed, centrally owned state makes it easier to audit exactly what data each agent saw at each step — there is no ambiguity about which version of a field a node consumed. If the Appeal Desk ever needs replay or deterministic re-execution (e.g. for a compliance audit), enforcing state through a single schema rather than mutable locals is safer.

---

## Question 3

**Q:** When would you choose LangGraph over the custom harness in production, given the reasoning in ADR 0001?

**Model Answer:** ADR 0001 defers LangGraph specifically because Appeal Desk has five agents and straightforward routing, so the framework's abstractions add complexity without a clear payoff at this scale. The case for switching flips when the agent topology grows complex enough that the graph is easier to reason about than a long imperative function — for example, if you add conditional branches per payer, parallel sub-graphs, or dynamic agent injection. LangGraph also becomes attractive if you need built-in persistence and resumability (its checkpointing is more battle-tested than the custom `checkpoint_save` path), or if the team grows and the graph-as-diagram benefit outweighs the learning cost. The break-even is roughly when the routing logic in `run_case` would need its own unit tests to be trustworthy.

---

## Question 4

**Q:** How would LangGraph handle the Critic-Drafter bounded loop differently from the `for round_num in range(1, _MAX_CRITIQUE_ROUNDS + 1)` loop in `orchestrator.py`?

**Model Answer:** In LangGraph you would add a conditional edge out of the Critic node: a routing function inspects `verdict.overall` and returns either `"drafter"` (rework) or `"human_gate"` (pass/decline), and a separate counter in the state enforces the three-round cap. The `run_case` loop is a plain Python `for` with an early `break` — the bound is `_MAX_CRITIQUE_ROUNDS = 3` and the exit condition is checked with `if verdict.overall in ("pass", "decline")`. Both enforce the same semantics, but the LangGraph version makes the loop exit condition part of the graph topology, which is visible in the graph visualization and testable by asserting which edge was taken. The custom loop has the advantage of being entirely readable in one glance without understanding graph routing concepts.

---

## Question 5

**Q:** Suppose the Phase 6 eval shows identical accuracy between the LangGraph port and the custom harness on the same test cases. What does that tell you, and what does it not tell you?

**Model Answer:** Identical accuracy confirms that rewriting the control flow in LangGraph did not accidentally change the agent logic or the data each agent receives — the state threading is functionally equivalent. It does not tell you anything about reliability under failure conditions: LangGraph's checkpointing and retry semantics may behave differently from the custom `checkpoint_save` on a mid-run crash, and that gap would not appear in a clean-run eval. It also does not tell you about maintainability cost, cold-start latency added by LangGraph's graph compilation, or whether the state schema forced any lossy data transformations. The eval result is a necessary condition for the port being correct, but not sufficient to decide whether to ship LangGraph in production.
