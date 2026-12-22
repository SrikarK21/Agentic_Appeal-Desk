"""Critic Agent — independently verifies each claim in the draft.

Re-fetches every cited evidence resource and checks the claim against the original source.
Can send work back to the Drafter with rework notes (bounded at 3 rounds in orchestrator).

Tools: search_patient_record + search_policy (read-only, same as Evidence Gatherer).
"""
from __future__ import annotations

import json

import psycopg

from src.harness.agent import run_agent
from src.harness.budget import AgentBudget
from src.harness.model import ModelClient
from src.harness.registry import ToolEntry, ToolRegistry
from src.harness.types import Message
from src.agents.schemas import CriticVerdict, DraftAppeal, EvidenceMap
from src.tools.record_search import RecordSearchArgs, make_search_fn as make_record_fn
from src.tools.policy_search import PolicySearchArgs, make_search_fn as make_policy_fn

_SYSTEM_PROMPT = """\
You are an independent appeal quality checker.
You receive a draft appeal and the evidence map it was based on.
Your job: verify that each claim's cited evidence actually supports that claim.

For each claim:
1. Use search_patient_record to re-fetch the cited resource_id.
2. Check whether the resource description supports the stated argument.
3. If the resource does not exist, or does not support the claim, mark it as FAILED.

Be strict: if a claim says "physical therapy completed 6 weeks" but the
evidence only says "Physical therapy" with no duration — that is insufficient.

Set overall to:
  "pass"   — all claims verified
  "rework" — one or more claims failed; provide specific rework_notes for the Drafter
  "decline"— the evidence fundamentally cannot support an appeal

Output ONLY valid JSON.
"""

_BUDGET = AgentBudget(max_steps=6, max_tokens=8_000)


def _make_registry(patient_id: str, conn: psycopg.Connection) -> ToolRegistry:
    reg = ToolRegistry()
    reg.register(ToolEntry(
        name="search_patient_record",
        description="Re-fetch a patient FHIR resource by type for independent verification.",
        input_schema=RecordSearchArgs,
        fn=make_record_fn(patient_id, conn),
        allowed_agents=frozenset(["critic"]),
        timeout_seconds=15.0,
    ))
    reg.register(ToolEntry(
        name="search_policy",
        description="Verify a coverage criterion against the original policy text.",
        input_schema=PolicySearchArgs,
        fn=make_policy_fn(conn),
        allowed_agents=frozenset(["critic"]),
        timeout_seconds=20.0,
    ))
    return reg


def run_critic(
    draft: DraftAppeal,
    evidence_map: EvidenceMap,
    patient_id: str,
    conn: psycopg.Connection,
    model: ModelClient,
    budget: AgentBudget | None = None,
) -> CriticVerdict:
    draft_text = json.dumps(draft.model_dump(), indent=2)
    evidence_text = json.dumps([e.model_dump() for e in evidence_map.entries], indent=2)

    output = run_agent(
        name="critic",
        system_prompt=_SYSTEM_PROMPT,
        inputs=[Message(
            role="user",
            content=(
                f"DRAFT APPEAL:\n{draft_text}\n\n"
                f"EVIDENCE MAP (for reference):\n{evidence_text}\n\n"
                "Verify each claim by re-fetching the cited resources."
            ),
        )],
        registry=_make_registry(patient_id, conn),
        model=model,
        output_schema=CriticVerdict,
        budget=budget or _BUDGET,
    )
    return output  # type: ignore[return-value]
