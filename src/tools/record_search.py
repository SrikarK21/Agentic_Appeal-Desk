"""Patient record search tool — read-only FHIR resource retrieval.

The patient_id is supplied by the harness (closure), not by the model,
preventing lateral movement to other patients even if the model is prompted to.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

import psycopg


class RecordSearchArgs(BaseModel):
    resource_types: list[str] = Field(
        description=(
            "FHIR resource types to retrieve. "
            "Common values: Procedure, Observation, Condition, DiagnosticReport, "
            "MedicationRequest, Encounter."
        ),
        min_length=1,
        max_length=6,
    )


def make_search_fn(patient_id: str, conn: psycopg.Connection):
    """Return a tool function scoped to one patient.  patient_id is captured here."""

    def search(args: RecordSearchArgs) -> dict:
        row = conn.execute(
            "SELECT fhir_bundle FROM patients WHERE id = %s",
            (patient_id,),
        ).fetchone()
        if not row:
            return {"resources": [], "count": 0, "error": f"Patient {patient_id!r} not found"}

        bundle = row[0]  # psycopg3 returns JSONB as a Python dict
        resources = []
        type_set = set(args.resource_types)

        for entry in bundle.get("entry", []):
            r = entry.get("resource", {})
            if r.get("resourceType") not in type_set:
                continue
            resources.append(_summarise(r))
            if len(resources) >= 20:  # cap per call; model can refine if needed
                break

        return {"resources": resources, "count": len(resources)}

    return search


def _summarise(r: dict) -> dict:
    rtype = r.get("resourceType", "Unknown")
    coding = r.get("code", {}).get("coding", [{}])
    display = coding[0].get("display", "") if coding else ""
    out: dict = {"id": r.get("id", ""), "type": rtype, "description": display}

    if rtype == "Procedure":
        period = r.get("performedPeriod", {})
        out["date"] = r.get("performedDateTime") or period.get("start", "")
        out["status"] = r.get("status", "")

    elif rtype == "Observation":
        out["date"] = r.get("effectiveDateTime") or r.get("issued", "")
        vq = r.get("valueQuantity")
        if vq:
            out["value"] = f"{vq.get('value')} {vq.get('unit', '')}".strip()
        else:
            out["value"] = r.get("valueString") or (
                r.get("valueCodeableConcept", {}).get("text", "")
            )

    elif rtype == "Condition":
        out["onset"] = r.get("onsetDateTime", "")
        status_coding = r.get("clinicalStatus", {}).get("coding", [{}])
        out["clinical_status"] = status_coding[0].get("code", "") if status_coding else ""

    elif rtype == "DiagnosticReport":
        out["date"] = r.get("issued") or r.get("effectiveDateTime", "")
        out["status"] = r.get("status", "")
        out["conclusion"] = r.get("conclusion", "")[:200]  # truncate long conclusions

    return out
