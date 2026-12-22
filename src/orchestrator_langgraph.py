"""LangGraph orchestrator — same flow as orchestrator.py, graph-wired.

Flow:
  intake → policy_researcher → evidence_gatherer → drafter → critic
  critic routes: pass/decline → human_gate → END
                 rework (< 3 rounds) → drafter (loop)
                 rework (>= 3 rounds) → escalate → END
"""
from __future__ import annotations

from typing import TypedDict

import psycopg
from langgraph.graph import StateGraph, START, END

from src.agents.schemas import (
    DenialSummary, PolicyCriteria, EvidenceMap,
    DraftAppeal, CriticVerdict, CaseResult,
)
from src.agents.intake import run_intake
from src.agents.policy_researcher import run_policy_researcher
from src.agents.evidence_gatherer import run_evidence_gatherer
from src.agents.drafter import run_drafter
from src.agents.critic import run_critic
from src.harness import audit
from src.harness.checkpoint import new_case_id
from src.harness.errors import HumanGateBypassError
from src.harness.model import ModelClient
from src.orchestrator import HumanGateFn  # re-exported for callers


class AppealState(TypedDict):
    patient_id: str
    denial_letter: str
    service_type: str
    model: ModelClient
    conn: psycopg.Connection
    human_gate_fn: HumanGateFn
    case_id: str
    denial_summary: DenialSummary | None
    policy_criteria: PolicyCriteria | None
    evidence_map: EvidenceMap | None
    draft: DraftAppeal | None
    critic_verdict: CriticVerdict | None
    rework_notes: list[str]
    round_num: int
    outcome: str | None
    escalation_reason: str | None


# ── Node functions ─────────────────────────────────────────────────────────────

def intake_node(state: AppealState) -> dict:
    denial_summary = run_intake(state["denial_letter"], state["model"])
    audit.log(state["conn"], case_id=state["case_id"], agent_name="intake",
              action="complete", output_summary=f"service={denial_summary.service_type}")
    state["conn"].commit()
    return {"denial_summary": denial_summary}


def policy_researcher_node(state: AppealState) -> dict:
    policy_criteria = run_policy_researcher(
        state["denial_summary"], state["conn"], state["model"]
    )
    return {"policy_criteria": policy_criteria}


def evidence_gatherer_node(state: AppealState) -> dict:
    evidence_map = run_evidence_gatherer(
        state["policy_criteria"].criteria, state["patient_id"], state["conn"], state["model"]
    )
    return {"evidence_map": evidence_map}


def drafter_node(state: AppealState) -> dict:
    draft = run_drafter(
        state["policy_criteria"], state["evidence_map"], state["model"],
        rework_notes=state["rework_notes"] or None,
    )
    return {"draft": draft}


def critic_node(state: AppealState) -> dict:
    verdict = run_critic(
        state["draft"], state["evidence_map"], state["patient_id"], state["conn"], state["model"]
    )
    return {
        "critic_verdict": verdict,
        "round_num": state["round_num"] + 1,
        "rework_notes": verdict.rework_notes,
    }


def human_gate_node(state: AppealState) -> dict:
    decision = state["human_gate_fn"](state["draft"], state["critic_verdict"])
    return {"outcome": decision}


def escalate_node(state: AppealState) -> dict:
    return {
        "outcome": "escalated",
        "escalation_reason": "Critic did not pass after 3 rounds",
    }


# ── Routing ────────────────────────────────────────────────────────────────────

def _route_critic(state: AppealState) -> str:
    v = state["critic_verdict"]
    if v.overall in ("pass", "decline"):
        return "human_gate"
    if state["round_num"] >= 3:
        return "escalate"
    return "drafter"


# ── Graph ──────────────────────────────────────────────────────────────────────

workflow = StateGraph(AppealState)
workflow.add_node("intake", intake_node)
workflow.add_node("policy_researcher", policy_researcher_node)
workflow.add_node("evidence_gatherer", evidence_gatherer_node)
workflow.add_node("drafter", drafter_node)
workflow.add_node("critic", critic_node)
workflow.add_node("human_gate", human_gate_node)
workflow.add_node("escalate", escalate_node)

workflow.add_edge(START, "intake")
workflow.add_edge("intake", "policy_researcher")
workflow.add_edge("policy_researcher", "evidence_gatherer")
workflow.add_edge("evidence_gatherer", "drafter")
workflow.add_edge("drafter", "critic")
workflow.add_conditional_edges(
    "critic", _route_critic,
    {"human_gate": "human_gate", "drafter": "drafter", "escalate": "escalate"},
)
workflow.add_edge("human_gate", END)
workflow.add_edge("escalate", END)

_graph = workflow.compile()


# ── Public API ─────────────────────────────────────────────────────────────────

def run_case_langgraph(
    patient_id: str,
    denial_letter: str,
    service_type: str,
    model: ModelClient,
    conn: psycopg.Connection,
    human_gate_fn: HumanGateFn | None = None,
    case_id: str | None = None,
) -> CaseResult:
    """Same signature and return type as orchestrator.run_case()."""
    if human_gate_fn is None:
        raise HumanGateBypassError("Human approval gate not provided. Pass human_gate_fn.")
    cid = case_id or new_case_id()
    result = _graph.invoke({
        "patient_id": patient_id,
        "denial_letter": denial_letter,
        "service_type": service_type,
        "model": model,
        "conn": conn,
        "human_gate_fn": human_gate_fn,
        "case_id": cid,
        "denial_summary": None,
        "policy_criteria": None,
        "evidence_map": None,
        "draft": None,
        "critic_verdict": None,
        "rework_notes": [],
        "round_num": 0,
        "outcome": None,
        "escalation_reason": None,
    })
    return CaseResult(
        case_id=cid,
        outcome=result["outcome"] or "escalated",
        draft=result.get("draft"),
        critic_verdict=result.get("critic_verdict"),
        evidence_map=result.get("evidence_map"),
        escalation_reason=result.get("escalation_reason"),
    )
