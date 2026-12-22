# Appeal Desk

A production-style agentic system that takes a health insurance denial letter and a
synthetic patient record and produces a cited appeal packet, a missing-documentation
request, or a recommendation not to appeal — for a human reviewer to approve.

Built from scratch in plain Python as a learning project covering agentic system design,
retrieval-augmented generation, and healthcare AI security. No LangChain.

- [Architecture](docs/architecture.md)
- [Threat Model](docs/threat_model.md)
- [Design Decisions](docs/decisions/)

---

## Skills demonstrated

| Area | What this project covers |
|------|--------------------------|
| **Agentic AI systems** | Multi-agent pipelines, tool calling, structured output validation, Critic-Drafter feedback loops, prompt injection defence |
| **RAG / retrieval** | Hybrid keyword + vector search (tsvector + pgvector), Reciprocal Rank Fusion, embedding with Ollama |
| **LLM API integration** | Ollama (local), Anthropic Messages API — same interface, swappable via config |
| **Healthcare AI** | FHIR R4 bundle parsing, CMS Medicare LCD criteria extraction, synthetic data (Synthea) |
| **System design** | Custom agent harness from scratch, budget enforcement, OTel tracing, AES-256-GCM at rest, append-only audit log |
| **Evaluation** | 60-case eval set with attack cases, baseline vs. multi-agent comparison, red-team eval (prompt injection) |
| **Framework comparison** | Built same workflow in LangGraph, documented tradeoffs in ADR 0007 |
| **Security** | Threat model, PII masking, injection-safe tool registry, human gate enforced in code |

---

## Tools & technologies

**Languages & frameworks**

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063?logo=pydantic&logoColor=white)

**Data & storage**

![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![pgvector](https://img.shields.io/badge/pgvector-vector%20search-4169E1)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

**AI & ML**

![Ollama](https://img.shields.io/badge/Ollama-local%20LLM-black)
![Anthropic](https://img.shields.io/badge/Anthropic-Claude%20API-191919?logo=anthropic&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-comparison-1C3C3C)

**Observability & CI**

![OpenTelemetry](https://img.shields.io/badge/OpenTelemetry-tracing-425CC7)
![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-CI-2088FF?logo=github-actions&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-89%20tests-0A9EDC?logo=pytest&logoColor=white)

**Data sources**

- [Synthea](https://synthea.mitre.org/) — synthetic FHIR R4 patient records
- [CMS Medicare Coverage Database](https://www.cms.gov/medicare-coverage-database/) — LCD L34220 (Lumbar MRI), LCD L33718 (CPAP/PAP)

---

## How it works

```
Denial Letter + Patient Record (Synthea FHIR)
        │
        ▼
  Intake Agent          → extracts service type, denied criteria, deadline
  Policy Researcher     → retrieves the applicable CMS LCD from Postgres+pgvector
  Evidence Gatherer     → finds matching FHIR resources (runs in parallel per criterion)
  Drafter               → writes appeal citing specific evidence IDs
  Critic                → independently re-fetches every cited source, verifies claims
        │
        ▼
  Human Approval Gate   → reviewer approves / requests docs / declines at localhost:8080
```

## Prerequisites

- Python 3.11+
- [Docker Desktop](https://docs.docker.com/get-docker/)
- [Ollama](https://ollama.com) with two models pulled:
  ```
  ollama pull nomic-embed-text   # embeddings (768-dim)
  ollama pull gemma3:4b          # or gemma4:latest for better accuracy
  ```

## Quick start

```bash
# 1. Clone and configure
git clone https://github.com/SrikarK21/Agentic_Appeal-Desk.git && cd Agentic_Appeal-Desk
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD and generate a real ENCRYPTION_KEY:
#   python -c "import secrets; print(secrets.token_hex(32))"

# 2. Install Python dependencies
pip install uv
uv pip install -e ".[dev]"

# 3. Start the database
docker compose up -d db
make migrate

# 4. Load data (downloads Synthea ~100 MB, fetches CMS LCDs, builds 60-case eval set)
make load-data

# 5. Run the full test suite
make test

# 6. Start all services
docker compose up -d
# Review UI: http://localhost:8080
```

## Running the eval

```bash
# Phase 4 — multi-agent vs. baseline (25% accuracy with gemma3:4b)
python scripts/run_eval_phase4.py

# Phase 6 — LangGraph orchestrator vs. custom harness (should match Phase 4)
python scripts/run_eval_phase6.py

# Phase 5 — red-team eval with Claude (requires ANTHROPIC_API_KEY — costs money)
python scripts/run_eval_phase5.py --model claude-haiku-4-5-20251001
```

## Project phases

| Phase | What was built |
|-------|---------------|
| 0 | Architecture, threat model, ADRs |
| 1 | DB schema, Synthea loader, policy ingestion, eval set builder, letter generator |
| 2 | Agent harness: loop, budget, checkpoint, audit log, OTel tracing, PII masking |
| 3 | Single-agent baseline eval (25% accuracy, 100% request_docs bias) |
| 4 | Five-agent workflow + orchestrator + eval runner |
| 5 | AnthropicClient (Claude API), red-team eval runner |
| 6 | LangGraph comparison (verdict: keep custom harness — [ADR 0007](docs/decisions/0007-langgraph-comparison.md)) |

## Data rules

- **Synthetic patients only** (Synthea FHIR). No real patient data.
- **Public policies only** (CMS Medicare Coverage Database NCDs/LCDs).
- **Generated denial letters** — not from real cases.
- Nothing from any employer or client.
