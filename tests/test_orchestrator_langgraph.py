"""Tests for the LangGraph orchestrator (src.orchestrator_langgraph)."""
import json
import sys
from unittest.mock import MagicMock
import pytest

# psycopg is not installed in this environment; stub it so orchestrator modules load.
sys.modules.setdefault("psycopg", MagicMock())

from src.harness.model import ModelClient
from src.harness.types import ModelResponse, TokenUsage


class MockModel(ModelClient):
    def __init__(self, responses):
        self._it = iter(responses)

    def complete(self, messages, tools, output_schema=None):
        return next(self._it)


def _r(json_str: str) -> ModelResponse:
    return ModelResponse(content=json_str, usage=TokenUsage())


# Shared canned responses ─────────────────────────────────────────────────────

_INTAKE = json.dumps({
    "service_type": "lumbar_mri",
    "denied_criteria": ["c1"],
    "denial_reason_text": "denied",
    "appeal_deadline": None,
    "policy_reference": None,
})

_POLICY = json.dumps({
    "policy_id": "LCD-L34220",
    "source_url": "https://cms.gov",
    "criteria": [{"id": "c1", "text": "PT required", "required_resource_types": ["Procedure"]}],
})

_EVIDENCE = json.dumps({
    "criterion_id": "c1",
    "entries": [{"criterion_id": "c1", "resource_id": "proc-1",
                 "resource_type": "Procedure", "description": "PT 2023-06-15"}],
})

_DRAFT_APPEAL = json.dumps({
    "outcome": "appeal",
    "claims": [{"criterion_id": "c1", "argument": "PT completed", "evidence_id": "proc-1"}],
    "missing_documentation": [],
    "decline_reason": None,
    "summary": "Patient meets all criteria.",
})

_CRITIC_PASS = json.dumps({
    "overall": "pass",
    "claim_verdicts": [{"criterion_id": "c1", "passed": True, "reason": "Resource confirms PT"}],
    "rework_notes": [],
    "confidence": 0.9,
})

_CRITIC_REWORK = json.dumps({
    "overall": "rework",
    "claim_verdicts": [{"criterion_id": "c1", "passed": False, "reason": "Evidence unclear"}],
    "rework_notes": ["needs more evidence"],
    "confidence": 0.2,
})


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_langgraph_human_gate_required():
    """run_case_langgraph with no human_gate_fn must raise HumanGateBypassError."""
    from src.orchestrator_langgraph import run_case_langgraph
    from src.harness.errors import HumanGateBypassError

    # Gate check happens before graph invocation, so model responses don't matter.
    model = MockModel([])

    with pytest.raises(HumanGateBypassError):
        run_case_langgraph(
            patient_id="pt-1",
            denial_letter="Denied.",
            service_type="lumbar_mri",
            model=model,
            conn=MagicMock(),
            # human_gate_fn omitted
        )


def test_langgraph_full_pass():
    """Happy path: critic passes on first round, human gate approves → outcome='appeal'."""
    from src.orchestrator_langgraph import run_case_langgraph
    from src.orchestrator import mock_human_gate

    # 1 intake + 1 policy + 1 evidence + 1 drafter + 1 critic = 5 responses
    model = MockModel([
        _r(_INTAKE),
        _r(_POLICY),
        _r(_EVIDENCE),
        _r(_DRAFT_APPEAL),
        _r(_CRITIC_PASS),
    ])

    result = run_case_langgraph(
        patient_id="pt-1",
        denial_letter="Denied.",
        service_type="lumbar_mri",
        model=model,
        conn=MagicMock(),
        human_gate_fn=mock_human_gate("appeal"),
    )

    assert result.outcome == "appeal"


def test_langgraph_escalates_after_3_reworks():
    """Critic returning rework all 3 rounds → outcome='escalated' with '3' in reason."""
    from src.orchestrator_langgraph import run_case_langgraph
    from src.orchestrator import mock_human_gate

    # 1 intake + 1 policy + 1 evidence + 3×(1 drafter + 1 critic) = 9 responses
    model = MockModel([
        _r(_INTAKE),
        _r(_POLICY),
        _r(_EVIDENCE),
        _r(_DRAFT_APPEAL), _r(_CRITIC_REWORK),
        _r(_DRAFT_APPEAL), _r(_CRITIC_REWORK),
        _r(_DRAFT_APPEAL), _r(_CRITIC_REWORK),
    ])

    result = run_case_langgraph(
        patient_id="pt-2",
        denial_letter="Denied.",
        service_type="lumbar_mri",
        model=model,
        conn=MagicMock(),
        human_gate_fn=mock_human_gate("appeal"),
    )

    assert result.outcome == "escalated"
    assert "3" in result.escalation_reason
