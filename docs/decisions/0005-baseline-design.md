# ADR 0005 — Single-agent baseline: tool-calling, one agent, same harness

**Status:** Accepted
**Phase:** 3

## Context

We need a performance floor to compare the multi-agent system against.
If the multi-agent system does not beat the baseline, we simplify.

Two baseline options:
1. **Stuffed context**: paste the full FHIR bundle and policy text into the prompt;
   no tools; pure zero-shot.
2. **Tool-calling baseline**: same two search tools the multi-agent system uses;
   one agent that decides what to search and what to output.

## Decision

Use option 2: tool-calling baseline with `search_patient_record` + `search_policy`.

## Reasons

**Fair comparison.** The multi-agent system uses the same tools with the same search
implementation.  A stuffed-context baseline would have an unfair advantage
(all evidence pre-loaded) or disadvantage (too much noise) depending on context window
size.  Tool-calling puts both systems on the same retrieval footing.

**Uses the harness.** The baseline runs through `run_agent()`.  Any regression in the
harness shows up in baseline metrics immediately.

**Measures retrieval quality separately.** If the baseline achieves high accuracy with
two tool calls, the multi-agent system's benefit (if any) comes from specialisation
(better prompts per sub-task, independent evidence verification).  If the baseline
does poorly, we look at retrieval first before adding agents.

## Trade-offs

A stuffed-context baseline would be simpler to implement and would give an upper bound
on what perfect retrieval could achieve.  We skip it because we care about deployable
performance, not theoretical upper bounds.

## Revisit condition

If the tool-calling baseline score is below 50%, investigate whether the retrieval tools
are returning relevant content before attributing the gap to reasoning.
