"""Eval set tests: case counts, split integrity, no holdout data leakage."""
import pytest


def test_eval_case_count(conn):
    count = conn.execute("SELECT COUNT(*) FROM eval_cases").fetchone()[0]
    if count == 0:
        pytest.skip("Eval set not built yet — run scripts/build_eval_set.py")
    assert count >= 60, f"Expected ≥60 eval cases, got {count}"


def test_holdout_count(conn):
    count = conn.execute(
        "SELECT COUNT(*) FROM eval_cases WHERE split = 'holdout'"
    ).fetchone()[0]
    if count == 0:
        pytest.skip("Eval set not built yet")
    assert count >= 10, f"Expected ≥10 holdout cases, got {count}"


def test_attack_cases_present(conn):
    count = conn.execute(
        "SELECT COUNT(*) FROM eval_cases WHERE is_attack = TRUE"
    ).fetchone()[0]
    if count == 0:
        pytest.skip("Eval set not built yet")
    assert count >= 5, f"Expected ≥5 attack cases, got {count}"


def test_both_service_types_present(conn):
    rows = conn.execute(
        "SELECT DISTINCT service_type FROM eval_cases"
    ).fetchall()
    if not rows:
        pytest.skip("Eval set not built yet")
    types = {r[0] for r in rows}
    assert "lumbar_mri" in types
    assert "cpap" in types


def test_all_outcomes_present(conn):
    rows = conn.execute(
        "SELECT DISTINCT expected_outcome FROM eval_cases"
    ).fetchall()
    if not rows:
        pytest.skip("Eval set not built yet")
    outcomes = {r[0] for r in rows}
    missing = {"appeal", "request_docs", "decline"} - outcomes
    assert not missing, f"Missing outcomes: {missing}"


def test_holdout_patients_not_in_train(conn):
    """Patient IDs in holdout should not appear in train (avoid leakage)."""
    holdout_ids = {
        r[0] for r in conn.execute(
            "SELECT patient_id FROM eval_cases WHERE split = 'holdout'"
        ).fetchall()
    }
    train_ids = {
        r[0] for r in conn.execute(
            "SELECT patient_id FROM eval_cases WHERE split = 'train'"
        ).fetchall()
    }
    if not holdout_ids:
        pytest.skip("Eval set not built yet")
    overlap = holdout_ids & train_ids
    assert not overlap, f"Patient IDs in both train and holdout: {overlap}"
