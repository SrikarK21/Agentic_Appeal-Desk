#!/usr/bin/env python3
"""Download Synthea 1k FHIR R4 sample and load patients into Postgres.

No condition-code filter — we generate denial scenarios synthetically, so any
patient with a usable FHIR record (has Procedures or DiagnosticReports) qualifies.
"""
import json
import sys
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parent.parent))
from src.db.connection import get_conn

SYNTHEA_URL = (
    "https://synthetichealth.github.io/synthea-sample-data/downloads/"
    "synthea_sample_data_fhir_r4_sep2019.zip"
)
DATA_DIR = Path("data/synthea")
MAX_PATIENTS = 300  # more than enough for a 60-case eval set


def _resource_types(bundle: dict) -> list[str]:
    return [
        entry["resource"]["resourceType"]
        for entry in bundle.get("entry", [])
        if "resource" in entry
    ]


def _patient_id(bundle: dict) -> str | None:
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") == "Patient":
            return r.get("id")
    return None


def _condition_codes(bundle: dict) -> list[str]:
    codes = []
    for entry in bundle.get("entry", []):
        r = entry.get("resource", {})
        if r.get("resourceType") == "Condition":
            for coding in r.get("code", {}).get("coding", []):
                if coding.get("code"):
                    codes.append(coding["code"])
    return codes


def _load_zip(zip_path: Path) -> int:
    loaded = 0
    with get_conn() as conn:
        with zipfile.ZipFile(zip_path) as zf:
            json_names = [n for n in zf.namelist() if n.endswith(".json")]
            for name in json_names:
                if loaded >= MAX_PATIENTS:
                    break
                with zf.open(name) as f:
                    try:
                        bundle = json.load(f)
                    except json.JSONDecodeError:
                        continue
                if bundle.get("resourceType") != "Bundle":
                    continue
                pid = _patient_id(bundle)
                if not pid:
                    continue
                rtypes = _resource_types(bundle)
                # Skip bare-bones bundles that have nothing to serve as evidence
                if "Procedure" not in rtypes and "DiagnosticReport" not in rtypes:
                    continue
                codes = _condition_codes(bundle)
                conn.execute(
                    """
                    INSERT INTO patients (id, fhir_bundle, condition_codes)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (id) DO NOTHING
                    """,
                    (pid, json.dumps(bundle), codes),
                )
                loaded += 1
        conn.commit()
    return loaded


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    zip_path = DATA_DIR / "synthea_sample.zip"

    if not zip_path.exists():
        print("Downloading Synthea sample …")
        try:
            with httpx.Client(follow_redirects=True, timeout=180) as client:
                r = client.get(SYNTHEA_URL)
                r.raise_for_status()
        except httpx.HTTPError as e:
            print(
                f"Download failed: {e}\n"
                "Manual fallback: download the FHIR R4 ZIP from https://synthea.mitre.org/downloads\n"
                f"and save it to {zip_path}"
            )
            sys.exit(1)
        zip_path.write_bytes(r.content)
        print(f"Saved {zip_path.stat().st_size:,} bytes")
    else:
        print(f"Using cached {zip_path}")

    n = _load_zip(zip_path)
    print(f"Loaded {n} patients.")


if __name__ == "__main__":
    main()
