# ADR 0003 — Store FHIR bundles as JSONB, not relational tables

**Status:** Accepted
**Phase:** 1

## Context

Synthea generates FHIR R4 bundles. Each bundle is a JSON object containing
multiple resource entries (Patient, Condition, Observation, Procedure, etc.).
We need to store these so agents can query them.

Two options:
1. Parse each bundle and store resources in relational tables (one table per
   resource type, columns for each field).
2. Store the full bundle as JSONB in a single `patients` table and query fields
   with Postgres JSON operators.

## Decision

Store the full FHIR bundle as JSONB. Extract only `condition_codes` as a TEXT[]
column for quick filtering.

## Reasons

**Scope.** We use two resource types heavily (Condition, Procedure for lumbar MRI;
Condition, DiagnosticReport for CPAP). A full relational schema for all FHIR
resource types is dozens of tables and would not simplify queries for our use case.

**FHIR is deeply nested.** Resources like Observation have polymorphic value fields
(`valueQuantity`, `valueCodeableConcept`, `valueString`). Flattening these into
relational columns requires conditional logic that JSONB handles naturally with
`->`, `->>`, and `jsonb_path_query`.

**Agents work with the bundle, not rows.** The Evidence Gatherer receives a FHIR
resource as a JSON object to quote as evidence. If we stored resources relationally,
we would have to reconstruct the JSON for each evidence entry. Storing JSONB avoids
this round-trip.

**Synthea schema is stable for our purposes.** We control the data source and do not
need to evolve the schema as patients arrive — unlike a production EHR system where
the FHIR profile changes over time.

## Trade-offs

JSONB queries are less readable than SQL over normalized tables. We mitigate this
by writing named Python helper functions (`_has_procedure`, `_condition_codes`) that
encapsulate the JSON path logic.

The GIN index on `condition_codes` TEXT[] and the full-bundle JSONB are not indexed
for arbitrary deep queries. If we need to query across all patients for a specific
Observation value, it will be a sequential scan. At 200–300 patients this is fast
enough; note if this grows beyond 10k patients.

## Revisit condition

If the Evidence Gatherer needs to query across patients (e.g. "find all patients with
AHI > 15"), migrate Observation resources to a relational table at that point.
