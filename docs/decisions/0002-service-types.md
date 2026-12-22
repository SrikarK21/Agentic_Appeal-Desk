# ADR 0002 — Service types: lumbar spine MRI and CPAP/PAP devices

**Status:** Accepted
**Phase:** 0

## Context

The spec requires two service types with usable public CMS policies.
Candidates were lumbar spine MRI and CPAP (continuous positive airway pressure).

## Verification (checked 2026-12-22)

**Lumbar spine MRI**
- LCD L34220, "Lumbar MRI", active on CMS Medicare Coverage Database.
- URL: https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?lcdid=34220
- Companion billing/coding article: A57206.
- Coverage criteria are enumerated and testable (symptom duration, prior conservative
  treatment, specific red-flag diagnoses). Suitable for criterion extraction.

**CPAP / PAP devices**
- LCD L33718, "Positive Airway Pressure (PAP) Devices for the Treatment of
  Obstructive Sleep Apnea", active on CMS Medicare Coverage Database.
- URL: https://www.cms.gov/medicare-coverage-database/view/lcd.aspx?LCDId=33718
- NCD 240.4 (CPAP Therapy for OSA) provides national-level coverage guidance.
- Coverage criteria require sleep study documentation, AHI thresholds, and
  trial-period compliance data. Suitable for evidence-to-criterion matching.

## Decision

Use lumbar spine MRI (LCD L34220) and CPAP/PAP devices (LCD L33718) as the
two service types for Phases 1–5.

## Reasons

Both policies are:
- Publicly accessible with stable CMS URLs.
- Structured with enumerated, testable coverage criteria.
- Commonly denied in practice (high real-world relevance for the demo scenario).
- Covered by distinct evidence types (imaging reports vs. sleep study data),
  which exercises different branches of the Evidence Gatherer.

## Constraints

- CPT code numbers may be referenced in the LCDs, but we will not reproduce CPT
  code descriptions in our codebase (licensed content).
- We will store policy text at the section level, citing the CMS URL as the source.
- If a CMS URL becomes unavailable, we will snapshot the policy text at ingestion
  time with a retrieval timestamp and use the snapshot.

## Revisit condition

If the LCD criteria are too sparse to generate a meaningful 60-case eval set,
add a third service type (candidate: home oxygen therapy, LCD L33797) without
removing the first two.
