"""Record search: patient-scoping, resource filtering, summary fields."""
import json
import pytest
from src.tools.record_search import RecordSearchArgs, make_search_fn

_BUNDLE = {
    "resourceType": "Bundle",
    "entry": [
        {"resource": {
            "resourceType": "Patient",
            "id": "pt-test",
            "name": [{"family": "Test", "given": ["Patient"]}],
        }},
        {"resource": {
            "resourceType": "Procedure",
            "id": "proc-1",
            "code": {"coding": [{"display": "Physical therapy"}]},
            "performedDateTime": "2023-06-15",
            "status": "completed",
        }},
        {"resource": {
            "resourceType": "Observation",
            "id": "obs-1",
            "code": {"coding": [{"display": "Pain scale"}]},
            "effectiveDateTime": "2023-07-01",
            "valueQuantity": {"value": 7, "unit": "score"},
        }},
        {"resource": {
            "resourceType": "Condition",
            "id": "cond-1",
            "code": {"coding": [{"display": "Low back pain"}]},
            "onsetDateTime": "2023-01-01",
        }},
    ],
}


@pytest.fixture
def patient_conn(conn):
    conn.execute(
        "INSERT INTO patients (id, fhir_bundle, condition_codes) VALUES (%s, %s, %s)",
        ("pt-test", json.dumps(_BUNDLE), []),
    )
    yield conn


def test_returns_requested_types(patient_conn):
    fn = make_search_fn("pt-test", patient_conn)
    result = fn(RecordSearchArgs(resource_types=["Procedure"]))
    assert result["count"] == 1
    assert result["resources"][0]["type"] == "Procedure"
    assert result["resources"][0]["id"] == "proc-1"


def test_multiple_types(patient_conn):
    fn = make_search_fn("pt-test", patient_conn)
    result = fn(RecordSearchArgs(resource_types=["Procedure", "Observation"]))
    types = {r["type"] for r in result["resources"]}
    assert types == {"Procedure", "Observation"}


def test_unknown_patient_returns_error(patient_conn):
    fn = make_search_fn("nonexistent", patient_conn)
    result = fn(RecordSearchArgs(resource_types=["Procedure"]))
    assert result["count"] == 0 or "error" in result


def test_patient_scoping(patient_conn):
    """The closure captures patient_id; searching other patient returns empty."""
    patient_conn.execute(
        "INSERT INTO patients (id, fhir_bundle, condition_codes) VALUES (%s, %s, %s)",
        ("pt-other", json.dumps({"resourceType": "Bundle", "entry": [
            {"resource": {"resourceType": "Procedure", "id": "proc-other",
                          "code": {"coding": [{"display": "Surgery"}]},
                          "status": "completed"}}
        ]}), []),
    )
    fn_scoped = make_search_fn("pt-test", patient_conn)
    result = fn_scoped(RecordSearchArgs(resource_types=["Procedure"]))
    ids = {r["id"] for r in result["resources"]}
    assert "proc-other" not in ids
    assert "proc-1" in ids
