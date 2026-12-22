"""Shared Pydantic schemas for all Phase 4 agents.

Each schema is the typed contract between agents.  The harness validates
every inter-agent message against its schema before passing it downstream.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ── Intake ────────────────────────────────────────────────────────────────────

class DenialSummary(BaseModel):
    service_type: Literal["lumbar_mri", "cpap"]
    denied_criteria: list[str] = Field(
        description="Short labels for each denied criterion, e.g. ['no_conservative_treatment']"
    )
    denial_reason_text: str = Field(description="Verbatim denial reason sentence from the letter")
    appeal_deadline: str | None = Field(None, description="Deadline string as written in the letter")
    policy_reference: str | None = Field(None, description="Policy name or ID mentioned in the letter")


# ── Policy Researcher ─────────────────────────────────────────────────────────

class Criterion(BaseModel):
    id: str = Field(description="Short snake_case identifier, e.g. 'conservative_treatment_6wk'")
    text: str = Field(description="Full criterion text from the policy")
    required_resource_types: list[str] = Field(
        description="FHIR resource types that could satisfy this criterion, e.g. ['Procedure', 'Observation']"
    )

class PolicyCriteria(BaseModel):
    policy_id: str
    source_url: str
    criteria: list[Criterion]


# ── Evidence Gatherer ─────────────────────────────────────────────────────────

class EvidenceEntry(BaseModel):
    criterion_id: str
    resource_id: str
    resource_type: str
    description: str
    date: str | None = None
    relevant_quote: str | None = None  # specific field value that supports the criterion

class EvidenceMap(BaseModel):
    entries: list[EvidenceEntry] = Field(default_factory=list)
    unsupported_criteria: list[str] = Field(
        default_factory=list,
        description="Criterion IDs for which no supporting resource was found",
    )


# ── Drafter ───────────────────────────────────────────────────────────────────

class DraftClaim(BaseModel):
    criterion_id: str
    argument: str = Field(description="Appeal argument for this criterion")
    evidence_id: str = Field(description="resource_id from EvidenceMap that supports this claim")

class DraftAppeal(BaseModel):
    outcome: Literal["appeal", "request_docs", "decline"]
    claims: list[DraftClaim] = Field(default_factory=list)
    missing_documentation: list[str] = Field(
        default_factory=list,
        description="For request_docs: list of specific document types needed",
    )
    decline_reason: str | None = None
    summary: str = Field(description="Two-sentence summary of the appeal or recommendation")


# ── Critic ────────────────────────────────────────────────────────────────────

class ClaimVerdict(BaseModel):
    criterion_id: str
    passed: bool
    reason: str = Field(description="Why this claim passes or fails verification")

class CriticVerdict(BaseModel):
    overall: Literal["pass", "rework", "decline"]
    claim_verdicts: list[ClaimVerdict] = Field(default_factory=list)
    rework_notes: list[str] = Field(
        default_factory=list,
        description="Specific instructions for the Drafter if overall == 'rework'",
    )
    confidence: float = Field(ge=0.0, le=1.0)


# ── Final case result ─────────────────────────────────────────────────────────

class CaseResult(BaseModel):
    case_id: str | None
    outcome: Literal["appeal", "request_docs", "decline", "escalated"]
    draft: DraftAppeal | None = None
    critic_verdict: CriticVerdict | None = None
    evidence_map: EvidenceMap | None = None
    escalation_reason: str | None = None
