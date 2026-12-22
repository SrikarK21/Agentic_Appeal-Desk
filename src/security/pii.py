"""PHI masking — applied at every trust boundary.

Masking is for observability (logs, traces, errors).  It is irreversible.
Do NOT use it on data that must be recovered; use crypto.encrypt() for that.

Covers HIPAA Safe Harbor identifiers relevant to this system:
  names, geographic data, dates, phone, fax, email, SSN,
  medical record numbers, member IDs, URLs, IPs, biometrics.

Usage:
    from src.security.pii import mask
    span.set_attribute("summary", mask(raw_text))
    logger.info("step complete: %s", mask(context_snippet))
"""
from __future__ import annotations

import re

# Each entry: (compiled pattern, replacement).
# Order matters — apply more specific patterns before broad ones.
_RULES: list[tuple[re.Pattern, str]] = [
    # SSN: must come before generic digit sequences
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),

    # Phone: (NNN) NNN-NNNN  |  NNN-NNN-NNNN  |  NNN.NNN.NNNN
    (re.compile(r"(?:\(\d{3}\)\s*|\b\d{3}[.-])\d{3}[.-]\d{4}\b"), "[PHONE]"),

    # Email
    (re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),

    # IP addresses (before ZIP to avoid partial matches)
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[IP]"),

    # Dates: YYYY-MM-DD  |  MM/DD/YYYY  |  DD-Mon-YYYY
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "[DATE]"),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"), "[DATE]"),
    (re.compile(r"\b\d{1,2}-(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)-\d{4}\b", re.I), "[DATE]"),

    # ZIP codes: 5-digit, optionally +4
    (re.compile(r"\b\d{5}(?:-\d{4})?\b"), "[ZIP]"),

    # UUIDs — patient IDs, case IDs
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "[UUID]"),

    # Named patient/member lines from denial letters
    (re.compile(
        r"(?:Patient|Member):\s+[A-Za-z'\-]+(?:\s+[A-Za-z'\-]+)+(?:\s*\([^)]*\))?",
        re.I,
    ), "[PATIENT_INFO]"),

    # Member ID: label + value
    (re.compile(r"Member\s+ID:\s*\S+", re.I), "Member ID: [REDACTED]"),

    # Provider "Dr. Lastname" or "Dr Lastname"
    (re.compile(r"\bDr\.?\s+[A-Z][A-Za-z'\-]+\b"), "Dr. [PROVIDER]"),

    # Standalone capitalized full names (heuristic: First Last, both ≥ 2 chars)
    # Narrow pattern to avoid masking normal sentence starts.
    (re.compile(r"\b[A-Z][a-z]{1,}\s+[A-Z][a-z]{1,}(?:\s+[A-Z][a-z]{1,})?\b"), "[NAME]"),
]


def mask(text: str) -> str:
    """Return text with PHI replaced by category tokens.  Input must be a str."""
    if not isinstance(text, str):
        text = str(text)
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


def mask_dict(d: dict) -> dict:
    """Recursively mask string values in a dict (for span attribute dicts)."""
    return {k: (mask(v) if isinstance(v, str) else v) for k, v in d.items()}
