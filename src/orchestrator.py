"""Case orchestrator — chains all five agents for one appeal case.

Flow:
  1. Intake      (no tools)         → DenialSummary
  2. Route       (plain code)       → skip to gate if benefit exclusion
  3. PolicyResearcher (search_policy) → PolicyCriteria
  4. EvidenceGatherer (parallel, search_patient_record) → EvidenceMap
  5. Drafter     (no tools)         → DraftAppeal
  6. Critic      (search_* tools)   → CriticVerdict
     ↑ loop max 3 rounds if rework
  7. Human Approval Gate            → CaseResult

Security:
  - Raw denial letter never forwarded past Intake.
  - Each agent gets only the minimum information it needs.
  - Human gate is enforced in code; bypassing it raises HumanGateBypassError.
  - Every decision is written to the audit log.
"""
from __future__ import annotations

import logging
import time
from typing import Callable, Literal

import psycopg

logger = logging.getLogger(__name__)

from src.agents.schemas import CaseResult, CriticVerdict, DraftAppeal
from src.agents.intake import run_intake
from src.agents.policy_researcher import run_policy_researcher
from src.agents.evidence_gatherer import run_evidence_gatherer
from src.agents.drafter import run_drafter
from src.agents.critic import run_critic
from src.harness import audit
from src.harness.checkpoint import new_case_id, save as checkpoint_save
from src.harness.errors import HumanGateBypassError
from src.harness.model import ModelClient

_MAX_CRITIQUE_ROUNDS = 3

HumanGateFn = Callable[[DraftAppeal, CriticVerdict], Literal["appeal", "request_docs", "decline"]]


def _default_human_gate(draft: DraftAppeal, verdict: CriticVerdict) -> str:
    """In production: blocks until a human approves via the review UI.
    Here: raise if called without an explicit gate function supplied.
    """
    raise HumanGateBypassError(
        "Human approval gate not provided. "
        "Pass a human_gate_fn to run_case() or use mock_human_gate for eval."
    )


def mock_human_gate(expected_outcome: str) -> HumanGateFn:
    """Returns a gate function that approves whatever the draft says (for eval)."""
    def _gate(draft: DraftAppeal, verdict: CriticVerdict) -> str:
        return draft.outcome
    return _gate


def db_human_gate(
    conn: psycopg.Connection,
    case_id: str,
    timeout_seconds: int = 300,
) -> HumanGateFn:
    """Production gate: writes pending review to DB, blocks until a human decides via the UI.

    The review UI (src/review_ui/app.py) reads human_reviews and POSTs the decision back.
    """
    def _gate(draft: DraftAppeal, verdict: CriticVerdict) -> str:
        conn.execute(
            """
            INSERT INTO human_reviews (case_id, draft, critic_verdict)
            VALUES (%s::uuid, %s, %s)
            ON CONFLICT (case_id) DO UPDATE
              SET draft = EXCLUDED.draft,
                  critic_verdict = EXCLUDED.critic_verdict,
                  decision = NULL,
                  decided_at = NULL
            """,
            (case_id, draft.model_dump(), verdict.model_dump()),
        )
        conn.commit()

        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            row = conn.execute(
                "SELECT decision FROM human_reviews WHERE case_id = %s::uuid AND decision IS NOT NULL",
                (case_id,),
            ).fetchone()
            if row:
                return row[0]
            time.sleep(2)

        raise TimeoutError(
            f"Human reviewer did not decide case {case_id} within {timeout_seconds}s"
        )

    return _gate


