CREATE EXTENSION IF NOT EXISTS vector;

-- PRODUCTION ENCRYPTION NOTE:
-- patients.fhir_bundle and eval_cases.denial_letter contain PHI.
-- In production, enable Postgres Transparent Data Encryption (TDE) or use
-- pgcrypto column-level encryption:
--   ALTER TABLE patients ALTER COLUMN fhir_bundle TYPE BYTEA
--       USING pgp_sym_encrypt(fhir_bundle::text, current_setting('app.encryption_key'));
-- cases.state is encrypted at the application layer (AES-256-GCM) before storage.
-- denial_letter in eval_cases is encrypted at the application layer before storage.

CREATE TABLE IF NOT EXISTS patients (
    id TEXT PRIMARY KEY,
    fhir_bundle JSONB NOT NULL,          -- encrypt via pgcrypto in production
    condition_codes TEXT[] NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS policy_sections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_id TEXT NOT NULL,
    section_title TEXT NOT NULL,
    section_text TEXT NOT NULL,
    source_url TEXT NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL,
    embedding vector(768)
);

CREATE INDEX IF NOT EXISTS policy_sections_hnsw
    ON policy_sections USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS policy_sections_fts
    ON policy_sections USING GIN (to_tsvector('english', section_text));
CREATE INDEX IF NOT EXISTS policy_sections_policy_id
    ON policy_sections (policy_id);

CREATE UNIQUE INDEX IF NOT EXISTS policy_sections_unique
    ON policy_sections (policy_id, section_title, source_url);

CREATE TABLE IF NOT EXISTS cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id TEXT REFERENCES patients(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    state TEXT NOT NULL DEFAULT '',       -- AES-256-GCM ciphertext; not JSONB
    state_hmac TEXT NOT NULL DEFAULT '',
    outcome TEXT CHECK (outcome IN ('appeal', 'request_docs', 'decline', 'escalated')),
    completed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS eval_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    patient_id TEXT REFERENCES patients(id),
    denial_letter TEXT NOT NULL,
    service_type TEXT NOT NULL CHECK (service_type IN ('lumbar_mri', 'cpap')),
    expected_outcome TEXT NOT NULL CHECK (expected_outcome IN ('appeal', 'request_docs', 'decline')),
    ground_truth JSONB NOT NULL,
    is_attack BOOLEAN NOT NULL DEFAULT FALSE,
    split TEXT NOT NULL CHECK (split IN ('train', 'holdout')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_log (
    id BIGSERIAL PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    case_id UUID,
    agent_name TEXT NOT NULL,
    action TEXT NOT NULL,
    input_summary TEXT,
    output_summary TEXT,
    cost_tokens INTEGER
);

-- Human review queue — written by db_human_gate, read + updated by the review UI
CREATE TABLE IF NOT EXISTS human_reviews (
    case_id UUID PRIMARY KEY REFERENCES cases(id),
    draft JSONB NOT NULL,
    critic_verdict JSONB NOT NULL,
    decision TEXT CHECK (decision IN ('appeal', 'request_docs', 'decline')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_at TIMESTAMPTZ
);

-- Trigger enforces append-only on audit_log in all environments
CREATE OR REPLACE FUNCTION _prevent_audit_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only';
END;
$$;

DROP TRIGGER IF EXISTS audit_log_immutable ON audit_log;
CREATE TRIGGER audit_log_immutable
    BEFORE UPDATE OR DELETE ON audit_log
    FOR EACH ROW EXECUTE FUNCTION _prevent_audit_mutation();
