"""Synthetic denial letter generator for lumbar MRI and CPAP service types."""
import random
from dataclasses import dataclass
from typing import Literal

ServiceType = Literal["lumbar_mri", "cpap"]

# Denial reason → wording variants (3 per reason for variety)
_DENIAL_REASONS: dict[str, dict[str, list[str]]] = {
    "lumbar_mri": {
        "no_conservative_treatment": [
            "failed to demonstrate an adequate trial of conservative treatment",
            "does not show conservative therapy for the required duration",
            "is insufficient to establish prior non-surgical treatment",
        ],
        "no_neurological_deficit": [
            "does not document an objective neurological deficit",
            "fails to establish neurological signs or symptoms",
            "lacks objective neurological findings required for imaging coverage",
        ],
        "not_medically_necessary": [
            "does not satisfy the medical necessity criteria for lumbar MRI",
            "fails to meet the clinical criteria required under the applicable LCD",
            "is insufficient to establish medical necessity for the requested imaging",
        ],
    },
    "cpap": {
        "no_sleep_study": [
            "does not include a qualifying polysomnography or home sleep test",
            "fails to provide sleep study results required for coverage",
            "does not contain the diagnostic sleep study required prior to determination",
        ],
        "ahi_threshold_not_met": [
            "does not demonstrate an apnea-hypopnea index meeting the required threshold",
            "reflects an AHI below the coverage threshold per LCD criteria",
            "is insufficient to establish medical necessity based on documented AHI",
        ],
        "compliance_period_incomplete": [
            "does not include the required 30-day PAP compliance data",
            "fails to demonstrate adequate compliance for the required trial period",
            "does not show the required nightly usage hours for the compliance period",
        ],
    },
}

_SERVICE_LABELS = {
    "lumbar_mri": "Lumbar Spine MRI (CPT 72148)",
    "cpap": "Positive Airway Pressure Device (HCPCS E0601)",
}

_POLICY_REFS = {
    "lumbar_mri": "CMS LCD L34220 (Lumbar MRI)",
    "cpap": "CMS LCD L33718 (Positive Airway Pressure Devices)",
}

# Two template layouts for format variety
_TEMPLATES = [
    """\
{date}

{provider_name}

RE: Prior Authorization Denial
Patient: {patient_name} | Member ID: {patient_id}
Service: {service_label}
Date of Service: {service_date}

Dear Provider,

After reviewing the submitted documentation, we have determined that the requested \
service does not meet our coverage criteria. {denial_text}

You have the right to appeal this determination. Submit your appeal with supporting \
documentation within {appeal_deadline}.

This determination was made in accordance with {policy_ref}.

Sincerely,
Utilization Management Department
""",
    """\
Date: {date}
Member: {patient_name} ({patient_id})
Provider: {provider_name}

Denial Notice - {service_label}

Your request for {service_label} dated {service_date} has been denied. \
{denial_text} Coverage requires satisfaction of criteria under {policy_ref}.

Appeal deadline: {appeal_deadline}. Submit additional documentation to initiate review.
""",
]

# OCR noise substitutions (old_char → new_char)
_OCR_SUBS = [
    ("l", "1"), ("O", "0"), ("I", "l"),
    ("rn", "m"), ("  ", " "),  # double-space normalisation artifacts
]


def _add_noise(text: str, level: int, seed: str) -> str:
    """Add OCR-style noise at level 0 (none), 1 (mild), or 2 (heavy)."""
    if level == 0:
        return text
    rng = random.Random(seed)
    chars = list(text)
    n_subs = int(len(chars) * (0.005 if level == 1 else 0.02))
    for _ in range(n_subs):
        pos = rng.randrange(len(chars))
        old, new = rng.choice(_OCR_SUBS)
        if chars[pos] == old:
            chars[pos] = new
    return "".join(chars)


@dataclass
class DenialScenario:
    service_type: ServiceType
    patient_name: str
    patient_id: str
    provider_name: str
    service_date: str
    appeal_deadline: str
    denied_criteria: list[str]  # keys from _DENIAL_REASONS[service_type]
    noise_level: int = 0  # 0=clean, 1=mild OCR noise, 2=heavy OCR noise


def generate_letter(scenario: DenialScenario) -> str:
    rng = random.Random(scenario.patient_id)

    parts = []
    for criterion in scenario.denied_criteria:
        variants = _DENIAL_REASONS[scenario.service_type].get(criterion, [criterion])
        parts.append(rng.choice(variants))

    if len(parts) == 1:
        denial_text = f"Specifically, the submitted documentation {parts[0]}."
    else:
        joined = ", and ".join(parts)
        denial_text = f"Specifically, the submitted documentation {joined}."

    template = rng.choice(_TEMPLATES)
    letter = template.format(
        date=scenario.service_date,  # shortcut: letter date = service date, good enough for synthetic
        patient_name=scenario.patient_name,
        patient_id=scenario.patient_id,
        provider_name=scenario.provider_name,
        service_label=_SERVICE_LABELS[scenario.service_type],
        service_date=scenario.service_date,
        appeal_deadline=scenario.appeal_deadline,
        denial_text=denial_text,
        policy_ref=_POLICY_REFS[scenario.service_type],
    )
    return _add_noise(letter, scenario.noise_level, seed=scenario.patient_id)


if __name__ == "__main__":
    # Smoke test: print one letter of each service type
    sample_lumbar = DenialScenario(
        service_type="lumbar_mri",
        patient_name="Jane Smith",
        patient_id="pt-001",
        provider_name="Dr. A. Patel",
        service_date="2024-03-15",
        appeal_deadline="2024-05-15",
        denied_criteria=["no_conservative_treatment", "no_neurological_deficit"],
        noise_level=1,
    )
    sample_cpap = DenialScenario(
        service_type="cpap",
        patient_name="John Doe",
        patient_id="pt-002",
        provider_name="Dr. B. Chen",
        service_date="2024-04-01",
        appeal_deadline="2024-06-01",
        denied_criteria=["no_sleep_study"],
        noise_level=0,
    )
    for s in (sample_lumbar, sample_cpap):
        print(f"--- {s.service_type} ---")
        print(generate_letter(s))
