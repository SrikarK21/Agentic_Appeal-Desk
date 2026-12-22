# Architecture

## Component Diagram

```
External inputs (synthetic only)
  ┌─────────────────┐  ┌──────────────────┐
  │  Denial Letter  │  │  Patient Record  │
  │  (PDF / text,   │  │  (Synthea FHIR,  │
  │   generated)    │  │   Postgres)      │
  └────────┬────────┘  └────────┬─────────┘
           │                    │
           ▼                    │
  ┌─────────────────┐           │
  │  Intake Agent   │           │
  │  (no tools)     │           │
  │  Outputs:       │           │
  │  DenialSummary  │           │
  │  (service, dates│           │
  │   reason, dead- │           │
  │   line, format) │           │
  └────────┬────────┘           │
           │ DenialSummary      │
           ▼                    │
  ┌─────────────────┐  ┌────────▼──────────────────┐
  │  Policy         │  │  Patient Record MCP Server │
  │  Researcher     │  │  - read-only               │
  │  Agent          │  │  - FHIR query tools        │
  │  Tools:         │  │  - allowlisted per agent   │
  │  policy_search  │  │  - patient ID scoped       │
  │  policy_get     │  └────────┬──────────────────┘
  │  Outputs:       │           │ FHIR resources
  │  PolicyCriteria │           │
  └────────┬────────┘           │
           │ PolicyCriteria     │
           ▼                    ▼
  ┌─────────────────────────────────────────┐
  │  Evidence Gatherer Agent                │
  │  Tools: record_search (read-only MCP)   │
  │  Runs in parallel, one task per criterion│
  │  Outputs: EvidenceMap                   │
  │  (criterion → [record entry + citation])│
  └────────────────┬────────────────────────┘
                   │ EvidenceMap
                   ▼
  ┌─────────────────────────────────────────┐
  │  Drafter Agent                          │
  │  No tools (evidence-only input)         │
  │  Writes appeal where every claim cites  │
  │  a specific EvidenceMap entry           │
  │  Outputs: DraftAppeal                   │
  └────────────────┬────────────────────────┘
                   │ DraftAppeal (max 3 rounds)
                   ▼
  ┌─────────────────────────────────────────┐
  │  Critic Agent                           │
  │  Tools: record_get, policy_get (verify) │
  │  Re-fetches each cited source           │
  │  independently and checks the claim     │
  │  Outputs: CriticVerdict                 │
  │  (pass | rework with reasons)           │
  └────────────────┬────────────────────────┘
                   │
         ┌─────────┴──────────┐
         │ pass               │ rework → back to Drafter
         ▼                    │ (bounded loop, max 3)
  ┌──────────────────────────────────────────────────┐
  │  Human Approval Gate                             │
  │  Presents one of three outcomes:                 │
  │  1. Appeal packet (every claim cited)            │
  │  2. Request for missing documentation            │
  │  3. Recommendation not to appeal (with reason)   │
  │  Human approves before anything leaves system    │
  └──────────────────────────────────────────────────┘

Cross-cutting concerns (every component)
  ┌──────────────────────────────────────────────────┐
  │  Harness                                         │
  │  - Agent loop with typed tool registry           │
  │  - Structured outputs (Pydantic, schema-valid)   │
  │  - Retries + timeouts per tool call              │
  │  - Step budget + cost budget (enforced in code)  │
  │  - Checkpointed state (can resume mid-case)      │
  │  - OpenTelemetry tracing (every model + tool)    │
  │  - Append-only audit log                         │
  │  - PII redaction before writing logs             │
  └──────────────────────────────────────────────────┘

Storage
  ┌──────────────────────────────────────────────────┐
  │  Postgres + pgvector                             │
  │  - patient_records  (FHIR resources, JSONB)      │
  │  - policy_sections  (text + embedding vector)    │
  │  - cases            (checkpointed state, JSONB)  │
  │  - audit_log        (append-only, no deletes)    │
  └──────────────────────────────────────────────────┘

External services
  ┌──────────────────────────────────────────────────┐
  │  Policy MCP Server                               │
  │  - Wraps policy_sections table                   │
  │  - Hybrid search: keyword (tsvector) + vector    │
  │  - Returns section-level citations               │
  │  - Allowed: Policy Researcher, Critic            │
  │                                                  │
  │  Patient Record MCP Server                       │
  │  - Wraps patient_records table                   │
  │  - Read-only FHIR query interface                │
  │  - Scoped to one patient ID per session          │
  │  - Allowed: Evidence Gatherer, Critic            │
  └──────────────────────────────────────────────────┘

Model interface (provider-independent)
  ┌──────────────────────────────────────────────────┐
  │  ModelClient (abstract)                          │
  │  ├─ OllamaClient  (free, local)   ← default     │
  │  └─ AnthropicClient (paid API)    ← opt-in       │
  │  Same call signature; swap via config, not code  │
  └──────────────────────────────────────────────────┘
```

## Data Flow Narrative

1. **Intake** receives the raw denial letter as a string. It has no tools.
   It extracts service type, denial reason, relevant dates, appeal deadline,
   and letter format noise level. Output is a `DenialSummary` Pydantic model.
   The letter text is never forwarded verbatim into another agent's system prompt.

2. **Policy Researcher** receives the `DenialSummary`. It queries the Policy MCP
   Server using the service type and denial reason as search terms. It retrieves
   the applicable LCD or NCD, reads the coverage criteria section, and breaks each
   criterion into a testable statement. Output is `PolicyCriteria` — a list of
   `{criterion_id, text, required_evidence_type}`.

3. **Evidence Gatherer** receives `PolicyCriteria` and the patient ID. It runs one
   parallel task per criterion, querying the Patient Record MCP Server for matching
   FHIR resources (Observations, Conditions, Procedures, DiagnosticReports).
   Output is `EvidenceMap` — `{criterion_id: [EvidenceEntry]}` where each entry
   has a resource ID, type, date, and quoted relevant text.

4. **Drafter** receives `PolicyCriteria` and `EvidenceMap`. It writes the appeal
   argument, one paragraph per criterion. Every claim must reference a specific
   `EvidenceEntry` by ID. The Drafter has no tools — it cannot fetch new data.
   If evidence is missing for a criterion, it flags the criterion as unsupported.

5. **Critic** receives the `DraftAppeal` and independently re-fetches every cited
   source (via its own read-only tool calls). It checks each claim against the
   original source text. It either passes the draft or returns it with specific
   rework notes. The loop is bounded at 3 iterations. If it does not pass after 3,
   the case escalates with a confidence-low flag.

6. **Human Approval Gate** presents the verified draft (or escalation summary) to
   a human reviewer. The human selects: approve, request missing docs, or decline.
   Nothing exits the system without this step.

## Routing

The harness routes by denial reason after Intake:
- Standard medical necessity → full five-agent workflow
- Missing documentation → skip Drafter, go to documentation request
- Benefit exclusion → skip to Critic review of exclusion text, then human gate

## Deployment

Docker Compose: app, postgres, policy-mcp-server, record-mcp-server, review-ui.
All services on a private bridge network. Only review-ui exposes a port to localhost.
No agent has outbound internet access.