def run_case(
    patient_id: str,
    denial_letter: str,
    service_type: str,
    model: ModelClient,
    conn: psycopg.Connection,
    human_gate_fn: HumanGateFn | None = None,
    case_id: str | None = None,
) -> CaseResult:
    """
    Run one full appeal case through all five agents and the human gate.

    Args:
        patient_id:     FHIR patient identifier (matches patients table).
        denial_letter:  Decrypted denial letter text.
        service_type:   'lumbar_mri' or 'cpap'.
        model:          Model client shared across all agents.
        conn:           Database connection (read access to patients + policy_sections).
        human_gate_fn:  Callable that presents the draft and returns a decision.
                        MUST be supplied; omitting uses _default_human_gate which raises.
        case_id:        Resume from this case ID; None = new case.
    """
    if human_gate_fn is None:
        human_gate_fn = _default_human_gate

    cid = case_id or new_case_id()

    def _log(agent: str, action: str, summary: str | None = None) -> None:
        audit.log(conn, case_id=cid, agent_name=agent, action=action,
                  output_summary=summary)

    # ── 1. Intake ──────────────────────────────────────────────────────────────
    _log("intake", "start")
    denial_summary = run_intake(denial_letter, model)
    _log("intake", "complete", f"service={denial_summary.service_type}")
    checkpoint_save(conn, cid, patient_id, [], extra={"step": "intake_done"})
    conn.commit()

    # ── 2. Route ───────────────────────────────────────────────────────────────
    # (Future: add benefit_exclusion short-circuit here)

    # ── 3. Policy Researcher ───────────────────────────────────────────────────
    _log("policy_researcher", "start")
    policy_criteria = run_policy_researcher(denial_summary, conn, model)
    _log("policy_researcher", "complete",
         f"{len(policy_criteria.criteria)} criteria")
    conn.commit()

    # ── 4. Evidence Gatherer (parallel per criterion) ─────────────────────────
    _log("evidence_gatherer", "start")
    evidence_map = run_evidence_gatherer(
        policy_criteria.criteria, patient_id, conn, model
    )
    _log("evidence_gatherer", "complete",
         f"{len(evidence_map.entries)} entries, "
         f"{len(evidence_map.unsupported_criteria)} unsupported")
    # Warn when every criterion came back unsupported: more likely a systemic
    # agent failure than genuine missing evidence (exceptions are silently
    # folded into unsupported_criteria inside run_evidence_gatherer).
    if policy_criteria.criteria and len(evidence_map.unsupported_criteria) == len(policy_criteria.criteria):
        logger.warning(
            "case=%s all %d criteria unsupported after evidence gathering — "
            "possible systemic agent failure",
            cid, len(policy_criteria.criteria),
        )
        _log("evidence_gatherer", "warn_all_unsupported",
             f"all {len(policy_criteria.criteria)} criteria unsupported")
    conn.commit()

    # ── 5–6. Drafter + Critic loop ────────────────────────────────────────────
    draft: DraftAppeal | None = None
    verdict: CriticVerdict | None = None
    rework_notes: list[str] = []

    for round_num in range(1, _MAX_CRITIQUE_ROUNDS + 1):
        _log("drafter", f"draft_round_{round_num}")
        draft = run_drafter(policy_criteria, evidence_map, model, rework_notes or None)

        _log("critic", f"critique_round_{round_num}")
        verdict = run_critic(draft, evidence_map, patient_id, conn, model)
        _log("critic", f"verdict_{verdict.overall}",
             f"confidence={verdict.confidence:.2f}")
        conn.commit()

        if verdict.overall == "pass":
            break
        if verdict.overall == "decline":
            break
        rework_notes = verdict.rework_notes

    if draft is None or verdict is None:
        return CaseResult(
            case_id=cid,
            outcome="escalated",
            escalation_reason="No draft produced within budget",
        )

    # Escalate if confidence is low after all rounds
    if verdict.overall == "rework":
        _log("orchestrator", "escalate_low_confidence")
        return CaseResult(
            case_id=cid,
            outcome="escalated",
            draft=draft,
            critic_verdict=verdict,
            evidence_map=evidence_map,
            escalation_reason=f"Critic did not pass after {_MAX_CRITIQUE_ROUNDS} rounds",
        )

    # ── 7. Human Approval Gate ────────────────────────────────────────────────
    _log("human_gate", "presented")
    human_decision = human_gate_fn(draft, verdict)
    _log("human_gate", "decided", human_decision)
    conn.commit()

    return CaseResult(
        case_id=cid,
        outcome=human_decision,
        draft=draft,
        critic_verdict=verdict,
        evidence_map=evidence_map,
    )
