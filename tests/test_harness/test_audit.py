"""Audit log: PHI is masked before write, records are immutable."""
import pytest

from src.harness.audit import log


def test_audit_record_written(conn):
    log(conn, case_id=None, agent_name="intake", action="letter_parsed",
        input_summary="Patient: Jane Doe, DOB: 1990-01-01")
    row = conn.execute(
        "SELECT input_summary FROM audit_log WHERE agent_name = 'intake' "
        "AND action = 'letter_parsed' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert row is not None
    # PHI must not appear in the stored summary
    assert "Jane Doe" not in row[0]
    assert "1990-01-01" not in row[0]


def test_audit_summary_phi_masked(conn):
    log(conn, case_id=None, agent_name="evidence_gatherer", action="tool_call:record_search",
        input_summary="Searching for patient 550e8400-e29b-41d4-a716-446655440000",
        output_summary="Found 3 Procedures for member ID: pt-abc123")
    row = conn.execute(
        "SELECT input_summary, output_summary FROM audit_log "
        "WHERE agent_name = 'evidence_gatherer' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert "550e8400" not in row[0]   # UUID masked
    assert "pt-abc123" not in row[1]  # member ID masked


def test_audit_null_summaries_ok(conn):
    log(conn, case_id=None, agent_name="critic", action="pass")
    row = conn.execute(
        "SELECT input_summary, output_summary FROM audit_log "
        "WHERE agent_name = 'critic' AND action = 'pass' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert row[0] is None
    assert row[1] is None


def test_audit_record_immutable(conn):
    log(conn, case_id=None, agent_name="drafter", action="draft_created")
    with pytest.raises(Exception, match="append-only"):
        conn.execute("UPDATE audit_log SET action = 'tampered' WHERE agent_name = 'drafter'")
