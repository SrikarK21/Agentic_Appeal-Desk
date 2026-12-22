"""Policy Researcher Agent — retrieves the LCD and breaks it into testable criteria.

Tools: search_policy (read-only).
Input: DenialSummary.  Output: PolicyCriteria.
"""
from __future__ import annotations

import psycopg

from src.harness.agent import run_agent
from src.harness.budget import AgentBudget
from src.harness.model import ModelClient
from src.harness.registry import ToolEntry, ToolRegistry
from src.harness.types import Message
from src.agents.schemas import DenialSummary, PolicyCriteria
from src.tools.policy_search import PolicySearchArgs, make_search_fn

_SYSTEM_PROMPT = """\
You are a coverage policy analyst.
Using the search_policy tool, retrieve the applicable Medicare LCD for the
denied service type, then break it into individual testable coverage criteria.

For each criterion output:
  id   — short snake_case label (e.g. conservative_treatment_6wk)
  text — exact criterion text from the policy
  required_resource_types — FHIR resource types that could satisfy it
    (choose from: Procedure, Observation, Condition, DiagnosticReport)

Call search_policy at least once with a targeted query before responding.
Output ONLY valid JSON matching the schema.
"""

_SERVICE_POLICY = {
    "lumbar_mri": "LCD-L34220",
    "cpap": "LCD-L33718",
}

_BUDGET = AgentBudget(max_steps=4, max_tokens=8_000)


def make_registry(conn: psycopg.Connection) -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(ToolEntry(
        name="search_policy",
        description="Search the coverage policy for criteria and requirements.",
        input_schema=PolicySearchArgs,
        fn=make_search_fn(conn),
        allowed_agents=frozenset(["policy_researcher"]),
        timeout_seconds=20.0,
    ))
    return reg


def run_policy_researcher(
    denial_summary: DenialSummary,
    conn: psycopg.Connection,
    model: ModelClient,
    budget: AgentBudget | None = None,
) -> PolicyCriteria:
    policy_id = _SERVICE_POLICY.get(denial_summary.service_type, "LCD-L34220")
    output = run_agent(
        name="policy_researcher",
        system_prompt=_SYSTEM_PROMPT,
        inputs=[Message(
            role="user",
            content=(
                f"Service type: {denial_summary.service_type}\n"
                f"Policy: {policy_id}\n"
                f"Denied criteria: {', '.join(denial_summary.denied_criteria)}\n\n"
                "Retrieve the coverage criteria for this policy."
            ),
        )],
        registry=make_registry(conn),
        model=model,
        output_schema=PolicyCriteria,
        budget=budget or _BUDGET,
    )
    return output  # type: ignore[return-value]
