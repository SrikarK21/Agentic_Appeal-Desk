"""Drafter Agent — writes the appeal from verified evidence only.

No tools.  Input is PolicyCriteria + EvidenceMap.
Every claim MUST cite a specific EvidenceEntry.id from the EvidenceMap.
If evidence is missing for a criterion, the Drafter flags it rather than inventing support.
"""
from __future__ import annotations

import json

from src.harness.agent import run_agent
from src.harness.budget import AgentBudget
from src.harness.model import ModelClient
from src.harness.registry import ToolRegistry
from src.harness.types import Message
from src.agents.schemas import DraftAppeal, EvidenceMap, PolicyCriteria

_SYSTEM_PROMPT = """\
You are a healthcare appeal letter drafter.
You receive coverage criteria and patient record evidence.
Write the appeal using ONLY the provided evidence — do NOT invent or assume facts.

RULES:
1. Every claim MUST reference a specific evidence resource_id from the EvidenceMap.
2. If a criterion has no evidence, add it to missing_documentation (do not fabricate).
3. If ALL criteria lack evidence, set outcome to "decline".
4. If SOME criteria have evidence, set outcome to "request_docs" and list what is missing.
5. If ALL criteria have evidence, set outcome to "appeal".

Output ONLY valid JSON. Do not add prose.
"""

_BUDGET = AgentBudget(max_steps=1, max_tokens=6_000)


def run_drafter(
    policy_criteria: PolicyCriteria,
    evidence_map: EvidenceMap,
    model: ModelClient,
    rework_notes: list[str] | None = None,
    budget: AgentBudget | None = None,
) -> DraftAppeal:
    evidence_text = json.dumps(
        [e.model_dump() for e in evidence_map.entries], indent=2
    )
    unsupported_text = ", ".join(evidence_map.unsupported_criteria) or "none"
    criteria_text = json.dumps(
        [c.model_dump() for c in policy_criteria.criteria], indent=2
    )
    rework_text = (
        "\nREWORK INSTRUCTIONS FROM CRITIC:\n" + "\n".join(f"- {n}" for n in rework_notes)
        if rework_notes else ""
    )

    output = run_agent(
        name="drafter",
        system_prompt=_SYSTEM_PROMPT,
        inputs=[Message(
            role="user",
            content=(
                f"POLICY CRITERIA:\n{criteria_text}\n\n"
                f"EVIDENCE MAP:\n{evidence_text}\n\n"
                f"UNSUPPORTED CRITERIA: {unsupported_text}"
                + rework_text
            ),
        )],
        registry=ToolRegistry(),   # no tools — evidence-only
        model=model,
        output_schema=DraftAppeal,
        budget=budget or _BUDGET,
    )
    return output  # type: ignore[return-value]
