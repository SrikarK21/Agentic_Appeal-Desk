"""Append-only audit log writer.

Every agent decision, tool call, and human approval is recorded here.
PHI is masked before writing — the audit log is an integrity record,
not a debug log.  The trigger on audit_log blocks UPDATE and DELETE.
"""
from __future__ import annotations

import psycopg

from src.security.pii import mask


def log(
    conn: psycopg.Connection,
    *,
    case_id: str | None,
    agent_name: str,
    action: str,
    input_summary: str | None = None,
    output_summary: str | None = None,
    cost_tokens: int | None = None,
) -> None:
    """Write one immutable audit record.  Summaries are PHI-masked before INSERT."""
    conn.execute(
        """
        INSERT INTO audit_log
            (case_id, agent_name, action, input_summary, output_summary, cost_tokens)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            case_id,
            agent_name,
            action,
            mask(input_summary) if input_summary else None,
            mask(output_summary) if output_summary else None,
            cost_tokens,
        ),
    )
