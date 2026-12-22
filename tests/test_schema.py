"""Schema tests: tables exist, audit_log is append-only, vector extension works."""
import pytest


EXPECTED_TABLES = {
    "patients", "policy_sections", "cases", "eval_cases", "audit_log", "human_reviews"
}


def test_all_tables_exist(conn):
    rows = conn.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
    ).fetchall()
    names = {r[0] for r in rows}
    assert EXPECTED_TABLES <= names, f"Missing tables: {EXPECTED_TABLES - names}"


def test_vector_extension(conn):
    conn.execute("SELECT '[1,2,3]'::vector")  # raises if extension not loaded


def test_audit_log_insert(conn):
    conn.execute(
        """
        INSERT INTO audit_log (agent_name, action)
        VALUES ('test_agent', 'test_action')
        """
    )
    row = conn.execute(
        "SELECT agent_name FROM audit_log WHERE agent_name = 'test_agent'"
    ).fetchone()
    assert row[0] == "test_agent"


def test_audit_log_rejects_update(conn):
    conn.execute(
        "INSERT INTO audit_log (agent_name, action) VALUES ('immutable', 'x')"
    )
    with pytest.raises(Exception, match="append-only"):
        conn.execute(
            "UPDATE audit_log SET action = 'y' WHERE agent_name = 'immutable'"
        )


def test_audit_log_rejects_delete(conn):
    conn.execute(
        "INSERT INTO audit_log (agent_name, action) VALUES ('nodelete', 'x')"
    )
    with pytest.raises(Exception, match="append-only"):
        conn.execute(
            "DELETE FROM audit_log WHERE agent_name = 'nodelete'"
        )


def test_eval_cases_outcome_constraint(conn):
    with pytest.raises(Exception):
        conn.execute(
            """
            INSERT INTO eval_cases
                (patient_id, denial_letter, service_type, expected_outcome,
                 ground_truth, split)
            VALUES (NULL, 'letter', 'lumbar_mri', 'invalid_outcome', '{}', 'train')
            """
        )
